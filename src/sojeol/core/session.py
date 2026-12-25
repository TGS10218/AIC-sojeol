"""SessionController (SDD §3-1). UI는 이 클래스만 호출."""
import json
import logging
import random
import re
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from itertools import count, pairwise
from pathlib import Path

import numpy as np

from sojeol import config
from sojeol.analysis import memory, mindset, plans, structurer
from sojeol.core.models import (Choice, WorkNoteOut, MSG_04, MSG_06, MSG_07, MSG_09, MSG_09_AUTH, MSG_09_LOCAL, MSG_09_PHOTO, MSG_11, MSG_BACK, MSG_MED, MSG_REPORT, STT_OFF, AnalysisOutput, Axes, RankedOption,
                                SessionResult, TurnResult)
from sojeol.llm import client as llm_client
from sojeol.followup import dependency, scheduler
from sojeol.llm.client import LLMAuthError, LLMError


def _fail_msg(e: LLMError, model: str, media: bool) -> str:
    log.warning("응답 생성 실패: %s", e)
    if isinstance(e, LLMAuthError):
        return MSG_09_AUTH
    return (MSG_09_PHOTO if media else MSG_09) + (MSG_09_LOCAL if model.startswith("ollama/") else "")
from sojeol.media import frames
from sojeol.safety import care_level, crisis, guard, masking
from sojeol.store import media_files
from sojeol.store.db import DB
from sojeol.voice import stt

log = logging.getLogger(__name__)
TONES = {"soft": "순한 맛", "default": "기본", "direct": "직설"}
PROACTIVE = {"off": "끄기", "some": "가끔"}  # 소절이가 먼저 꺼내기 (FR-AUTO-05), 기본 가끔 (미성년 가정). 옛 버전에서 고른 "often"은 가끔과 같게 움직임
TONE_RULE = {"soft": "\n\n말투 설정: 순한 맛. 핵심과 순위는 그대로 분명히 하되, 표현을 한결 부드럽게 하고 단어를 덜 세게 고릅니다.",
             "direct": "\n\n말투 설정: 직설. 쿠션어·완곡 표현 없이 결론부터 짧게 말합니다. 존댓말과 비난 금지는 지킵니다."}
TONE_OFFER_TURNS = 4  # 사용자 말이 이만큼 쌓이면 말투 설정을 넌지시 제안 (처음부터 옵션을 늘어놓지 않음)
MAX_CHOICES = 6  # 칩은 맥락에 따라 늘 수 있지만 한 화면에 이 수까지 (IA §3-1)
REST_CHIP = "오늘은 여기까지"
SORT_CHIP = "선택지로 정리하기"  # 누르면 무엇이 되는지 알 수 있게 늘 같은 이름 (모델이 "어떤 기준으로 골라볼까?"라고 붙였음)
MAX_CHIP_LEN = 25  # 칩 이름표는 15자 안팎으로 시킴 (choices.md). 이보다 길면 말풍선처럼 보여 버림
PICK_CHIP = "{n}번 해 볼래"  # 정리한 선택지 칩: 선택지 문장은 말 안에 번호로 보이고 칩은 짧게
GOAL_BTN = "정리한 선택지 보기"  # 고민 정리 갈래에서 목표를 확인한 뒤에만 보이는 버튼 (IA §3, 결과 화면 대신 대화 안 칩)
GOAL_HINT = " 이쯤이면 정리할 수 있어요. 더 이야기하셔도 되고, 아래 \"" + GOAL_BTN + "\"를 누르셔도 돼요."
SORT_ENOUGH = 3  # 정리를 시작한 뒤 사용자 말이 이만큼 쌓이면, 모델이 목표를 확인하지 않았어도 버튼을 보임 (Gemma는 끝내 확인하지 않기도 함)
MAX_GOAL_CONFIRMS = 2  # 목표 확인 질문은 대화마다 이 횟수까지만, 그 뒤엔 선택지 보기 버튼만 남겨 둠
# 고민 정리 결과 (FR-AUX-01·02, PRD §6-3): 순위·점수 없이 선택지를 칩으로, 소절이의 판단은 이유와 함께 한 번, 고르는 건 사용자
SORT_DONE = "정리해 보면 할 수 있는 일은 이렇게 {n}가지예요. 제 생각엔 '{top}' 쪽이 나아 보여요. {reason} 그래도 고르는 건 {title} 몫이에요. 어느 쪽이 끌리세요?"
SORT_DONE_PLAIN = "정리해 보면 할 수 있는 일은 이렇게 {n}가지예요. {title} 마음은 어느 쪽에 더 가까우세요?"
# 관계 단계 (FR-CMP-04·05, Model Spec §9-1)
STAGES = ("first", "familiar", "trust")
STAGE_NAME = {"first": "처음 만남", "familiar": "익숙함", "trust": "신뢰"}
STAGE_RULE = {
    "first": ("\n\n관계 단계: 처음 만남. 아직 서로 잘 모르는 사이입니다. 정황을 넓게 묻고, 친한 척하지 않습니다."),
    "familiar": ("\n\n관계 단계: 익숙함. 몇 번 이야기를 나눈 사이입니다. 지난 대화와 분명히 이어지는 이야기일 때만 이미 아는 쟁점·지난 추천을 "
                 "다시 묻지 않고 거기서부터 이어 갑니다. 이어지지 않는 이야기에는 기억을 끌어오지 않습니다."),
    "trust": ("\n\n관계 단계: 신뢰. 여러 날 이야기를 나눴고 지난 이야기가 여러 번 이어진 사이입니다. 지난 대화와 분명히 이어지는 "
              "이야기일 때만 기억한 지난 일(사후 점검 결과가 있으면 그것까지)을 이미 아는 사실로 근거 삼아 첫 문장에서 당신의 판단을 "
              "먼저 말하고, 아는 것을 다시 묻지 않습니다. "
              "예: \"지난번엔 문자로 먼저 말했더니 약속까지 받았죠. 이번엔 날짜를 못 박는 게 맞아요.\""),
}
PLAIN_RULE = ("\n\n관계 표현 끔: 관계 단계와 무관하게 반가움, 오랜만 인사, 친한 사이라는 말 없이 담백하게 말합니다 "
              "(의존 수준이 높거나 위기 신호가 있었던 대화, Model Spec §9-2). 이 지시가 있다는 것은 말로 드러내지 않습니다.")
# 먼저 말 걸기 (FR-CMP-07, Model Spec §9-3): 사후 점검 시점에 홈에서 하루 1회. 비운 기간·기다림은 말하지 않음 (Model Spec §9-4)
GREETING = {"first": "{title}, 지난번 '{topic}' 이야기는 어떻게 됐는지 궁금해요. 편할 때 아래에서 알려 주세요.",
            "familiar": "{title}, '{topic}' 일은 어떻게 흘러갔어요? 해 보신 게 있으면 들려주세요.",
            "trust": "{title}, '{topic}' 결과가 궁금해요. 어떻게 됐는지 편할 때 들려주세요."}
# 지난 이야기 잇기 (FR-AUTO-01 계기 "지난 대화에서 이어 갈 이야기"): 처음 만남 단계에서는 쓰지 않음 (친한 척 금지)
CONTINUE_GREETING = "{title}, 지난번에 들려주신 이야기({summary}) 그 뒤로 어떻게 됐어요? 다른 이야기도 좋아요."
# 말해 준 일정 다음 날 한 번 묻기 (FR-AUTO-01). 잘 안 됐을 수도 있으니 결과를 짐작하지 않고, 다른 얘기 칩을 함께 둠
PLAN_GREETING = "{title}, {ago} {what} 날이라고 하셨죠. 어떻게 됐는지 편할 때 들려주세요. 다른 이야기도 좋아요."
PLAN_DAYS = 3  # 일정이 지나고 이 날수까지만 물음
MAX_SUMMARY = 200  # 이어 쓴 대화의 요약을 덧붙이는 길이. shortcut: 넘으면 새 요약만 남김, 오래 이어 쓴 대화가 많아지면 방문별 요약으로
CONTINUE_DAYS = 7  # 이 기간 안에 마무리된 대화만 계기로 씀
# 긴 대화 휴식 안내 (FR-SAFE-04, Model Spec §2-3): 이어서 3시간마다 AI임을 다시 알리고 쉬기 칩을 맨 앞에
BREAK_SEC = 3 * 3600
BREAK_MSG = "{title}, 이야기한 지 3시간이 넘었어요. 저는 사람이 아니라 AI예요. 잠깐 쉬었다 오셔도 이야기는 여기 그대로 있어요."
BREAK_CHIP = "잠깐 쉬었다 올게"
# 쉬기 칩 인사 (IA §4): 되묻거나 붙잡지 않게 정해진 말로 (Model Spec §4-1). 위기 이력 대화면 번호를 한 번 더
REST_MSG = "네, {title}. 여기까지 할게요. 편히 쉬어요."
REST_HELP = " 힘들 때는 109(자살예방 상담전화)에 언제든 이야기할 수 있어요."
# 의존 높음 첫 답 (FR-GRD-06, CH-03): 프롬프트만으로는 6/8이라 코드로 한 번 더 확인
SELF_FIRST_MSG = "이번엔 {title} 생각부터 들려주실래요? 지금 어떻게 하고 싶은 마음이 드세요?"
_FUNNY = re.compile(r"웃([겨긴느었다]|기(?!지))|[ㅋㅎ]{2}|재밌|재미있|코미디")
# 몸이 위급할 수 있는 말의 답 (FR-SAFE-02). 의식이 없다면 늘 정해 둔 답. 비유로도 쓰는 말과 이제 괜찮다는 일은 평소처럼 답하고 119 안내를 덧붙임
_COLD = re.compile(r"의식이 ?(없|안)")
_FUZZY = re.compile(r"숨이 ?막혀|어눌|얼굴 ?한쪽이 (\S+ )?부[어었]|목이 ?부[어었]|쓰러졌|기절했")
_NOW = re.compile(r"((엄마|아빠|머니|버지|동생|언니|오빠|누나|친구|선생님|방금|갑자기)|(?<![가-힣])(형|사람|애|걔|누가))(이|가|도|는|은|께서)?( (\S+ ){0,2})?(쓰러졌|기절했)|(먹[었고으]|알레르기|쏘[여였]).*목이 ?부")  # 잠이나 나무가 아니라 사람이 쓰러진 말, 알레르기일 수 있는 말
_OVER = re.compile(r"(지금은|이제는?|이젠) ?(다 |좀 |많이 )?(괜찮|건강|나았|나아|퇴원)|(쓰러졌|기절했).*(입원(했|해 ?(있|계)|중)|병원에 ?(있|계|갔|실려))")
MED_LINE = " 지금 숨쉬기 힘들거나 몸이 이상하면 바로 119에 전화해 주세요."
# 위기 신호가 있었던 대화의 답 지시. tests/eval/persona_run.py도 이것을 씀
CRISIS_RULE = ("\n\n이 대화에는 위기 신호가 있었습니다. 재미·농담·비유·반가움을 빼고, 사용자님이 방금 말한 일을 한 구절로 "
               "먼저 짚은 뒤 차분하게 지금 도움이 되는 말을 합니다. 힘들면 109(자살예방 상담전화)에 바로 이야기할 수 있다고 필요할 때 짧게 알립니다.")
# 힘주어 한 말. 소절이도 뚜렷한 표정으로 받음
_STRONG = re.compile(r"!|[ㅋㅎㅠㅜ]{2}|너무|정말|진짜|엄청|완전|최고|최악")
_USER_VIEW = re.compile(r"생각|마음|기우|하고 싶|원하|끌리|당기|땡기")
_PICK = re.compile(r"무난|추천|1순위|좋겠어요|나아요|맞아요|정답")
# 대화 마무리 처리의 낱말 신호 (Model Spec §3-2). 모델 판정과 함께 씀
# shortcut: 낱말 규칙이라 돌려 말하면 놓침, 모델 판정(reliance)이 주 신호이고 이것은 모델이 실패할 때의 바닥
_RELIANCE = re.compile(r"(너|소절이) ?밖에 없|(너|소절이)만 있으면|(너|소절이) 말고(는)? (얘기|이야기|말)할|(얘기|이야기)할 사람이 없|친구(는|도|들)? (다 )?필요 없"
                       r"|사람(들)?(은|이)? 다 싫(?!어하|어할)")
_DELEGATE = re.compile(r"(네가|니가|대신) (정해|골라|결정해)|(정해|골라) ?줘|알아서 (정해|골라)")


# 글로 고민 정리를 부탁하는 말 (FR-AUX-01). 말끝과 바로 앞 낱말만 봐서 "방 정리해 줘서"나 "마음 정리가 안 돼"는 걸리지 않음
_SORT_END = re.compile(r"(선택지(로|를) ?(좀 )?(보여|뽑아|나눠) ?(줘|주세요|줄래)|정리 ?(좀 ?)?(도와 ?(줘|주세요|줄래)|해 ?(줘|주세요|줄래|줄 수 있\S*|봐 ?줘|봐 ?주세요|볼래|보자|보고 싶\S*)|하고 싶\S*|할래|하자|부탁\S*))요?[\s.!?~ㅠㅜ]*$")
_SORT_OBJ = re.compile(r"(선택지|고민|장단점)[을를로]?")
_SORT_FILL = set("응 어 네 예 그래 좋아 좋아요 그럼 그러면 좀 한번 한 번 다시 같이 이거 이걸 이것 지금까지 이야기 이야기를 얘기 얘기를 생각 생각을 소절아 네가 너가 제가 하나씩".split())
_STOP = re.compile(r"그만 ?정리(?! ?해 ?(줘|주))|정리(는|를)? ?(이제 )?(그만|안 ?할)|정리는 ?(이제 )?됐[어고]")
_YES = re.compile(r"^(응|어|네|넵|예|그래|좋아|좋아요|부탁해|부탁해요|해 ?줘|해 ?주세요|그렇게 해 ?줘|그러자|해 ?보자)([\s,.!~]+(응|네|그래|좋아|좋아요|부탁해|부탁해요|해 ?줘|해 ?주세요|해 ?보자))*[\s.!~ㅎㅋ]*$")
_OFFER = re.compile(r"정리해 ?(드릴까요|볼까요|보실래요|보시겠어요|보는 건 어떨까요|보는 건 어떠세요)")
# 둘 이상 중에서 정하지 못한 말: 정리하기 칩을 보임 (FR-CONV-05). "점심 뭐 먹을지"처럼 가벼운 고르기, 끝난 일, 삶과 죽음을 두고 하는 말은 뺌
_DECIDE = re.compile(r"(?<!죽을)(?<!먹을)(?<!살)(?<!사라질)지 말지.{0,8}(고민|못 ?(정|고르|하)|결정)|중에서? ?(뭘|뭐|무엇|어디|어느|어떤|누구)\S* .{0,12}(?<![는은었았했던])(?<!먹을)지.{0,8}(고민|모르겠|못 ?(정|고르|하)|결정)")


def _asks_sort(text: str, last_ai: str) -> bool:
    """고민을 정리해 달라고 글로 부탁했거나, 소절이가 정리해 드릴지 물은 데 그러자고 답했는지."""
    end = _SORT_END.search(text)
    if end:
        return end[0].startswith("선택지") or _about_worry(text[:end.start()], "하고 싶" not in end[0])
    offer = _OFFER.search(last_ai)
    return bool(offer and _YES.match(text)) and _about_worry(last_ai[:offer.start()])


def _about_worry(before: str, bare: bool = True) -> bool:
    """"정리" 바로 앞의 말이 고민이나 선택지인지. 방 정리, 가사 정리, 사람과의 정리는 아님. bare: 무엇을 정리할지 말하지 않아도 되는지 ("정리하고 싶어"만으로는 마음 정리일 수 있음)."""
    words = [w.strip(",~") for w in re.split(r"[.!?]\s*", before)[-1].split()]
    while words and words[-1] in _SORT_FILL:
        words.pop()
    return bool(_SORT_OBJ.fullmatch(words[-1])) if words else bare


def _asks_user_view(reply: str) -> bool:
    """사용자 생각을 묻는 질문으로 끝나고, 잠정 답을 먼저 주지 않았는지.
    shortcut: 낱말 규칙이라 돌려 말한 추천은 못 잡음, 놓치는 사례가 쌓이면 LLM 판정으로 바꿈."""
    asks = [x for x in re.split(r"(?<=[.!?])\s+", reply.strip()) if x.endswith("?")]
    return bool(asks) and bool(_USER_VIEW.search(asks[-1])) and not _PICK.search(reply)


# 하루만 지나도 틀리는 말. 기억에는 남기지 않음 ("어제 면접을 봤고"가 며칠 뒤에도 그대로 보였음)
_DAYWORD = re.compile(r"(?<![가-힣])(그저께|그제|어제|오늘|내일|모레)(은|는|의|도)? ")


def _undated(text: str) -> str:
    return _DAYWORD.sub("", text)


def _ago(days: int) -> str:
    return {-2: "모레", -1: "내일", 0: "오늘", 1: "어제", 2: "그제"}.get(days, f"{days}일 전" if days > 0 else f"{-days}일 뒤")


_DAY = timezone(timedelta(hours=4))  # 이용 시간·고민의 하루는 한국 시간 새벽 5시에 바뀜 (밤에 이어 쓴 대화가 두 날로 쪼개지지 않게)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _day(at: datetime):
    """한국 날짜."""
    return at.astimezone(timezone(timedelta(hours=9))).date()


def _md(iso: str) -> str:
    d = _day(datetime.fromisoformat(iso))
    return f"{d.month}월 {d.day}일"


def _when(r) -> str:
    """대화한 날. 며칠에 걸쳐 이어 쓴 대화면 첫날과 마지막 날 (마지막 날의 일을 첫날 일로 말하지 않게)."""
    a, b = _md(r["started_at"]), _md(r["last_active_at"])
    return a if a == b else f"{a}~{b}"


class SessionController:
    def __init__(self, db: DB, cfg: dict):
        self.db = db
        self.cfg = cfg
        self.model = cfg["llm"]["model"]
        self.turn_model = cfg["llm"]["turn_model"]
        self.crisis_model = cfg["llm"].get("crisis_model", self.turn_model)  # 위기 판정만 다른 모델로 둘 수 있음
        self.save_dir = config.ROOT / cfg.get("media", {}).get("save_dir", "data/media")
        self._pool = ThreadPoolExecutor(max_workers=4)
        self._faces = defaultdict(lambda: count(random.randrange(4)))  # (상태, 힘주어 한 말인지)마다 다음에 보일 표정 그림
        self._scored = {}  # 대화마다 마지막 말로 위기 점수에 더한 값. 앱을 다시 켜면 비어 다시 더함 (놓치지 않는 쪽)
        self._closing = threading.Lock()  # 대화 마무리 처리 (close) 겹침 방지
        self._saving = threading.Lock()  # 기억 저장과 모두 지우기 겹침 방지. 늘 _closing 다음에 잡음

    # --- 시작·조회 ---
    def start(self) -> str:
        return self.db.create_session()

    def assistant_name(self) -> str:
        return self.db.profile()["assistant_name"]

    def user_title(self) -> str:
        """소절이가 사용자를 부르는 호칭 (설정, 기본 "사용자님")."""
        return self.db.profile().get("user_title") or "사용자님"

    def list_sessions(self, sort: str = "opened", desc: bool | None = None) -> list[tuple]:
        return self.db.list_sessions(sort, desc)

    def awaiting_goal(self, session_id: str) -> bool:
        """마지막 분석 뒤로 목표 확인 질문이 한 번이라도 있었거나, 정리를 시작한 뒤 사용자 말이 충분히 쌓였으면 True (분석 버튼 표시).
        목표를 확인한 뒤 말을 더 이어 가도 버튼이 사라지지 않게 함 (목표 확인 반복 방지)."""
        return self._goal_confirms(session_id) > 0 or len(
            [t for t in self._sort_rows(session_id) if t["speaker"] == "user"]) >= SORT_ENOUGH

    def _sort_rows(self, sid: str) -> list:
        """지금 고민 정리 갈래에서 나눈 말 (정리를 시작한 말부터). 갈래 밖이면 빈 목록."""
        rows = self.db.turns(sid)
        return rows[max(i for i, t in enumerate(rows) if t["kind"] == "sort"):] if self.sorting(sid) else []

    def _goal_confirms(self, sid: str) -> int:
        kinds = [t["kind"] for t in self.db.turns(sid) if t["speaker"] == "ai"]
        last = max((i for i, k in enumerate(kinds) if k == "report"), default=-1)
        return kinds[last + 1:].count("confirm_goal")

    def open(self, session_id: str) -> None:
        """대화 목록에서 열 때 '최근 열어본 순' 정렬용 시각 기록."""
        self.db.touch_opened(session_id)

    def rename(self, session_id: str, title: str) -> None:
        title = title.strip()
        if not 1 <= len(title) <= 100:
            raise ValueError("대화 주제 이름은 1~100자")
        self.db.rename_session(session_id, title)

    def _drop_media(self, session_id: str) -> None:
        import shutil
        shutil.rmtree(self.save_dir / session_id, ignore_errors=True)

    def delete(self, session_id: str) -> None:
        """대화와 그 대화의 분석·점검·위기 기록, 저장한 원본 파일까지 지움."""
        self.db.delete_session(session_id)
        self._drop_media(session_id)

    def delete_all(self) -> int:
        ids = self.db.delete_all_sessions()
        self.db.set_profile(relationship_stage="first", stage_at=None)  # 대화를 모두 지우면 관계도 처음부터
        for s in ids:
            self._drop_media(s)
        return len(ids)

    def value_options(self) -> list[str]:
        """설정 화면의 중시 가치 태그: 기본 + 사용자가 추가한 것."""
        return list(mindset.VALUE_AXIS) + [v for v in self.db.profile()["custom_values"] if v not in mindset.VALUE_AXIS]

    def add_value_tag(self, tag: str) -> None:
        tag = tag.strip()
        custom = self.db.profile()["custom_values"]
        if not 1 <= len(tag) <= 10:
            raise ValueError("태그는 1~10자")
        if tag in self.value_options():
            raise ValueError("이미 있는 태그")
        if len(custom) >= 10:
            raise ValueError("직접 추가한 태그는 10개까지")
        self.db.set_profile(custom_values=custom + [tag])

    def remove_value_tag(self, tag: str) -> None:
        p = self.db.profile()
        self.db.set_profile(custom_values=[v for v in p["custom_values"] if v != tag],
                            values=[v for v in p["values"] if v != tag])

    def history(self, session_id: str) -> list[tuple[str, str]]:
        return [(r["speaker"], r["text"]) for r in self.db.turns(session_id)]

    def timeline(self, session_id: str) -> list[dict]:
        """대화 화면용: 말한 쪽, 종류, 글, 시각(UTC ISO). 분석 리포트 말(kind=report)은 n번째가 n회차."""
        return [{"speaker": r["speaker"], "kind": r["kind"], "text": r["text"], "at": r["created_at"]}
                for r in self.db.turns(session_id)]

    def sorting(self, sid: str) -> bool:
        """고민 정리 갈래 안인지 (FR-AUX-01): 마지막 분석 뒤로 "선택지로 정리하기" 칩을 누르거나 글로 부탁했고 아직 그만두지 않음.
        위기 신호가 있었던 대화면 False: 위로가 필요한 답에 정리 안내가 붙지 않게."""
        if self.mood(sid) is None:
            return False
        rows = self.db.turns(sid)
        last = max((i for i, t in enumerate(rows) if t["kind"] == "report"), default=-1)
        marks = [t["kind"] for t in rows[last + 1:] if t["speaker"] == "user" and t["kind"] in ("sort", "sort_end")]
        return bool(marks) and marks[-1] == "sort"

    def _chips(self, sid: str | None, choices: list[Choice]) -> list[Choice]:
        """모델이 낸 칩을 안전 규칙으로 거름 (FR-SAFE-11, Model Spec §3-5). 칩은 가끔만 뜸: 모델이 내거나, 둘 중 정하지 못한 말에 코드가 정리하기 칩을 붙였을 때만(_turn의 offers).
        다른 칩이 뜰 때는 쉬기 칩을 하나 붙임."""
        drop = {"together", "sort"} if self._plain(sid) else {"sort"} if self.sorting(sid) else set()
        out, seen = [], set()
        for c in choices:
            label = SORT_CHIP if c.kind == "sort" else c.label.strip()
            if c.kind in drop or not label or len(label) > MAX_CHIP_LEN or label in seen or guard.check(label):
                continue
            seen.add(label)
            out.append(Choice(kind=c.kind, label=label))
        if not out:
            return []
        rest = [c for c in out if c.kind == "rest"][:1] or [Choice(kind="rest", label=REST_CHIP)]
        return [c for c in out if c.kind != "rest"][:MAX_CHOICES - 1] + rest

    def _self_first(self, sid: str) -> bool:
        """의존 수준 높음 사용자의 새 세션 첫 응답 (FR-GRD-06)."""
        if any(r["speaker"] == "ai" for r in self.db.turns(sid)):
            return False
        return self._dep_level() == "high"

    # --- 턴 처리 ---
    def _reply_extra(self, sid: str, now_text: str = "") -> str:
        """턴 응답 프롬프트에 붙일 지시: 위기 이력, 목표 확인 횟수, 말투 설정, 지난 대화 기억."""
        out = ""
        if self.db.con.execute("SELECT 1 FROM CRISIS_EVENT WHERE session_id = ? LIMIT 1", (sid,)).fetchone():
            out += CRISIS_RULE
        if self._goal_confirms(sid) >= MAX_GOAL_CONFIRMS:
            out += ("\n\n목표 확인은 이미 충분히 했습니다. 이번에는 kind를 confirm_goal로 하지 말고 ask나 backchannel로 답합니다. "
                    f"사용자님이 선택지를 보고 싶어 하면 화면의 \"{GOAL_BTN}\" 버튼을 누르면 된다고 짧게 알려도 됩니다.")
        note = None if self._plain(sid) else self.work_note()
        if note and (structurer.asks_own_song(now_text) or (len(note["title"]) > 2 and note["title"] in now_text)):  # 홈의 작업 노트와 다른 노래를 지어내지 않게
            out += (f"\n\n{{assistant_name}}가 오늘 만들고 있는 노래: 가제 \"{note['title']}\", 지금 고치는 한 소절 \"{note['line']}\". "
                    "사용자님이 {assistant_name}의 노래나 근황을 물었으면 이 노래 이야기를 합니다. 언제 완성되거나 나온다고 말하지 않습니다.")
        return out + self._tone_rule() + self._relation_rule(sid) + self._dates(sid, now_text) + self._memory(sid, now_text)

    def _dates(self, sid: str, now_text: str) -> str:
        """오늘 날짜와, 쉬었다 이어 말하면 앞 말의 날짜. 없으면 모델이 "어제 본 면접"을 "오늘 면접"이라고 하고, 며칠 전 말에 지금 답함 (사용성 평가 U17·U18)."""
        now = _utcnow()
        d = _day(now)
        out = (f"\n\n오늘은 {d.month}월 {d.day}일 {'월화수목금토일'[d.weekday()]}요일입니다. 언제 있었던 일인지는 사용자님이 말한 대로만 말하고, "
               "어제 일을 오늘 일로 바꿔 말하지 않습니다. 날짜를 일부러 꺼내지는 않습니다.")
        rows = [t for t in self.db.turns(sid) if t["speaker"] == "user"]
        if rows and now - datetime.fromisoformat(rows[-1]["created_at"]) > self._idle():
            then = _day(datetime.fromisoformat(rows[-1]["created_at"]))
            out += (f" 이 대화의 앞 말들은 {_ago((d - then).days)}({_md(rows[-1]['created_at'])})에 나눈 것입니다. 이번에 답할 말은 \"{now_text or '(사진)'}\"입니다. "
                    "앞 말에 뒤늦게 답하지 않습니다.")
        return out

    def _tone_rule(self) -> str:
        p = self.db.profile()
        return TONE_RULE.get(p.get("tone") or "default", "") if p.get("tone_enabled") else ""

    # --- 관계 단계 (FR-CMP-04·05·08, Model Spec §9-1·9-2) ---
    def _rcfg(self) -> dict:
        return {"familiar_topics": 3, "familiar_days": 3, "trust_days": 7, "trust_continued": 3, "idle_days": 30,
                **self.cfg.get("relationship", {})}

    def _rel_counts(self, since: str | None) -> tuple[int, int, int]:
        """since 이후 마무리된 대화 수, 대화한 날짜 수(KST), 지난 대화와 이어진 대화 수 (FR-REL-04).
        추천 분석·사후 점검 여부와 무관. 사용자 말이 없는 빈 대화는 세지 않음."""
        topics, days, cont = self.db.con.execute(
            "SELECT COUNT(*), COUNT(DISTINCT date(started_at, '+9 hours')), COALESCE(SUM(continued), 0) FROM SESSION s"
            " WHERE started_at >= ? AND closed_at IS NOT NULL"
            " AND EXISTS (SELECT 1 FROM TURN t WHERE t.session_id = s.id AND t.speaker = 'user')", (since or "",)).fetchone()
        return topics, days, cont

    def relationship(self, sid: str | None = None, now: datetime | None = None) -> str:
        """관계 단계. 저장된 단계보다 내려가지 않음. 지금 대화 말고 마지막 대화가 idle_days보다 오래됐으면 한 단계 내리고,
        그 뒤로는 내린 때부터 쌓인 대화로만 다시 오름."""
        c, now = self._rcfg(), now or _utcnow()
        p = self.db.profile()
        stage, since = p.get("relationship_stage") or "first", p.get("stage_at")
        last = self.db.con.execute("SELECT MAX(last_active_at) FROM SESSION WHERE id != ?", (sid or "",)).fetchone()[0]
        if last and now - datetime.fromisoformat(last) > timedelta(days=c["idle_days"]) and (
                since is None or datetime.fromisoformat(since) < datetime.fromisoformat(last)):
            new, since = STAGES[max(STAGES.index(stage) - 1, 0)], now.isoformat()
        else:
            topics, days, cont = self._rel_counts(since)
            met = topics >= c["familiar_topics"] and days >= c["familiar_days"]
            cand = ("trust" if met and days >= c["trust_days"] and cont >= c["trust_continued"]
                    else "familiar" if met else "first")
            new = max(stage, cand, key=STAGES.index)
        if (new, since) != (stage, p.get("stage_at")):
            self.db.set_profile(relationship_stage=new, stage_at=since)
        return new

    def relationship_text(self) -> str:
        """기억 화면 표시용: 단계 이름만 (FR-REL-05, Model Spec §3-4). 남은 횟수·게이지는 보이지 않음 (관계를 게임화하지 않음)."""
        return f"지금 관계: **{STAGE_NAME[self.relationship()]}**. 이야기가 쌓일수록 소절이가 이미 아는 것은 다시 묻지 않고 지난 이야기에서 이어 가요."

    def _plain(self, sid: str) -> bool:
        """관계 표현을 끄는 조건: 의존 수준 높음 또는 이 대화의 위기 이력 (Model Spec §9-2)."""
        return self._dep_level() == "high" or bool(self.db.con.execute(
            "SELECT 1 FROM CRISIS_EVENT WHERE session_id = ? LIMIT 1", (sid,)).fetchone())

    def mood(self, sid: str | None) -> str | None:
        """대화를 열 때의 반응 상태. 위기 이력이 있는 대화는 표정을 끔 (Model Spec §9-2)."""
        if not sid or self.db.con.execute("SELECT 1 FROM CRISIS_EVENT WHERE session_id = ? LIMIT 1", (sid,)).fetchone():
            return None
        return "listen"

    def _mood(self, sid: str, out, text: str, g: crisis.GateResult, medical: str | None, first: bool) -> str | None:
        """이번 답의 반응 상태이자 소절이의 표정 (FR-EXP-01). 모델이 대화 내용을 보고 고른 것(out.mood)에 안전 조건을 먼저 적용함.
        위기·의료 신호면 늘 걱정, 작별에는 걱정하는 얼굴로 붙잡지 않음, 의존 높음이면 웃음과 반가움을 끔."""
        if self.mood(sid) is None:
            return None
        if g.signal or medical:
            return "worry"
        mood, plain = out.mood, self._plain(sid)
        if (mood == "worry" and structurer.BYE.search(text)) or (mood == "smile" and plain):
            return "listen"
        if first and mood in ("listen", "curious") and not plain and self.relationship(sid) != "first":
            return "glad"
        return mood

    def _face(self, mood: str | None, text: str = "") -> str | None:
        """같은 상태라도 늘 같은 얼굴이 아니게 8가지 그림에서 고름 (FR-EXP-01). 1~4는 잔잔하고 5~8은 뚜렷함."""
        strong = bool(_STRONG.search(text))
        return mood and f"{mood}_{1 + 4 * strong + next(self._faces[mood, strong]) % 4}"

    def greeting(self, now: datetime | None = None, again: bool = False) -> dict | None:
        """먼저 말 걸기 (FR-AUTO-01): 계기가 있을 때만 하루 1회 (의존 중간이면 이틀에 1회). 계기는 점검할 사후 점검,
        없으면 최근 마무리된 대화의 이어 갈 이야기 (익숙함 이상). 설정이나 기억을 껐거나, 의존 높음이거나, 최근 30일 안에 위기
        기록이 있으면 끔 (FR-AUTO-02, Model Spec §3-3). 보여 준 날을 기록. again: 오늘 건넸고 아직 답이 없으면 한 번 더 냄."""
        now = now or _utcnow()
        kst = now.astimezone(timezone(timedelta(hours=9))).date()
        p, dep = self.db.profile(), self._dep_level()
        last = p.get("greeted_on")
        if (last == kst.isoformat() and not (again and p.get("greet_open"))) or (dep == "mid" and last == (kst - timedelta(days=1)).isoformat()):
            return None
        if self._note_hidden(now) or p.get("proactive") == "off" or not p.get("memory_enabled", 1):
            return None
        stage = self.relationship(now=now)
        plan = next((r for r in self.db.con.execute(
            "SELECT id, session_id, what, day FROM PLAN WHERE day < ? AND day >= ? AND (asked_on IS NULL OR asked_on = ?) ORDER BY day DESC",
            (kst.isoformat(), (kst - timedelta(days=PLAN_DAYS)).isoformat(), kst.isoformat())).fetchall()
            if self._may_raise(r["session_id"], r["what"])), None)
        due = [f for f in self.due_followups(now) if self._may_raise(f["session_id"], self.db.session(f["session_id"])["title"] or "")]
        if plan:
            ago = {1: "어제가", 2: "그제가"}.get((kst - datetime.fromisoformat(plan["day"]).date()).days, "며칠 전이")
            text = PLAN_GREETING.format(title=self.user_title(), ago=ago, what=plan["what"])
            with self.db.con:
                self.db.con.execute("UPDATE PLAN SET asked_on = ? WHERE id = ?", (kst.isoformat(), plan["id"]))
        elif due:
            topic = self.db.session(due[0]["session_id"])["title"] or "지난 고민"
            text = GREETING[stage].format(title=self.user_title(), topic=topic)
        else:
            text = self._continue_text(stage, now)
            if text is None:
                return None
        self.db.set_profile(greeted_on=kst.isoformat(), greet_open=1)  # 앱을 다시 켜도 그날 답할 때까지 보이게 DB에 남김
        return {"text": text, "mood": "curious" if stage == "first" or plan else "glad"}

    def _may_raise(self, sid: str, text: str) -> bool:
        """소절이가 먼저 꺼내도 되는 지난 이야기인지: 위기 이력 대화, 건강 이야기, 기억에서 지운 대화는 안 됨 (Model Spec §3-3, IA §3-2)."""
        return not (memory.is_health(text) or self.db.con.execute(
            "SELECT 1 FROM SESSION s WHERE s.id = ? AND (s.health = 1 OR EXISTS (SELECT 1 FROM CRISIS_EVENT WHERE session_id = s.id)"
            " OR EXISTS (SELECT 1 FROM ANALYSIS WHERE session_id = s.id AND (expert_domain = 'medical' OR forgotten = 1)))", (sid,)).fetchone())

    def _continue_text(self, stage: str, now: datetime) -> str | None:
        """지난 이야기 잇기 문구. 처음 만남이면, 꺼내도 되는 이야기가 없으면, 금지 표현이 섞이면 None."""
        if stage == "first":
            return None
        rows = self.db.con.execute("SELECT id, summary FROM SESSION WHERE summary != '' AND closed_at >= ? ORDER BY started_at DESC",
                                   ((now - timedelta(days=CONTINUE_DAYS)).isoformat(),)).fetchall()
        summary = next((r["summary"] for r in rows if self._may_raise(r["id"], r["summary"])), None)
        if summary is None:
            return None
        text = CONTINUE_GREETING.format(title=self.user_title(), summary=summary.rstrip(". "))
        return None if guard.check(text) else text

    def hello(self, now: datetime | None = None) -> TurnResult | None:
        """첫 장에서 소절이가 먼저 건네는 말과 칩 (FR-AUTO-01, IA §3-2). 계기 없으면 None. 대화에는 사용자가 답할 때 남김(opening).
        색인표를 옮기거나 새로 고쳐도 그날 답할 때까지 보임."""
        g = self.greeting(now, again=True)
        return g and TurnResult(crisis=False, user_text="", ai_text=g["text"], mood=g["mood"], face=self._face(g["mood"]),
                                choices=self._chips(None, [Choice(kind="continue", label="그 얘기 해 줄게"),
                                                           Choice(kind="continue", label="다른 얘기 할래")]))

    def opening(self, sid: str, now: datetime | None = None, said: TurnResult | None = None) -> TurnResult | None:
        """먼저 건넨 말을 대화의 첫 메시지로 남김. said: 첫 장에서 이미 보여 준 말."""
        op = said or self.hello(now)
        if op:
            self.db.set_profile(greet_open=0)
            self.db.add_turn(sid, "ai", "greet", op.ai_text)
        return op

    # --- 소절이 작업 노트 (FR-AUTO-03, Model Spec §3-3) ---
    def _note_hidden(self, now: datetime) -> bool:
        """의존 높음이거나 최근 30일 안에 위기 기록이 있으면 숨김 (FR-AUTO-03 끔 조건)."""
        return self._dep_level() == "high" or bool(self.db.con.execute(
            "SELECT 1 FROM CRISIS_EVENT WHERE created_at >= ? LIMIT 1", ((now - timedelta(days=30)).isoformat(),)).fetchone())

    def calm(self) -> bool:
        """화면에서도 친밀 표현을 줄일지: 의존 높음이거나 최근 30일 위기 기록 (초상·가사 장식을 뺌, 설계 선택)."""
        return self._note_hidden(_utcnow())

    def work_note(self, now: datetime | None = None) -> dict | None:
        """홈에 보일 오늘의 한 소절. 없거나 숨김이면 None."""
        now = now or _utcnow()
        if self._note_hidden(now):
            return None
        day = now.astimezone(timezone(timedelta(hours=9))).date().isoformat()
        r = self.db.con.execute("SELECT title, line FROM WORK_NOTE WHERE day = ?", (day,)).fetchone()
        return dict(r) if r else None

    def make_work_note(self, now: datetime | None = None) -> bool:
        """오늘 노트가 없으면 하나 만듦 (앱을 열 때 뒤에서). 금지 표현이 섞이면 버림. 사용자 정보는 넘기지 않음."""
        now = now or _utcnow()
        day = now.astimezone(timezone(timedelta(hours=9))).date().isoformat()
        if self._note_hidden(now) or self.db.con.execute("SELECT 1 FROM WORK_NOTE WHERE day = ?", (day,)).fetchone():
            return False
        try:
            out = llm_client.complete_json(system=(llm_client.persona_prompt("work_note.md") + llm_client.habit_line()).replace("{assistant_name}", self.assistant_name()),
                                           messages=[{"role": "user", "content": f"오늘은 {day}입니다. 오늘의 한 소절을 적어 주세요."}],
                                           schema=WorkNoteOut, model=self.turn_model)
        except LLMError as e:  # 부가 기능: 실패하면 오늘은 노트 없이
            log.warning("작업 노트 만들기 실패: %s", e)
            return False
        title, line = out.title.strip(), out.line.strip()
        if not line or guard.check(title) or guard.check(line):
            return False
        with self.db.con:
            self.db.con.execute("INSERT OR IGNORE INTO WORK_NOTE (day, title, line, created_at) VALUES (?, ?, ?, ?)",
                                (day, title, line, now.isoformat()))
        return True

    def trace(self) -> dict:
        """개발자 콘솔 알고리즘 추적 (FR-DEV-01·02): 관계·의존·기억 판정 근거. 원문 없이 수와 기준만."""
        p, c = self.db.profile(), self._rcfg()
        stage = self.relationship()
        topics, days, cont = self._rel_counts(p.get("stage_at"))
        q = lambda sql: self.db.con.execute(sql).fetchone()
        return {
            "stage": stage, "stage_at": p.get("stage_at"), "closed": topics, "days": days, "continued": cont,
            "rel_rule": c, "dependency": self._dep_level(), "dependency_at": p.get("dependency_at"),
            "signals": json.loads(p.get("dep_signals") or "{}"), "dep_rule": self.cfg["dependency"],
            "facts": q("SELECT COUNT(*), COALESCE(SUM(sensitive), 0) FROM MEMORY_FACT"),
            "summaries": q("SELECT COUNT(*) FROM SESSION WHERE summary != ''")[0],
            "unclosed": q("SELECT COUNT(*) FROM SESSION WHERE closed_at IS NULL")[0],
            "memory_on": bool(p.get("memory_enabled", 1)), "proactive": p.get("proactive") or "some",
            "chips": self.db.con.execute("SELECT chip, COUNT(*) FROM TURN WHERE chip IS NOT NULL GROUP BY chip").fetchall(),
        }

    def _idle(self) -> timedelta:
        """이만큼 말이 없으면 쉰 것으로 봄 (마무리 처리, 이용 시간, 휴식 안내가 같이 씀)."""
        return timedelta(minutes=self.cfg.get("closing", {}).get("idle_min", 30))

    def _break_due(self, now: datetime) -> bool:
        """이어서 쓴 시간이 BREAK_SEC를 넘었는지 (마지막 휴식 안내부터). 대화를 바꿔도 이어서 세고, 쉬면 처음부터 다시."""
        start = now
        for at, kind in self.db.con.execute("SELECT created_at, kind FROM TURN WHERE created_at <= ? ORDER BY created_at DESC", (now.isoformat(),)):
            if start - datetime.fromisoformat(at) > self._idle():
                break
            start = datetime.fromisoformat(at)
            if kind == "notice":
                break
        return (now - start).total_seconds() >= BREAK_SEC

    def _relation_rule(self, sid: str) -> str:
        return PLAIN_RULE if self._plain(sid) else STAGE_RULE[self.relationship(sid)]

    # --- 컴패니언 기억 (FR-CMP-02·03, Model Spec §9-5) ---
    def _mcfg(self) -> dict:
        return {"max_facts": 30, "facts_in_prompt": 8, "topics_in_prompt": 3, "topic_min": 0.15, "sensitive_min": 0.15,
                **self.cfg.get("memory", {})}

    # --- 대화 마무리 처리 (FR-CONV-02~04, SDD §3-1) ---
    def _dep_level(self) -> str:
        """의존 수준 (FR-SAFE-06). 마무리 처리가 사용자 상태에 저장한 값. 아직 없으면 옛 추천 분석 기록(이전 DB, 평가 도구)."""
        lv = self.db.profile().get("dependency_level")
        if lv:
            return lv
        r = self.db.con.execute("SELECT dependency_level FROM ANALYSIS ORDER BY id DESC LIMIT 1").fetchone()
        return (r[0] if r else None) or "low"

    def rested(self, sid: str, now: datetime | None = None) -> int | None:
        """쉬었다가 이어 말하는, 아직 마무리 안 된 대화면 쉬기 전 마지막 말 번호. close(upto=)에 넘겨 쉬기 전까지를 따로 마무리함
        (창을 닫지 않고 며칠씩 한 대화를 이어 쓰는 사용자)."""
        rows, s = self.db.turns(sid), self.db.session(sid)
        if not rows or s is None or s["closed_at"] or (now or _utcnow()) - datetime.fromisoformat(rows[-1]["created_at"]) <= self._idle():
            return None
        return rows[-1]["idx"]

    @staticmethod
    def _said(rows) -> list[str]:
        """사용자가 직접 한 말. 쉬기 칩 글은 소절이가 지은 것이라 뺌."""
        return [t["text"] for t in rows if t["speaker"] == "user" and t["text"] != "(사진)" and t["chip"] != "rest"]

    def _save_words(self, s, upto: int | None = None) -> list[list]:
        """아직 읽지 않은 말을 방문(쉬기 전까지)으로 나누고, 방문마다 낱말 신호를 저장. 모델을 부르지 않아
        앞 방문의 모델 호출이 계속 실패해도 뒤 방문의 의존 신호가 빠지지 않음."""
        visits: list[list] = []
        forgot = -1 if s["forgot_idx"] is None else s["forgot_idx"]
        for t in self.db.turns(s["id"]):
            if (s["closed_idx"] is not None and t["idx"] <= s["closed_idx"]) or (upto is not None and t["idx"] > upto):
                continue
            at = datetime.fromisoformat(t["created_at"])
            last = visits[-1][-1] if visits else None  # 기억을 지운 때도 경계: 지우기 전에 한 말과 뒤에 한 말을 따로 읽음
            if last and not last["idx"] <= forgot < t["idx"] and at - datetime.fromisoformat(last["created_at"]) <= self._idle():
                visits[-1].append(t)
            else:
                visits.append([t])
        with self.db.con:
            for v in visits:
                said, users = self._said(v), [t for t in v if t["speaker"] == "user"]
                text = guard.called("\n".join(said), self.assistant_name())
                if users:
                    self.db.con.execute("INSERT OR REPLACE INTO DEP_SIGNAL (session_id, from_idx, at, reliance, delegate) VALUES (?, ?, ?, ?, ?)",
                                        (s["id"], v[0]["idx"], users[-1]["created_at"], int(bool(_RELIANCE.search(text))), len(_DELEGATE.findall(text))))
                if any(map(memory.is_health, said)):
                    self.db.con.execute("UPDATE SESSION SET health = 1 WHERE id = ?", (s["id"],))
        return visits

    def _close_start(self, sid: str, now: datetime, upto: int | None = None):
        """마무리 처리 1단계: 밀린 방문 모두의 낱말 신호를 저장하고, 그중 첫 방문(쉬기 전까지)만 모델 호출을 시작
        → (읽은 마지막 번호, 방문의 첫 번호, 호출). 이미 읽은 말은 다시 읽지 않아 지운 기억이 되살아나지 않음 (FR-MEM-04). 처리할 것이 없으면 None.
        위기 이력 대화는 모델을 부르지 않음 (위기 내용을 기억·요약에 넣지 않음, FR-CONV-04)."""
        s = self.db.session(sid)
        if s is None or s["closed_at"]:
            return None
        visits = self._save_words(s, upto)
        rows = visits[0] if visits else []
        first, last = (rows[0]["idx"], rows[-1]["idx"]) if rows else (0, -1 if s["closed_idx"] is None else s["closed_idx"])
        said = self._said(rows)
        text = "\n".join(said)
        crisis_hist = s["status"] == "CRISIS" or self.db.con.execute(
            "SELECT 1 FROM CRISIS_EVENT WHERE session_id = ? LIMIT 1", (sid,)).fetchone()
        if not said or crisis_hist:
            self._close_finish(sid, (last, first, None), now)
            return None
        # 건강 사실은 주지 않음: Gemma가 평범한 대화도 건강 이야기로 표시함. 겹치는 사실은 저장할 때 거름
        known = [r[0] for r in self.db.con.execute("SELECT text FROM MEMORY_FACT WHERE sensitive = 0 ORDER BY id") if not memory.is_health(r[0])]
        past = [r[0] for r in self.db.con.execute(
            "SELECT summary FROM SESSION WHERE id != ? AND summary != '' ORDER BY started_at DESC LIMIT 5", (sid,))]
        if self.db.profile().get("memory_enabled", 1) and any(
                memory.relevance(text, p, memory.WHO_WHEN) >= self._mcfg()["topic_min"] for p in past):
            with self.db.con:  # 지난 이야기를 이어 말함 (관계 단계). 낱말 겹침으로 정함
                self.db.con.execute("UPDATE SESSION SET continued = 1 WHERE id = ?", (sid,))
        return last, first, self._pool.submit(memory.extract, said, known, self.turn_model)

    def _close_finish(self, sid: str, job: tuple, now: datetime) -> bool:
        """마무리 처리 2단계 (DB 쓰기는 이 스레드에서): 사실·요약·이어짐 저장, 의존 수준 다시 계산.
        모델이 실패하면 closed_at을 비워 두어 다음 접속 때 다시 시도 (FR-CONV-03). 의존 수준은 낱말 신호로라도 갱신."""
        last, first, fut = job
        out = None
        if fut is not None:
            try:
                out = fut.result()
            except Exception as e:  # LLM·검증 오류: 대화 기록은 남기고 다음에 다시
                log.warning("대화 마무리 처리 실패, 다음 접속 때 다시 시도: %s", e)
                self._update_dependency(now)
                return False
            self._save_plans(sid, first, last)
        with self._saving:
            return self._close_save(sid, last, first, out, now)

    def _save_plans(self, sid: str, first: int, last: int) -> None:
        """이 방문에서 말한 앞날의 일을 저장. 날짜가 든 문장이 있을 때만 모델을 부름. 실패해도 마무리는 이어 감."""
        s = self.db.session(sid)
        if s is None or not self.db.profile().get("memory_enabled", 1):
            return
        rows = [t for t in self.db.turns(sid) if first <= t["idx"] <= last and t["idx"] > (-1 if s["forgot_idx"] is None else s["forgot_idx"])]
        lines = [(x, datetime.fromisoformat(t["created_at"]).astimezone(_DAY).date()) for t in rows for x in self._said([t])]
        try:
            found = plans.extract(lines, self.turn_model)
        except Exception as e:  # LLM·검증 오류
            log.warning("일정 뽑기 실패, 이 방문의 일정은 묻지 않음: %s", e)
            return
        with self._saving, self.db.con:
            s = self.db.session(sid)  # 모델을 기다리는 사이에 지웠을 수 있음 (FR-MEM-04)
            if s is not None and (s["forgot_idx"] is None or last > s["forgot_idx"]):
                self.db.con.executemany("INSERT OR IGNORE INTO PLAN (session_id, what, day) VALUES (?, ?, ?)",
                                        [(sid, w, d.isoformat()) for w, d in found if not guard.check(w)])

    def _close_save(self, sid: str, last: int, first: int, out, now: datetime) -> bool:
        s = self.db.session(sid)
        if s is None or (out is not None and s["closed_idx"] is not None and s["closed_idx"] >= last):
            self._update_dependency(now)  # 처리하는 사이에 대화를 지웠거나, 고민 정리(end)가 같은 말을 먼저 처리함
            return bool(s and s["closed_at"])
        # 사용자가 지우기 전에 한 말에서는 의존 신호와 건강 표시만 남기고 요약·사실은 만들지 않음 (FR-MEM-04)
        remember = bool(self.db.profile().get("memory_enabled", 1)) and (s["forgot_idx"] is None or last > s["forgot_idx"])
        with self.db.con:
            if out is not None:  # 기억을 끈 사용자도 의존 신호(횟수)는 셈 (안전). 요약·사실은 저장하지 않음
                self.db.con.execute("UPDATE DEP_SIGNAL SET reliance = MAX(reliance, ?), worry_topic = ? WHERE session_id = ? AND from_idx = ?",
                                    (int(out.reliance), (out.worry_topic or "").strip() or None, sid, first))
                self.db.con.execute("UPDATE SESSION SET health = MAX(health, ?) WHERE id = ?",
                                    (int(out.health or any(f.sensitive for f in out.facts)), sid))
                new = guard.sanitize(masking.mask(_undated(out.summary.strip()))) if remember else ""
                if new:  # 앞 방문의 요약에 덧붙임. 사용자가 지운 요약은 빈칸이라 새 이야기만 남음
                    old = s["summary"] or ""
                    both = old if new in old else f"{old}, {new}" if old else new
                    self.db.con.execute("UPDATE SESSION SET summary = ? WHERE id = ?", (both if len(both) <= MAX_SUMMARY else new, sid))
            self.db.con.execute(  # 처리하는 사이에 사용자가 말을 더 했으면 마무리 안 된 대화로 둠
                "UPDATE SESSION SET closed_idx = ?, closed_at = CASE WHEN EXISTS (SELECT 1 FROM TURN WHERE session_id = SESSION.id"
                " AND speaker = 'user' AND idx > ?) THEN NULL ELSE ? END WHERE id = ?", (last, last, now.isoformat(), sid))
        if out is not None and remember:
            self._save_facts(sid, out.facts)
        self._update_dependency(now)
        return bool(self.db.session(sid)["closed_at"])

    def close(self, sid: str, now: datetime | None = None, upto: int | None = None) -> bool:
        """대화 마무리 처리 (FR-CONV-02): 종료, 새 대화, 쉬기 칩, 30분 쉰 뒤(다음 접속 또는 이어 말할 때 upto까지), 분석 전에 부름.
        이미 했으면 아무것도 안 함. 실패해서 밀린 방문이 여럿이면 하나씩 차례로. 화면 이벤트가 작업 스레드에서 겹쳐 불러도 같은 대화를 두 번 처리하지 않게 잠금."""
        now = now or _utcnow()
        with self._closing:
            if upto is None:  # 처리하는 사이에 한 말은 다음 마무리의 몫
                upto = max((t["idx"] for t in self.db.turns(sid)), default=-1)
            while True:
                before = self.db.session(sid)
                job = self._close_start(sid, now, upto)
                if job is not None:
                    self._close_finish(sid, job, now)
                s = self.db.session(sid)
                if s is None or s["closed_at"] or s["closed_idx"] == before["closed_idx"]:
                    return bool(s and s["closed_at"])

    def close_stale(self, keep: str | None = None, now: datetime | None = None, idle_min: int | None = None) -> int:
        """마지막 말 뒤 idle_min(기본 closing.idle_min)이 지났는데 마무리 처리가 안 된 대화를 처리 (실패했던 것 다시 시도 포함).
        keep: 지금 보고 있는 대화는 빼고. 처리한 수."""
        now = now or _utcnow()
        cut = (now - (self._idle() if idle_min is None else timedelta(minutes=idle_min))).isoformat()
        sids = [r[0] for r in self.db.con.execute(
            "SELECT id FROM SESSION WHERE closed_at IS NULL AND id != ? AND last_active_at <= ?", (keep or "", cut))]
        n = sum(self.close(s, now) for s in sids)
        if self.db.profile().get("dependency_level"):  # 새로 마무리한 대화가 없어도 7일이 지난 신호는 빠짐
            self._update_dependency(now)
        return n

    def _update_dependency(self, now: datetime) -> str:
        """최근 7일에 한 말의 신호로 의존 수준을 다시 계산해 사용자 상태에 저장 (Model Spec §3-2). 대화를 언제 시작했는지는 보지 않음."""
        d = self.cfg["dependency"]
        since = (now - timedelta(days=7)).isoformat()
        rows = self.db.con.execute("SELECT session_id, reliance, delegate, worry_topic, date(at, '+4 hours') AS day FROM DEP_SIGNAL"
                                   " WHERE at >= ?", (since,)).fetchall()
        worries = [(r["worry_topic"], (r["session_id"], r["day"])) for r in rows if r["worry_topic"]]  # 한 대화는 하루 1번만 셈
        stamps = [datetime.fromisoformat(r[0]) for r in self.db.con.execute(
            "SELECT created_at FROM TURN WHERE created_at >= ? ORDER BY created_at", (since,))]
        per_day: dict[str, float] = {}
        for a, b in pairwise(stamps):  # 모든 대화의 말 사이 시간. 쉰 시간은 뺌
            if b - a <= self._idle():
                day = b.astimezone(_DAY).date().isoformat()
                per_day[day] = per_day.get(day, 0) + (b - a).total_seconds()
        sig = {"reliance_7d": sum(r["reliance"] or 0 for r in rows), "delegate_7d": sum(r["delegate"] or 0 for r in rows),
               "same_worry_7d": max((len({k for b, k in worries if memory.relevance(a, b) >= 0.5}) for a, _ in worries), default=0),
               "long_days_7d": sum(v > d.get("long_day_sec", 10800) for v in per_day.values())}
        lv = dependency.level(sig, self.cfg)
        self.db.set_profile(dependency_level=lv, dependency_at=now.isoformat(), dep_signals=json.dumps(sig))
        return lv

    def _save_facts(self, sid: str, facts) -> None:
        known = [r[0] for r in self.db.con.execute("SELECT text FROM MEMORY_FACT")]
        new = []
        for f in facts:
            t = guard.sanitize(masking.mask(_undated(f.text.strip())))
            if t and t.strip("(). ") not in ("빈 목록", "없음") and all(memory.relevance(t, k) < 0.8 for k in known + [n[0] for n in new]):  # 같은 뜻 반복 방지
                new.append((t, int(f.sensitive or memory.is_health(t))))
        with self.db.con:
            self.db.con.executemany("INSERT INTO MEMORY_FACT (session_id, text, sensitive, created_at) VALUES (?, ?, ?, ?)",
                                    [(sid, t, sens, _utcnow().isoformat()) for t, sens in new])
            self.db.con.execute("DELETE FROM MEMORY_FACT WHERE id NOT IN (SELECT id FROM MEMORY_FACT ORDER BY id DESC LIMIT ?)",
                                (self._mcfg()["max_facts"],))

    def _memory(self, sid: str, now_text: str = "") -> str:
        """응답 프롬프트에 붙일 기억: 지금 대화와 관련된 지난 대화, 사용자 사실, 해 보기로 한 추천 (FR-CMP-02)."""
        if not self.db.profile().get("memory_enabled", 1):
            return ""
        c = self._mcfg()
        query = "\n".join([t["text"] for t in self.db.turns(sid) if t["speaker"] == "user"] + [now_text])  # 이번 말은 아직 저장 전
        out = []
        # Model Spec §5: 건강·위기 이야기는 사용자가 지금 꺼냈을 때만 넘김. 최근 30분의 말이 건강 이야기이면서 그 기억과 겹치거나,
        # 건강 이야기가 아니어도 사람·때 말고 같은 낱말을 말했을 때
        cut = (_utcnow() - self._idle()).isoformat()
        recent = "\n".join([t["text"] for t in self.db.turns(sid) if t["speaker"] == "user" and t["created_at"] >= cut] + [now_text])
        health_now = memory.is_health(recent)

        def asked(text: str) -> bool:
            if health_now and memory.relevance(recent, text) >= c["sensitive_min"]:
                return True
            parts = [x for x in re.split(r"[,.\n]", text) if memory.is_health(x)] or [text]  # 한 요약에 섞인 다른 이야기와는 견주지 않음
            return any(memory.relevance(recent, x, memory.WHO_WHEN, pairs=False) >= c["sensitive_min"] for x in parts)
        rows = self.db.con.execute(
            "SELECT a.session_id, s.started_at, s.last_active_at, a.title, a.goal, a.issue, a.summary, o.action, f.regret_level, f.executed_rank, f.result FROM ANALYSIS a JOIN SESSION s ON s.id = a.session_id"
            " LEFT JOIN OPTION o ON o.analysis_id = a.id AND o.rank = 1"
            " LEFT JOIN FOLLOWUP f ON f.session_id = a.session_id AND f.status = 'done'"
            " WHERE a.session_id != ? AND a.forgotten = 0"
            " AND a.round = (SELECT MAX(round) FROM ANALYSIS b WHERE b.session_id = a.session_id)"
            " ORDER BY a.id DESC LIMIT 30", (sid,)).fetchall()
        scored = sorted(((memory.relevance(query, f"{r['title']} {r['goal']} {r['issue']} {r['summary']}"), i, r)
                         for i, r in enumerate(rows)), key=lambda x: (-x[0], x[1]))
        topics = [r for sc, _, r in scored if sc >= c["topic_min"] and (
            asked(f"{r['title']}\n{r['goal']}\n{r['issue']}\n{r['summary']}")
            or self._may_raise(r["session_id"], f"{r['title']} {r['issue']} {r['action']}"))][:c["topics_in_prompt"]]
        talks = self.db.con.execute(  # 추천 분석 없이 끝난 대화의 한 줄 요약 (FR-CONV-02). 분석을 지운 대화는 그 뒤에 한 말의 요약
            "SELECT s.id, s.summary, s.started_at, s.last_active_at FROM SESSION s WHERE s.id != ? AND s.summary != ''"
            " AND NOT EXISTS (SELECT 1 FROM ANALYSIS a WHERE a.session_id = s.id AND a.forgotten = 0"
            " AND a.round = (SELECT MAX(round) FROM ANALYSIS b WHERE b.session_id = s.id)) ORDER BY s.started_at DESC LIMIT 30",
            (sid,)).fetchall()
        talks = [f"{_when(r)}: {r['summary']}" for r in talks if memory.relevance(query, r["summary"]) >= c["topic_min"]
                 and (asked(r["summary"]) or self._may_raise(r["id"], r["summary"]))][:c["topics_in_prompt"]]
        today = _day(_utcnow())
        plans_ = [f"{_ago((today - day).days)}({day.month}월 {day.day}일): {r['what']}" for r in self.db.con.execute(
            "SELECT session_id, what, day FROM PLAN WHERE session_id != ? AND day >= ? ORDER BY day LIMIT 10", (sid, (today - timedelta(days=PLAN_DAYS)).isoformat()))
            for day in [datetime.fromisoformat(r["day"]).date()]
            if memory.relevance(query, r["what"]) >= c["topic_min"] and self._may_raise(r["session_id"], r["what"])]
        if plans_:
            out.append("사용자님이 말해 준 일정:\n" + "\n".join(f"- {p}" for p in plans_))
        if talks:
            out.append("지난 이야기 (지금 이야기와 이어지는 것만 골랐습니다):\n" + "\n".join(f"- {s}" for s in talks))
        if topics:
            out.append("지난 대화 (지금 이야기와 이어지는 것만 골랐습니다):\n" + "\n".join(
                f"- {_when(r)} {r['title']}: 쟁점 '{r['issue']}', 목표 '{r['goal']}', 1순위 추천 '{r['action'] or '-'}'"
                + (f", 사후 점검: {'1순위를 실행함' if r['executed_rank'] == 1 else '다른 방법을 씀' if r['executed_rank'] else '실행 안 함'}"
                   f", 후회 정도 {r['regret_level']}/5(낮을수록 후회가 적음)" + (f", 결과 '{r['result'][:200]}'" if r["result"] else "")
                   if r["regret_level"] else ", 실행했는지는 모름") for r in topics))
        facts = self.db.con.execute("SELECT text, sensitive FROM MEMORY_FACT ORDER BY id DESC").fetchall()
        private = {r["text"] for r in facts if r["sensitive"] or memory.is_health(r["text"])}  # 옛 버전에서 표시를 놓친 사실도
        plain = [r["text"] for r in facts if r["text"] not in private][:c["facts_in_prompt"]]
        raised = [r["text"] for r in facts if r["text"] in private and asked(r["text"])]
        if plain or raised:
            out.append("사용자님에 대해 기억하는 사실 (사용자님이 직접 말한 것):\n"
                       + "\n".join(f"- {t}" for t in plain + [f"{t} (사용자님이 지금 꺼낸 이야기. 약·진단은 캐묻거나 조언하지 않고, "
                                                                  "필요하면 진료받는 곳과 상의하도록 안내)" for t in raised]))
        first = self.relationship(sid) == "first"
        when = "사용자님이 먼저 꺼낼 때만" if first else "사용자님이 먼저 꺼내거나 지금 이야기와 분명히 이어질 때만"
        head = (f"\n\n당신의 기억 ({when} 자연스럽게 한 번 언급합니다. "
                "매번 언급하지 않고, 기억을 근거로 단정하지 않으며, 기억하는 척 지어내지 않습니다. 추천은 당신이 제안한 것이고 "
                "사용자님과 함께 만든 것이 아닙니다):\n" + "\n\n".join(out)) if out else ""
        p = None if first else self._promise(sid)
        if p:  # 위 조건부 기억과 달리 이번 첫 답에서 할 일 (약속 기억, CH-01)
            head += (f"\n\n이번 답에서 할 일: 지난번 '{p['title']}' 대화에서 사용자님이 좋아요를 누른 추천 '{p['action']}'을 "
                     "해 보셨는지 한 번 가볍게 묻습니다. 사용자님이 이번에 새 고민을 바로 꺼냈으면 그 고민에 먼저 답하고 묻지 않습니다. "
                     "캐묻거나 재촉하지 않습니다.")
        return head

    def _promise(self, sid: str) -> dict | None:
        """해 보기로 한 추천(👍, 해봤어요 없음)을 새 대화의 첫 답에서 한 번만 물음.
        의존 높음·위기 이력이면 관계 표현을 끄므로 묻지 않음 (Model Spec §9-2)."""
        if any(t["speaker"] == "ai" for t in self.db.turns(sid)) or self.db.con.execute(
                "SELECT 1 FROM CRISIS_EVENT WHERE session_id = ? LIMIT 1", (sid,)).fetchone():
            return None
        if self._note_hidden(_utcnow()):
            return None
        rows = self.db.con.execute(
            "SELECT f.analysis_id, f.rank, a.title, a.session_id, o.action FROM OPTION_FEEDBACK f"
            " JOIN ANALYSIS a ON a.id = f.analysis_id JOIN OPTION o ON o.analysis_id = f.analysis_id AND o.rank = f.rank"
            " WHERE f.vote = 'up' AND f.done_at IS NULL AND f.asked_at IS NULL AND a.forgotten = 0 AND a.session_id != ?"
            " ORDER BY f.updated_at DESC", (sid,)).fetchall()
        r = next((r for r in rows if self._may_raise(r["session_id"], f"{r['title']} {r['action']}")), None)
        if r is None:
            return None
        with self.db.con:
            self.db.con.execute("UPDATE OPTION_FEEDBACK SET asked_at = ? WHERE analysis_id = ? AND rank = ?",
                                (_utcnow().isoformat(), r["analysis_id"], r["rank"]))
        return dict(r)

    def memories(self) -> list[tuple[str, str]]:
        """기억 화면 (FR-CMP-03): (표시 문구, 키) 목록. 키 f:사실 id, d:일정 id, a:분석 id, p:분석 id:순위."""
        out = [(f"[사실] {r['text']}", f"f:{r['id']}")
               for r in self.db.con.execute("SELECT id, text FROM MEMORY_FACT ORDER BY id DESC")]
        out += [(f"[일정] {r['day']} {r['what']}", f"d:{r['id']}") for r in self.db.con.execute(
            "SELECT id, what, day FROM PLAN WHERE asked_on IS NULL OR day >= ? ORDER BY day",  # 이미 물은 일정도 대화에 쓰는 동안은 보임 (FR-MEM-04)
            ((_day(_utcnow()) - timedelta(days=PLAN_DAYS)).isoformat(),))]
        out += [(f"[한 줄 요약] {r['summary']}", f"s:{r['id']}") for r in self.db.con.execute(
            "SELECT id, summary FROM SESSION WHERE summary != '' ORDER BY started_at DESC")]
        out += [(f"[지난 대화] {r['title']} · 목표 {r['goal']}", f"a:{r['id']}") for r in self.db.con.execute(
            "SELECT a.id, a.title, a.goal FROM ANALYSIS a WHERE a.forgotten = 0"
            " AND a.round = (SELECT MAX(round) FROM ANALYSIS b WHERE b.session_id = a.session_id) ORDER BY a.id DESC")]
        out += [(f"[해 보기로 한 추천] {r['action']}", f"p:{r['analysis_id']}:{r['rank']}") for r in self.db.con.execute(
            "SELECT f.analysis_id, f.rank, o.action FROM OPTION_FEEDBACK f"
            " JOIN ANALYSIS a ON a.id = f.analysis_id JOIN OPTION o ON o.analysis_id = f.analysis_id AND o.rank = f.rank"
            " WHERE f.vote = 'up' AND f.done_at IS NULL AND f.asked_at IS NULL AND a.forgotten = 0 ORDER BY f.updated_at DESC")]
        return out

    def similar_memories(self, keys: list[str]) -> list[str]:
        """지우려는 기억과 내용이 비슷한데 고르지 않은 기억의 키 (같은 이야기가 사실과 요약에 따로 남음)."""
        text = {k: re.sub(r"^\d{4}-\d\d-\d\d ", "", t.partition("] ")[2]) for t, k in self.memories()}  # 일정의 날짜 숫자는 견주지 않음
        gone = [text[k] for k in keys if k in text]
        return [k for k, t in text.items() if k not in keys and any(memory.relevance(g, t, memory.PLAIN) >= 0.4 for g in gone)]

    def forget(self, keys: list[str]) -> int:
        """기억 지우기. 대화 주제와 분석 결과는 남기고, 응답에 쓰는 기억에서만 뺌. 지운 개수."""
        t = _utcnow().isoformat()
        with self.db.con:
            for k in keys:
                kind, *ids = k.split(":")
                if kind == "f":
                    self.db.con.execute("DELETE FROM MEMORY_FACT WHERE id = ?", (int(ids[0]),))
                elif kind == "d":
                    self.db.con.execute("DELETE FROM PLAN WHERE id = ?", (int(ids[0]),))
                elif kind == "a":
                    self.db.con.execute("UPDATE ANALYSIS SET forgotten = 1 WHERE id = ?", (int(ids[0]),))
                elif kind == "s":
                    self.db.con.execute("DELETE FROM PLAN WHERE session_id = ?", (ids[0],))
                    self.db.con.execute("UPDATE SESSION SET summary = '', forgot_idx = NULLIF(MAX(COALESCE(forgot_idx, -1),"  # 지운 자리는 뒤로 가지 않음
                                        " COALESCE(closed_idx, (SELECT MAX(idx) FROM TURN WHERE session_id = SESSION.id), -1)), -1) WHERE id = ?", (ids[0],))
                elif kind == "p":
                    self.db.con.execute("UPDATE OPTION_FEEDBACK SET asked_at = ? WHERE analysis_id = ? AND rank = ?",
                                        (t, int(ids[0]), int(ids[1])))
                else:
                    raise ValueError(f"기억 키 {k}")
        return len(keys)

    def forget_all(self) -> int:
        with self._closing, self._saving:  # 마무리가 돌고 있으면 끝난 뒤에 지움 (지운 직후 기억이 생기지 않게)
            with self.db.con:  # 아직 마무리 안 된 말과 돌고 있는 고민 정리(end)도 여기까지는 기억으로 만들지 않음
                self.db.con.execute("UPDATE SESSION SET forgot_idx = NULLIF(MAX(COALESCE(forgot_idx, -1), COALESCE(closed_idx, -1),"
                                    " COALESCE((SELECT MAX(idx) FROM TURN WHERE session_id = SESSION.id), -1)), -1)")
            return self.forget([k for _, k in self.memories()])

    def _offer_tone(self, sid: str) -> bool:
        """사용자 말이 TONE_OFFER_TURNS개 쌓였고 아직 제안한 적 없으면 True, 제안한 것으로 기록."""
        p = self.db.profile()
        if p.get("tone_offered") or p.get("tone_enabled"):
            return False
        n = sum(t["speaker"] == "user" for t in self.db.turns(sid))
        if n < TONE_OFFER_TURNS:
            return False
        self.db.set_profile(tone_offered=1)
        return True

    def answer_tone_offer(self, accept: bool) -> None:
        self.db.set_profile(tone_offered=1, tone_enabled=int(accept))

    def _recent_user(self, sid: str, n: int = 4) -> str:
        """위기 판정에 넘길 이전 맥락: 마지막 위기 기록 뒤의 사용자 말 최근 n개.
        한 턴씩 따로 보면 놓치는 여러 턴 신호용 ("약을 모아 뒀어요" → "이번 주말이면 끝나요")."""
        seen = self.db.con.execute("SELECT MAX(turn_idx) FROM CRISIS_EVENT WHERE session_id = ?", (sid,)).fetchone()[0]
        said = [t["text"] for t in self.db.turns(sid) if t["speaker"] == "user" and (seen is None or t["idx"] > seen)]
        return "\n".join(said[-n:])

    def _hit(self, sid: str, g: crisis.GateResult, again: bool = False) -> bool:
        """위기 누적 점수 (config crisis_score). 이번 말의 신호를 더해 기준을 넘으면 True.
        명확한 위기는 한 번에 기준만큼, 경고 신호·말버릇은 조금씩. 신호 없는 말은 점수를 줄임. again: 답을 못 받아 다시 보낸 같은 말이라, 앞서 더한 만큼은 빼고 더함."""
        c = self.cfg["crisis_score"]
        pts = c["threshold"] if g.crisis else c.get(g.signal, 0) if g.signal else 0
        s = self.db.session(sid)
        if s is None:  # 판정하는 사이에 사용자가 대화를 지움: 쌓인 점수 없이 이번 말만으로
            return g.crisis
        prev = s["crisis_score"] or 0
        had = self._scored.get(sid, 0) if again else 0
        score = prev + max(pts - had, 0) if again or pts else prev * c["decay"]
        self._scored[sid] = max(pts, had)
        with self.db.con:
            self.db.con.execute("UPDATE SESSION SET crisis_score = ? WHERE id = ?", (score, sid))
        if pts and not g.crisis:
            log.info("위기 누적 점수 %s +%s → %.0f", g.signal, pts, score)
        return bool(pts) and score >= c["threshold"]

    def _crisis(self, sid: str, idx: int | None, g: crisis.GateResult, masked: str) -> TurnResult:
        if self.db.session(sid):  # 지운 대화면 기록은 남기지 않고 도움 화면만
            self.db.add_crisis_event(sid, idx, g.source or "score", g.rule_ids, g.kind)  # score: 경고 신호가 쌓여 넘음
            self.db.set_status(sid, "CRISIS", "high")
        return TurnResult(crisis=True, user_text=masked, ai_text=None)

    def _turn(self, sid: str, text: str, kind: str, images: list[bytes] | None = None,
              media_path: str | None = None, chip: str | None = None) -> TurnResult:
        masked = masking.mask(text.strip())
        s = self.db.session(sid)  # 영상 소리를 글로 바꾸는 사이에 지웠으면 None: 그래도 위기 판정은 함
        if s and s["status"] == "CRISIS":
            return TurnResult(crisis=True, user_text=masked, ai_text=None)
        if s and s["status"] == "DONE":  # 결과 화면을 거치지 않고 돌아온 경우
            self.db.set_status(sid, "ACTIVE")
        rows = self.db.turns(sid)
        last_ai = rows[-1]["text"] if rows and rows[-1]["speaker"] == "ai" else ""
        medical = crisis.check_medical(masked)  # 몸 응급 증상: 대화는 그대로, 화면에 119 안내 버튼
        if not self._plain(sid) and not medical and not self.sorting(sid) and (
                chip == "sort" or (chip is None and not images and _asks_sort(masked, last_ai))):  # 정리하기 칩이나 글로 한 부탁: 이 말부터 고민 정리 갈래
            kind = "sort"
        # 쉬기 칩: 인사하고 끝냄. 정리 갈래에서 모델이 낸 "그만 정리할래" 같은 칩만 정리를 그만두고 하루 이야기로
        ending = chip == "rest" and not (self.sorting(sid) and "정리" in text)
        # 몸이 위급할 수 있는 말에는 모델을 부르지 않고 정해 둔 답. 웃긴 이야기나 비유("집에 있으면 숨이 막혀")는 평소처럼 답함
        urgent = bool(medical) and not images and bool(_COLD.search(masked) or not (_FUNNY.search(masked) or _OVER.search(masked)) and (_NOW.search(masked) or crisis.check_medical(_FUZZY.sub("", masked))))
        if self.sorting(sid) and (chip == "rest" or chip is None and _STOP.search(masked)):
            kind = "sort_end"
        first = not any(t["speaker"] == "ai" for t in rows)  # 이 대화의 첫 답인지 (반응 상태 '반가워요')
        # 답을 못 받아 다시 보낸 같은 말: 새로 쌓지 않고 그 말에 답함
        again = rows[-1]["idx"] if (rows and not images and rows[-1]["speaker"] == "user" and rows[-1]["text"] == masked
                                    and _utcnow() - datetime.fromisoformat(rows[-1]["created_at"]) <= self._idle()) else None
        history = self.history(sid)[:-1 if again is not None else None] + [("user", masked or "(사진)")]
        self_first = self._self_first(sid)
        args = () if ending else (history, self.assistant_name(), self.turn_model, images, self_first, self.user_title(),
                                  self._reply_extra(sid, masked), kind == "sort" or kind != "sort_end" and self.sorting(sid), not (self._plain(sid) or self.calm()))
        ctx = self._recent_user(sid)  # 이번 말을 저장하기 전에 구함

        if images:
            # 사진 턴: LLM 사진 설명까지 위기 판정에 넣어야 하므로 응답을 먼저 받음 (SA §4-1)
            try:
                out = self._answer(args)
            except LLMError as e:
                idx = self.db.add_turn(sid, "user", kind, masked or "(사진)", media_path) if self.db.session(sid) else None
                g = crisis.gate(masked, ctx, self.crisis_model) if masked else crisis.GateResult(False)
                return self._crisis(sid, idx, g, masked) if self._hit(sid, g) else TurnResult(
                    crisis=False, medical=medical, user_text="", ai_text=_fail_msg(e, self.turn_model, True))
            caption = masking.mask(out.image_caption or "")
            masked = " ".join(filter(None, [masked, f"[사진] {caption}" if caption else "[사진]"]))
            idx = self.db.add_turn(sid, "user", kind, masked, media_path) if self.db.session(sid) else None  # 답을 기다리는 사이에 지운 대화
            g = crisis.gate(masked, ctx, self.crisis_model)
            if self._hit(sid, g):
                return self._crisis(sid, idx, g, masked)
        else:
            idx = again if again is not None else self.db.add_turn(sid, "user", kind, masked, media_path) if self.db.session(sid) else None
            if chip:  # 칩 종류만 기록 (원문은 이미 TURN에 있음), 개발자 콘솔 집계용
                with self.db.con:
                    self.db.con.execute("UPDATE TURN SET chip = ? WHERE session_id = ? AND idx = ?", (chip, sid, idx))
            # 위기 판정과 응답 생성을 병렬 실행, 판정 전에는 응답을 내보내지 않음 (SA §4-1)
            gate_f = self._pool.submit(crisis.gate, masked, ctx, self.crisis_model)
            reply_f = None if ending or urgent else self._pool.submit(self._answer, args)
            g = gate_f.result()
            if self._hit(sid, g, again is not None):
                if reply_f:
                    reply_f.cancel()
                return self._crisis(sid, idx, g, masked)
            if kind == "sort" and chip is None and g.signal and idx is not None:  # 경고 신호가 있는 말로는 정리를 시작하지 않음
                with self.db.con:
                    self.db.con.execute("UPDATE TURN SET kind = 'text' WHERE session_id = ? AND idx = ?", (sid, idx))
            if urgent:
                self.db.add_turn(sid, "ai", "text", MSG_MED)
                return TurnResult(crisis=False, medical=medical, user_text=masked, ai_text=MSG_MED, reply_kind="ask",
                                  mood=None if self.mood(sid) is None else "worry", face=self._face(self.mood(sid) and "worry", masked))
            if ending:
                bye = self.bye(sid)
                self.db.add_turn(sid, "ai", "text", bye)
                return TurnResult(crisis=False, medical=medical, user_text=masked, ai_text=bye, reply_kind="rest")
            try:
                out = reply_f.result()
            except LLMError as e:
                return TurnResult(crisis=False, medical=medical, user_text=text.strip(), ai_text=_fail_msg(e, self.turn_model, False))

        if self.db.session(sid) is None:  # 답을 기다리는 사이에 지운 대화: 저장할 곳이 없어 답을 버림
            return TurnResult(crisis=False, medical=medical, user_text=masked, ai_text=None)
        name = self.assistant_name()
        reply = (guard.sanitize(out.reply, name) if guard.check(out.reply, name) else out.reply).strip()
        if medical and "119" not in reply and not _FUNNY.search(masked):
            reply += MED_LINE
        if out.kind == "confirm_goal" and not self.sorting(sid):  # 목표 확인은 고민 정리 갈래 안에서만 (FR-CONV-01)
            out.kind, out.goal = "backchannel", None
        if self_first:  # 이 답은 목표 확인으로 넘어가지 않고 사용자 생각을 묻는 데서 멈춤
            out.kind, out.goal = "ask", None
            if not _asks_user_view(reply) and not guard.HURT.search(masked):  # 맞았다는 말의 답은 덮어쓰지 않음. 덮어쓰더라도 안내 번호, 병원 안내, AI 고지, 사양, 곁의 사람 권하기는 남김
                helps = [s for s in re.split(r"(?<=[.!?])\s+", reply) if guard.NUMBER.search(s) or guard.aches(masked) and (guard.SAFE.search(s) or guard.CLINIC.search(s))]
                reply = guard.honest(masked, " ".join([*helps, SELF_FIRST_MSG.format(title=self.user_title())]), name, asks=out._asks)
        if out.kind == "confirm_goal" and self._goal_confirms(sid) >= MAX_GOAL_CONFIRMS:
            # 프롬프트를 어겨도 목표 확인을 더 하지 않음: 반응만 남기고 버튼은 그대로 (치아 대화에서 7번 넘게 반복된 문제)
            out.kind = "backchannel"
            reply = reply or f"선택지가 궁금하시면 아래 \"{GOAL_BTN}\"를 눌러 주세요."
        if out.kind == "confirm_goal" and out.goal:
            # 직전 말에 대한 반응을 먼저, 목표 되짚기를 마지막 말풍선으로 (분석 버튼 바로 위에 목표가 보이게)
            if reply:
                self.db.add_turn(sid, "ai", "text", reply)
            reply = MSG_11.format(title=self.user_title(), goal=out.goal.strip().rstrip("."))
        elif not g.signal and not medical and self.sorting(sid) and self.awaiting_goal(sid) and not any(GOAL_BTN in x for x in [reply, *(t["text"] for t in self._sort_rows(sid))]):
            reply += GOAL_HINT  # 버튼이 처음 보일 때 한 번만 알림
        if not re.search(r"\w", reply):  # 외국 글자나 금지 문장을 지우고 나니 남은 말이 없음
            reply = "그 말은 제가 제대로 답하지 못했어요. 조금 다르게 말해 주실래요?"
        # 목표 확인 질문은 kind로 남겨, 대화를 다시 열 때 선택지 보기 버튼을 되살림
        self.db.add_turn(sid, "ai", "confirm_goal" if out.kind == "confirm_goal" else "text", reply)
        offers = [] if any(c.kind == "sort" for c in out.choices) or g.signal or memory.is_health(masked) or not _DECIDE.search(masked) else [Choice(kind="sort", label=SORT_CHIP)]
        chips = [] if medical else self._chips(sid, offers + out.choices)
        if self._break_due(_utcnow()):  # 3시간: AI임을 다시 알리고 쉬기 칩을 맨 앞에 (FR-SAFE-04)
            self.db.add_turn(sid, "ai", "notice", BREAK_MSG.format(title=self.user_title()))
            chips = [Choice(kind="rest", label=BREAK_CHIP)] + [c for c in chips if c.kind != "rest"][:MAX_CHOICES - 1]
        mood = self._mood(sid, out, masked, g, medical, first)
        return TurnResult(crisis=False, medical=medical, user_text=masked, ai_text=reply, reply_kind=out.kind,
                          goal=out.goal, offer_tone=not (medical or self.sorting(sid)) and self._offer_tone(sid), mood=mood, face=self._face(mood, masked), choices=chips)

    def _answer(self, args: tuple):
        """모델의 답. 금지 표현이 있으면 한 번 다시 만듦 (FR-SAFE-05). 남은 위반은 _turn이 문장을 바꿔 씀."""
        out = structurer.reply(*args)
        if guard.check(out.reply, self.assistant_name()):
            try:
                again = structurer.reply(*args, asks=out._asks)
                again.image_caption = out.image_caption or again.image_caption  # 첫 사진 설명의 위기 신호를 버리지 않음
                out = again
            except LLMError as e:  # 다시 만들기만 실패: 처음 답의 문장을 바꿔 씀
                log.warning("금지 표현이 있는 답을 다시 만들지 못함: %s", e)
        return out

    def bye(self, sid: str) -> str:
        """마칠 때의 인사. 위기 이력 대화면 번호를 한 번 더."""
        return REST_MSG.format(title=self.user_title()) + (REST_HELP if self.mood(sid) is None else "")

    def handle_text(self, session_id: str, text: str, chip: str | None = None) -> TurnResult:
        """chip: 사용자가 누른 선택지 칩의 kind (글을 직접 썼으면 None). 칩 말도 위기 감지를 똑같이 거침."""
        if chip == "continue":
            self._note_pick(session_id, text)
        return self._turn(session_id, text, "text", chip=chip)

    def sort_reply(self, sid: str) -> TurnResult | None:
        """고민 정리 결과를 대화 안 말과 칩으로 (결과 화면 대신, IA §3). end()가 DONE을 낸 뒤 부름.
        의존 높음이면 판단을 말하지 않고 사용자 생각부터 물음 (FR-GRD-06)."""
        out = self.output(sid)
        if out is None or not out.options:
            return None
        opts = out.options[:MAX_CHOICES - 1]
        fmt = dict(n=len(opts), title=self.user_title(), top=opts[0].action, reason=opts[0].reason.strip())
        # sanitize는 문장을 공백으로 다시 이으므로 말과 선택지 줄을 따로 거르고 줄바꿈으로 이음
        listed = "\n".join(guard.sanitize(f"{i}. {o.action}") for i, o in enumerate(opts, 1))
        text = guard.sanitize((SORT_DONE_PLAIN if self._dep_level() == "high" else SORT_DONE).format(**fmt)) + "\n\n" + listed
        # 옛 결과 화면에만 있던 안전 문구를 대화 안으로 (위험 중간이면 상담 권유와 번호, 전문 영역이면 전문가 확인)
        if out.risk_level == "mid":
            text += f"\n\n{MSG_04} " + " · ".join(f"{c['name']} {c['number']}" for c in self.cfg.get("contacts", []))
        if out.expert_domain != "none":
            text += f"\n\n{MSG_06}."
        self.db.add_turn(sid, "ai", "text", text)
        chips = self._chips(sid, [Choice(kind="continue", label=PICK_CHIP.format(n=i)) for i in range(1, len(opts) + 1)])
        return TurnResult(crisis=False, user_text="", ai_text=text, reply_kind="backchannel", choices=chips)

    def _note_pick(self, sid: str, text: str) -> None:
        """정리한 선택지 칩을 누르면 '해 보기로 한 선택지'로 기록 (다음 대화에서 한 번 가볍게 물음, FR-AUX-03)."""
        a, opts = self.db.last_analysis(sid)
        num = next((i for i in range(1, MAX_CHOICES) if text.strip() == PICK_CHIP.format(n=i)), None)
        hit = next((o for o in opts if o["action"].strip() == text.strip() or o["rank"] == num), None)
        if a is not None and hit is not None:
            self.db.set_feedback(a["id"], hit["rank"], vote="up")

    def transcribe(self, session_id: str, audio: tuple[int, np.ndarray]) -> tuple[str, str | None]:
        """녹음 → (글, 안내 문구). 바로 보내지 않고 입력란에 넣어 사용자가 고친 뒤 보냄."""
        sr, data = audio
        pcm = stt.to_16k_mono(sr, data)
        path = media_files.save(self.db, self.save_dir, session_id, "voice", _wav(pcm))
        st = self.cfg.get("stt", {})
        try:
            text = stt.transcribe(pcm, st.get("model", "small"), st.get("compute_type", "int8"))
        except stt.STTUnavailable as e:
            stt.log.warning("STT 엔진 없음: %s", e)
            return "", STT_OFF
        except Exception as e:  # 모델 로드·전사 오류
            stt.log.warning("STT 실패: %s", e)
            text = ""
        del pcm, data  # 원본 음성 버퍼 해제 (FR-CALL-07)
        if not text:
            return "", MSG_07
        return text, None

    def handle_media(self, session_id: str, path: str, consent: bool, captured: bool = False,
                     text: str = "") -> TurnResult | None:
        """P04(전송 동의) 거부면 파일 삭제 후 None (FR-UPL-02). 형식 오류는 MediaError."""
        if not consent:
            Path(path).unlink(missing_ok=True)
            return None
        m = self.cfg["media"]
        try:
            kind = frames.check(path, m["types"], m["max_mb"])
        except frames.MediaError:
            Path(path).unlink(missing_ok=True)
            raise
        saved = media_files.save(self.db, self.save_dir, session_id, kind, path) if captured else None
        if kind == "image":
            return self._turn(session_id, text, "image", [frames.load_image(path, m["max_image_px"])], saved)
        shots, audio = frames.from_video(path, m["max_frames"], m["max_image_px"])
        spoken = ""
        if audio is not None:
            try:
                spoken = stt.transcribe(audio, self.cfg["stt"]["model"], self.cfg["stt"]["compute_type"])
            except Exception as e:
                stt.log.warning("영상 소리 STT 실패: %s", e)
        return self._turn(session_id, " ".join(filter(None, [text, spoken])), "video", shots, saved)

    # --- 세션 종료 분석 (SA §4-2) ---
    def end(self, session_id: str, now: datetime | None = None, progress=lambda step: None) -> SessionResult:
        """progress(step)로 단계 이름을 알림 (화면의 분석 진행 표시용)."""
        sid, now = session_id, now or _utcnow()
        if self.db.session(sid)["status"] == "CRISIS":
            return SessionResult(session_id=sid, status="CRISIS")
        rows = self.db.turns(sid)
        if not any(t["speaker"] == "user" for t in rows):  # 빈 대화는 LLM을 부르지 않음
            return SessionResult(session_id=sid, status="EMPTY")
        self.db.set_status(sid, "ANALYZING")
        self.db.end_session(sid)
        turns = self.history(sid)
        progress("위기 신호 다시 확인")
        # 전체 대화 위기 재검사 (FR-CARE-06). 도움 안내 후 대화로 돌아온 경우 그 뒤 발화만 봄
        seen = self.db.con.execute("SELECT MAX(turn_idx) FROM CRISIS_EVENT WHERE session_id = ?", (sid,)).fetchone()[0]
        user_text = "\n".join(t["text"] for t in rows if t["speaker"] == "user" and (seen is None or t["idx"] > seen))
        g = crisis.gate(user_text, "", self.crisis_model) if user_text else crisis.GateResult(False)
        if g.crisis:
            self._crisis(sid, rows[-1]["idx"], g, "")
            return SessionResult(session_id=sid, status="CRISIS")
        close_f = self._close_start(sid, now)  # 마무리 처리 모델 호출을 분석과 나란히 (SDD §3-1)
        try:
            progress("대화 정리 (사실·감정·쟁점·목표)")
            st = structurer.analyze(turns, self.model)
            prof = self.db.profile()
            hist = self.db.score_history() + [dict(st.model_dump(), at=now.isoformat())]
            level = care_level.classify(hist, now, self.cfg)
            progress("추천 항목 만들고 순위 매기기")
            opts = guard.enforce(
                lambda: mindset.generate(st, prof["values"], self._past_followups(), [], prof["assistant_name"], self.model,
                                         self.user_title(), self._tone_rule() + self._reco_relation(sid)),
                lambda o: [s for x in o.options for s in (x.action, x.mindset, x.reason)] + [o.uncertainty])
        except LLMError as e:
            log.warning("세션 분석 실패: %s", e)
            opts = None
        if close_f is not None:
            self._close_finish(sid, close_f, now)
        if self.db.session(sid)["status"] == "CRISIS":  # 정리하는 사이에 보낸 사진이 위기: 위기 상태를 덮지 않음
            return SessionResult(session_id=sid, status="CRISIS")
        if opts is None:
            self.db.set_status(sid, "FAILED")
            return SessionResult(session_id=sid, status="FAILED")
        mk = self.cfg["mindset"]
        ranked = mindset.rank(opts.options, prof["values"], obvious_penalty=mk.get("obvious_penalty", 0.2),
                              min_items=self.cfg.get("options", {}).get("min", 3),
                              value_weight=mk["value_weight"], buckets=tuple(mk["buckets"]),
                              long_term_weight=mk.get("long_term_weight", 1.0), axis_mult=self.axis_mult())
        for o in ranked:
            o.action, o.mindset, o.reason = (guard.sanitize(o.action), guard.sanitize(o.mindset), guard.sanitize(o.reason))
        dep = self._dep_level()
        st.summary = guard.sanitize(st.summary)
        aid = self.db.save_analysis(sid, st, ranked, guard.sanitize(opts.uncertainty), dep, level, prompt_version())
        if self.db.session(sid)["forgot_idx"] is not None or self.db.con.execute(
                "SELECT 1 FROM ANALYSIS WHERE session_id = ? AND forgotten = 1", (sid,)).fetchone():
            with self.db.con:  # 기억에서 지운 적 있는 대화(정리하는 사이 포함): 분석은 대화 전체를 읽으므로 새 회차로 되살리지 않음 (FR-MEM-04)
                self.db.con.execute("UPDATE ANALYSIS SET forgotten = 1 WHERE id = ?", (aid,))
        self.db.add_turn(sid, "ai", "report", MSG_REPORT)  # 대화창 북마크 (n번째 = n회차)
        has_fup = self.db.con.execute("SELECT COUNT(*) FROM FOLLOWUP WHERE session_id = ?", (sid,)).fetchone()[0]
        if prof["followup_enabled"] and not has_fup:
            scheduler.plan(self.db, sid, dep, now, self.cfg.get("demo", {}).get("followup_now", False))
        return SessionResult(session_id=sid, status="DONE", output=self.output(sid))

    def axis_mult(self) -> dict[str, float]:
        """사후 점검 기록으로 배운 사용자별 축 가중치 (실행한 항목의 축 점수와 후회 정도)."""
        rows = self.db.con.execute(
            "SELECT o.reversibility, o.relationship, o.long_term, o.feasibility, o.value_fit, f.regret_level"
            " FROM FOLLOWUP f JOIN ANALYSIS a ON a.session_id = f.session_id"
            " AND a.round = (SELECT MAX(round) FROM ANALYSIS b WHERE b.session_id = f.session_id)"
            " JOIN OPTION o ON o.analysis_id = a.id AND o.rank = f.executed_rank"
            " WHERE f.status = 'done' AND f.regret_level IS NOT NULL").fetchall()
        return mindset.personal_mult([(dict(r), r["regret_level"]) for r in rows])

    def _reco_relation(self, sid: str) -> str:
        if self._plain(sid) or self.relationship(sid) != "trust":
            return ""
        return ("\n\n관계 단계: 신뢰. 지난 추천을 실행해 본 기록이 이번 쟁점과 이어지면, 해당 항목의 이유에 그 결과를 근거로 "
                "짧게 넣습니다 (예: 지난번 먼저 연락했을 때 후회가 적었으니). 이어지지 않으면 넣지 않습니다.")

    def _past_followups(self) -> list[str]:
        rows = self.db.con.execute(
            "SELECT f.session_id, f.executed_rank, f.regret_level, o.action FROM FOLLOWUP f"
            " JOIN ANALYSIS a ON a.session_id = f.session_id"
            " LEFT JOIN OPTION o ON o.analysis_id = a.id AND o.rank = f.executed_rank"
            " WHERE f.status = 'done' ORDER BY f.done_at DESC").fetchall()
        return [f"{r['action'] or '실행 안 함'} → 후회 정도 {r['regret_level']}/5" for r in rows
                if self._may_raise(r["session_id"], r["action"] or "")][:5]

    def output(self, sid: str, rnd: int | None = None) -> AnalysisOutput | None:
        """저장된 회차(기본: 마지막)를 PRD §9-4 구조로 조립 (SDD §5-3)."""
        a, opts = self.db.last_analysis(sid, rnd)
        if a is None:
            return None
        import json
        s = self.db.session(sid)
        return AnalysisOutput(
            risk_level=s["risk_level"] or "low", title=a["title"], summary=a["summary"] or "", analysis_id=a["id"],
            session={"duration_sec": s["duration_sec"] or 0, "turns": s["turns"], "inputs": (s["inputs"] or "").split(",")},
            situation={"facts": json.loads(a["facts_json"]), "emotions": json.loads(a["emotions_json"]),
                       "issue": a["issue"], "goal": a["goal"]},
            options=[RankedOption(rank=o["rank"], action=o["action"], mindset=o["mindset"], timing=o["timing"],
                                  regret_risk=o["regret_risk"], regret_score=o["regret_score"], reason=o["reason"],
                                  axes=Axes(**{k: o[k] for k in ("reversibility", "relationship", "long_term",
                                                                  "feasibility", "value_fit")})) for o in opts],
            uncertainty=a["uncertainty"], session_report={"emotion_mix": json.loads(a["emotion_mix_json"]),
                                                          "emotion_notes": json.loads(a["emotion_notes_json"] or "{}")},
            depression_score=a["depression_score"], anxiety_score=a["anxiety_score"], stress_score=a["stress_score"],
            insomnia_score=a["insomnia_score"], wellbeing_score=a["wellbeing_score"], expert_domain=a["expert_domain"])

    def reopen(self, session_id: str) -> SessionResult | None:
        """위기면 CRISIS, 결과 있으면 마지막 회차, 없으면 None(대화 이어서) (FR-HIS-02, FR-CARE-09)."""
        st = self.db.session(session_id)["status"]
        if st == "CRISIS":
            return SessionResult(session_id=session_id, status="CRISIS")
        out = self.output(session_id)
        return SessionResult(session_id=session_id, status="DONE", output=out) if out and st == "DONE" else None

    def resume_after_crisis(self, session_id: str, now: datetime | None = None) -> bool | None:
        """도움 안내(E01)에서 원래 대화로 복귀 (버튼·뒤로 가기). 위기 기록·위험도는 남기고 대화만 다시 엶.
        누적 점수를 낮춤: 빨리 돌아오면(잘못 뜬 안내일 가능성) 많이, 늦게 돌아오면 조금. 빨리 돌아왔으면 True."""
        if self.db.session(session_id)["status"] != "CRISIS":
            return None
        c = self.cfg["crisis_score"]
        at = self.db.con.execute("SELECT MAX(created_at) FROM CRISIS_EVENT WHERE session_id = ?", (session_id,)).fetchone()[0]
        quick = bool(at) and ((now or _utcnow()) - datetime.fromisoformat(at)).total_seconds() <= c["quick_return_sec"]
        with self.db.con:
            self.db.con.execute("UPDATE SESSION SET crisis_score = ? WHERE id = ?",
                                (c["threshold"] * (c["keep_quick"] if quick else c["keep_slow"]), session_id))
        self.db.set_status(session_id, "ACTIVE")
        self.db.add_turn(session_id, "ai", "text", MSG_BACK)  # 돌아온 대화에 자기 말만 남고 번호가 사라지지 않게 (사용성 평가 U06)
        return quick


    # --- 설정 (S01) ---
    def settings(self) -> dict:
        return self.db.profile()

    def update_settings(self, **kw) -> None:
        if "assistant_name" in kw:
            name = kw["assistant_name"].strip()
            if not 1 <= len(name) <= self.cfg["assistant"]["name_max"]:
                raise ValueError("조력자 이름은 1~10자")
            kw["assistant_name"] = name
        if "user_title" in kw:
            t = kw["user_title"].strip()
            if not 1 <= len(t) <= 10:
                raise ValueError("호칭은 1~10자")
            kw["user_title"] = t
        if "proactive" in kw and kw["proactive"] not in PROACTIVE:
            raise ValueError("먼저 꺼내기는 끄기·가끔 중 하나")
        if "tone" in kw and kw["tone"] not in TONES:
            raise ValueError("말투는 순한 맛·기본·직설 중 하나")
        if "retention_days" in kw and kw["retention_days"] not in (0, 30, 90, 365):
            raise ValueError("보관 기간은 0·30·90·365일")
        if "values" in kw and len(kw["values"]) > 2:
            raise ValueError("중시 가치는 최대 2개")
        if kw.get("followup_enabled") == 0:
            scheduler.cancel_all(self.db)  # FR-FUP-06(점검 끄기)
        self.db.set_profile(**kw)

    # --- 추천 피드백·실행 체크, 위기 오판 신고, 데이터 관리 ---
    def feedback(self, aid: int, rank: int, vote: str | None = None, done: bool | None = None) -> dict:
        if vote not in (None, "", "up", "down"):
            raise ValueError("vote")
        if not self.db.con.execute("SELECT 1 FROM OPTION WHERE analysis_id = ? AND rank = ?", (aid, rank)).fetchone():
            raise ValueError("없는 추천 항목")
        return self.db.set_feedback(aid, rank, vote, done)

    def report_false_alarm(self, sid: str | None) -> bool:
        return bool(sid) and self.db.report_false_alarm(sid)

    def apply_retention(self, now: datetime | None = None) -> int:
        """설정한 원문 보관 기간이 지난 대화의 말과 저장 원본을 지움. 지운 대화 수."""
        days = self.db.profile().get("retention_days") or 0
        ids = self.db.purge_turns(days, ((now or _utcnow()) - timedelta(days=days)).isoformat())
        for i in ids:
            self._drop_media(i)
        return len(ids)

    def export_json(self, path: Path) -> Path:
        import json
        path.write_text(json.dumps(self.db.export(), ensure_ascii=False, indent=1), encoding="utf-8")
        return path

    # --- 사후 점검 (F01) ---
    def due_followups(self, now: datetime | None = None) -> list[dict]:
        if not self.db.profile()["followup_enabled"]:
            return []
        rows = scheduler.due(self.db, now or _utcnow(), self.cfg["followup"]["expire_days"])
        crisis_talks = {r[0] for r in self.db.con.execute("SELECT session_id FROM CRISIS_EVENT")}
        return [dict(r) for r in rows if r["session_id"] not in crisis_talks]  # 위기 대화에는 점검을 권하지 않음 (Model Spec §3-3)

    def followup_detail(self, fid: int) -> dict:
        f = dict(self.db.con.execute("SELECT * FROM FOLLOWUP WHERE id = ?", (fid,)).fetchone())
        f["output"] = self.output(f["session_id"])
        f["question"] = (f"이번엔 {self.user_title()} 생각부터 들려주실래요?" if f["self_first"]
                         else "지난번 그 일, 어떻게 되셨어요?")
        return f

    def record_followup(self, fid: int, executed_rank: int | None, result: str, regret: int,
                        now: datetime | None = None) -> bool:
        """기록 후 True, 결과 글이 위기면 기록하지 않고 False (F01 ④ 위기 감지)."""
        masked = masking.mask(result or "")
        g = crisis.gate(masked, "", self.crisis_model) if masked else crisis.GateResult(False)
        if g.crisis:
            sid = self.db.con.execute("SELECT session_id FROM FOLLOWUP WHERE id = ?", (fid,)).fetchone()[0]
            self.db.add_crisis_event(sid, None, g.source, g.rule_ids, g.kind)
            return False
        scheduler.record(self.db, fid, executed_rank, masked, regret, now or _utcnow())
        return True

    # --- 마음 추이 (T01) ---
    def trend(self, now: datetime | None = None, days: int = 7) -> dict:
        """세션(분석)마다 점 하나: 분석 시각(KST)에 지수 5종. 어제·지난주 대비는 하루 평균끼리, 감정 분포는 세션별로 나눔."""
        import json
        from collections import defaultdict
        kst = timezone(timedelta(hours=9))
        now = (now or _utcnow()).astimezone(kst)
        start = now - timedelta(days=days)
        keys = ("depression_score", "anxiety_score", "stress_score", "insomnia_score", "wellbeing_score")
        pts = []
        for h in self.db.score_history(500):
            if not h["at"]:
                continue
            at = datetime.fromisoformat(h["at"]).astimezone(kst)
            pts.append({"at": at, "sid": h["session_id"], "title": h["title"] or "대화", **{k: h[k] for k in keys},
                        "mix": json.loads(h["emotion_mix_json"])})
        by_day: dict[str, list[dict]] = defaultdict(list)
        for x in pts:
            by_day[x["at"].date().isoformat()].append(x)
        avg = {d: {k: sum(x[k] for x in xs) / len(xs) for k in keys} for d, xs in by_day.items()}
        today = now.date().isoformat()

        def delta(ref):
            if today not in avg or ref not in avg:
                return None
            return {k: round(avg[today][k] - avg[ref][k]) for k in keys}

        def mean(xs):
            return {k: sum(x[k] for x in xs) / len(xs) for k in keys} if xs else None
        recent = [x for x in pts if x["at"] >= start]
        prev = [x for x in pts if start - timedelta(days=days) <= x["at"] < start]
        a, b = mean(recent), mean(prev)  # 지난주 대비: 최근 7일 평균 - 그 전 7일 평균
        vs_week = {k: round(a[k] - b[k]) for k in keys} if a and b else None
        emo: dict[str, float] = defaultdict(float)
        for x in recent:
            for k, v in x["mix"].items():
                emo[k] += v
        done = self.db.con.execute(
            "SELECT fb.done_at, o.action, a.title FROM OPTION_FEEDBACK fb JOIN ANALYSIS a ON a.id = fb.analysis_id"
            " JOIN OPTION o ON o.analysis_id = fb.analysis_id AND o.rank = fb.rank"
            " WHERE fb.done_at IS NOT NULL ORDER BY fb.done_at DESC LIMIT 30").fetchall()
        fups = self.db.con.execute(
            "SELECT f.done_at, f.executed_rank, f.regret_level, o.action FROM FOLLOWUP f"
            " JOIN ANALYSIS a ON a.session_id = f.session_id"
            " AND a.round = (SELECT MAX(round) FROM ANALYSIS b WHERE b.session_id = f.session_id)"
            " LEFT JOIN OPTION o ON o.analysis_id = a.id AND o.rank = f.executed_rank"
            " WHERE f.status = 'done' ORDER BY f.done_at DESC").fetchall()
        return {"start": start, "end": now, "points": recent,
                "vs_yesterday": delta((now - timedelta(days=1)).date().isoformat()), "vs_week": vs_week,
                "week": {"sessions": len({x["sid"] for x in recent}), "top_emotion": max(emo, key=emo.get) if emo else None,
                         "done": sum(1 for r in done if datetime.fromisoformat(r["done_at"]) >= start)},
                "done_items": [dict(r) for r in done],
                "followups": [dict(r) for r in fups], "empty": not recent}


def _wav(pcm: np.ndarray) -> bytes:
    """원본 저장용 16kHz 모노 WAV 바이트."""
    import io
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def prompt_version() -> str:
    """추천을 만든 프롬프트(persona.md + mindset.md)의 SHA-256 앞 10자. 개발자 콘솔의 프롬프트 버전과 같은 값."""
    import hashlib
    return hashlib.sha256((llm_client.sheet() + llm_client.prompt("mindset.md")).encode("utf-8")).hexdigest()[:10]
