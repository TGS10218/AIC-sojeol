"""SessionController (SDD §3-1). UI는 이 클래스만 호출."""
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from sojeol import config
from sojeol.analysis import memory, mindset, structurer
from sojeol.core.models import (Choice, MSG_07, MSG_09, MSG_09_AUTH, MSG_11, MSG_REPORT, STT_OFF, AnalysisOutput, Axes, RankedOption,
                                SessionResult, TurnResult)
from sojeol.llm import client as llm_client
from sojeol.followup import dependency, scheduler
from sojeol.llm.client import LLMAuthError, LLMError


def _fail_msg(e: LLMError) -> str:
    log.warning("응답 생성 실패: %s", e)
    return MSG_09_AUTH if isinstance(e, LLMAuthError) else MSG_09
from sojeol.media import frames
from sojeol.safety import care_level, crisis, guard, masking
from sojeol.store import media_files
from sojeol.store.db import DB
from sojeol.voice import stt

log = logging.getLogger(__name__)
TONES = {"soft": "순한 맛", "default": "기본", "direct": "직설"}
TONE_RULE = {"soft": "\n\n말투 설정: 순한 맛. 핵심과 순위는 그대로 분명히 하되, 표현을 한결 부드럽게 하고 단어를 덜 세게 고릅니다.",
             "direct": "\n\n말투 설정: 직설. 쿠션어·완곡 표현 없이 결론부터 짧게 말합니다. 존댓말과 비난 금지는 지킵니다."}
TONE_OFFER_TURNS = 4  # 사용자 말이 이만큼 쌓이면 말투 설정을 넌지시 제안 (처음부터 옵션을 늘어놓지 않음)
MAX_CHOICES = 6  # 칩은 맥락에 따라 늘 수 있지만 한 화면에 이 수까지 (IA §3-1)
REST_CHIP = "오늘은 여기까지"
MAX_GOAL_CONFIRMS = 2  # 목표 확인 질문은 대화마다 이 횟수까지만, 그 뒤엔 "이제 뭐할까요?" 버튼만 남겨 둠
# 관계 단계 (F11 M3, FR-CMP-04·05, Model Spec §9-1)
STAGES = ("first", "familiar", "trust")
STAGE_NAME = {"first": "처음 만남", "familiar": "익숙함", "trust": "신뢰"}
STAGE_RULE = {
    "first": ("\n\n관계 단계: 처음 만남. 아직 서로 잘 모르는 사이입니다. 정황을 넓게 묻고, 친한 척하지 않습니다."),
    "familiar": ("\n\n관계 단계: 익숙함. 몇 번 이야기를 나눈 사이입니다. 지난 대화와 분명히 이어지는 이야기일 때만 이미 아는 쟁점·지난 추천을 "
                 "다시 묻지 않고 거기서부터 이어 갑니다. 이어지지 않는 이야기에는 기억을 끌어오지 않습니다."),
    "trust": ("\n\n관계 단계: 신뢰. 추천을 실행해 보고 결과를 알려 준 사이입니다. 지난 대화와 분명히 이어지는 이야기일 때만 사후 점검 결과를 "
              "이미 아는 사실로 근거 삼아 첫 문장에서 당신의 판단을 먼저 말하고, 그 결과를 다시 묻지 않습니다. "
              "예: \"지난번엔 문자로 먼저 말했더니 약속까지 받았죠. 이번엔 날짜를 못 박는 게 맞아요.\""),
}
PLAIN_RULE = ("\n\n관계 표현 끔: 관계 단계와 무관하게 반가움, 오랜만 인사, 친한 사이라는 말 없이 담백하게 말합니다 "
              "(의존 수준이 높거나 위기 신호가 있었던 대화, Model Spec §9-2). 이 지시가 있다는 것은 말로 드러내지 않습니다.")
# 먼저 말 걸기 (FR-CMP-07, Model Spec §9-3): 사후 점검 시점에 홈에서 하루 1회. 비운 기간·기다림은 말하지 않음 (Model Spec §9-4)
GREETING = {"first": "{title}, 지난번 '{topic}' 이야기는 어떻게 됐는지 궁금해요. 편할 때 아래에서 알려 주세요.",
            "familiar": "{title}, '{topic}' 일은 어떻게 흘러갔어요? 해 보신 게 있으면 들려주세요.",
            "trust": "{title}, '{topic}' 결과가 궁금해요. 결과를 알려 주시면 다음 추천의 근거가 더 단단해져요."}
# 의존 높음 첫 답 (FR-GRD-06, CH-03): 프롬프트만으로는 6/8이라 코드로 한 번 더 확인 (M5 평가)
SELF_FIRST_MSG = "이번엔 {title} 생각부터 들려주실래요? 지금 어떻게 하고 싶은 마음이 드세요?"
_USER_VIEW = re.compile(r"생각|마음|기우|하고 싶|원하|끌리|당기|땡기")
_PICK = re.compile(r"무난|추천|1순위|좋겠어요|나아요|맞아요|정답")


def _asks_user_view(reply: str) -> bool:
    """사용자 생각을 묻는 질문으로 끝나고, 잠정 답을 먼저 주지 않았는지.
    shortcut: 낱말 규칙이라 돌려 말한 추천은 못 잡음, 놓치는 사례가 쌓이면 LLM 판정으로 바꿈."""
    asks = [x for x in re.split(r"(?<=[.!?])\s+", reply.strip()) if x.endswith("?")]
    return bool(asks) and bool(_USER_VIEW.search(asks[-1])) and not _PICK.search(reply)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SessionController:
    def __init__(self, db: DB, cfg: dict):
        self.db = db
        self.cfg = cfg
        self.model = cfg["llm"]["model"]
        self.turn_model = cfg["llm"]["turn_model"]
        self.crisis_model = cfg["llm"].get("crisis_model", self.turn_model)  # 위기 판정만 다른 모델로 둘 수 있음
        self.save_dir = config.ROOT / cfg.get("media", {}).get("save_dir", "data/media")
        self._pool = ThreadPoolExecutor(max_workers=4)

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
        """마지막 분석 뒤로 목표 확인 질문이 한 번이라도 있었으면 True (분석 버튼 표시).
        목표를 확인한 뒤 말을 더 이어 가도 버튼이 사라지지 않게 함 (MVP v0.7.0, 목표 확인 반복 방지)."""
        return self._goal_confirms(session_id) > 0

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

    def report_titles(self, session_id: str) -> dict[int, str]:
        """분석 회차 → 그 회차 제목 (대화창 북마크 표시용)."""
        return {r[0]: r[1] or "" for r in self.db.con.execute(
            "SELECT round, title FROM ANALYSIS WHERE session_id = ?", (session_id,))}

    def sorting(self, sid: str) -> bool:
        """고민 정리 갈래 안인지 (FR-AUX-01): 마지막 분석 뒤로 "선택지로 정리하기" 칩을 눌렀고 아직 그만두지 않음."""
        rows = self.db.turns(sid)
        last = max((i for i, t in enumerate(rows) if t["kind"] == "report"), default=-1)
        marks = [t["kind"] for t in rows[last + 1:] if t["speaker"] == "user" and t["kind"] in ("sort", "sort_end")]
        return bool(marks) and marks[-1] == "sort"

    def _chips(self, sid: str, choices: list[Choice]) -> list[Choice]:
        """모델이 낸 칩을 안전 규칙으로 거름 (FR-SAFE-11, Model Spec §3-5). 쉬기 칩은 늘 하나."""
        drop = {"together", "sort"} if self._plain(sid) else {"sort"} if self.sorting(sid) else set()
        out, seen = [], set()
        for c in choices:
            label = c.label.strip()
            if c.kind in drop or not label or label in seen or guard.check(label):
                continue
            seen.add(label)
            out.append(Choice(kind=c.kind, label=label))
        rest = [c for c in out if c.kind == "rest"][:1] or [Choice(kind="rest", label=REST_CHIP)]
        return [c for c in out if c.kind != "rest"][:MAX_CHOICES - 1] + rest

    def _self_first(self, sid: str) -> bool:
        """의존 수준 높음 사용자의 새 세션 첫 응답 (FR-GRD-06)."""
        if any(r["speaker"] == "ai" for r in self.db.turns(sid)):
            return False
        r = self.db.con.execute(
            "SELECT dependency_level FROM ANALYSIS WHERE session_id != ? ORDER BY id DESC LIMIT 1", (sid,)).fetchone()
        return bool(r) and r[0] == "high"

    # --- 턴 처리 ---
    def _reply_extra(self, sid: str, now_text: str = "") -> str:
        """턴 응답 프롬프트에 붙일 지시: 위기 이력, 목표 확인 횟수, 말투 설정, 지난 대화 기억."""
        out = ""
        if self.db.con.execute("SELECT 1 FROM CRISIS_EVENT WHERE session_id = ? LIMIT 1", (sid,)).fetchone():
            out += ("\n\n이 대화에는 위기 신호가 있었습니다. 재미·농담·비유·반가움을 빼고, 차분하게 사용자님에게 지금 도움이 되는 말을 "
                    "가장 먼저 합니다. 힘들면 109(자살예방 상담전화)에 바로 이야기할 수 있다고 필요할 때 짧게 알립니다.")
        if self._goal_confirms(sid) >= MAX_GOAL_CONFIRMS:
            out += ("\n\n목표 확인은 이미 충분히 했습니다. 이번에는 kind를 confirm_goal로 하지 말고 ask나 backchannel로 답합니다. "
                    "사용자님이 결과를 원하면 화면의 \"이제 뭐할까요?\" 버튼을 누르면 된다고 짧게 알려도 됩니다.")
        return out + self._tone_rule() + self._relation_rule(sid) + self._memory(sid, now_text)

    def _tone_rule(self) -> str:
        p = self.db.profile()
        return TONE_RULE.get(p.get("tone") or "default", "") if p.get("tone_enabled") else ""

    # --- 관계 단계 (F11 M3, FR-CMP-04·05·08, Model Spec §9-1·9-2) ---
    def _rcfg(self) -> dict:
        return {"familiar_topics": 3, "familiar_days": 3, "trust_followups": 2, "idle_days": 30,
                **self.cfg.get("relationship", {})}

    def _rel_counts(self, since: str | None) -> tuple[int, int, int]:
        """since 이후 끝낸 대화 주제 수, 그 주제를 시작한 날짜 수(KST), 완료한 사후 점검 수."""
        s = since or ""
        topics, days = self.db.con.execute(
            "SELECT COUNT(*), COUNT(DISTINCT date(started_at, '+9 hours')) FROM SESSION s"
            " WHERE started_at >= ? AND EXISTS (SELECT 1 FROM ANALYSIS a WHERE a.session_id = s.id)", (s,)).fetchone()
        fups = self.db.con.execute("SELECT COUNT(*) FROM FOLLOWUP WHERE status = 'done' AND done_at >= ?", (s,)).fetchone()[0]
        return topics, days, fups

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
            topics, days, fups = self._rel_counts(since)
            met = topics >= c["familiar_topics"] and days >= c["familiar_days"]
            cand = "trust" if met and fups >= c["trust_followups"] else "familiar" if met else "first"
            new = max(stage, cand, key=STAGES.index)
        if (new, since) != (stage, p.get("stage_at")):
            self.db.set_profile(relationship_stage=new, stage_at=since)
        return new

    def relationship_text(self) -> str:
        """설정 화면 표시용: 지금 단계와 다음 단계까지 남은 것."""
        c, stage = self._rcfg(), self.relationship()
        topics, days, fups = self._rel_counts(self.db.profile().get("stage_at"))
        nxt = {"first": f"'익숙함'까지 대화 주제 {max(c['familiar_topics'] - topics, 0)}개, "
                        f"사용한 날 {max(c['familiar_days'] - days, 0)}일 더",
               "familiar": f"'신뢰'까지 사후 점검 {max(c['trust_followups'] - fups, 0)}건 더",
               "trust": "가장 깊은 단계예요"}[stage]
        return (f"지금 관계: **{STAGE_NAME[stage]}** · {nxt}. 단계가 오를수록 소절이가 이미 아는 것은 다시 묻지 않고 지난 결과를 근거로 말해요. "
                f"{c['idle_days']}일 동안 대화가 없으면 한 단계 내려가요.")

    def _plain(self, sid: str) -> bool:
        """관계 표현을 끄는 조건: 의존 수준 높음 또는 이 대화의 위기 이력 (Model Spec §9-2)."""
        dep = self.db.con.execute("SELECT dependency_level FROM ANALYSIS ORDER BY id DESC LIMIT 1").fetchone()
        return bool(dep and dep[0] == "high") or bool(self.db.con.execute(
            "SELECT 1 FROM CRISIS_EVENT WHERE session_id = ? LIMIT 1", (sid,)).fetchone())

    def mood(self, sid: str | None) -> str | None:
        """대화를 열 때의 반응 상태. 위기 이력이 있는 대화는 표정을 끔 (Model Spec §9-2)."""
        if not sid or self.db.con.execute("SELECT 1 FROM CRISIS_EVENT WHERE session_id = ? LIMIT 1", (sid,)).fetchone():
            return None
        return "listen"

    def _mood(self, sid: str, kind: str | None, g: crisis.GateResult, medical: str | None, first: bool) -> str | None:
        """이번 답의 반응 상태 (FR-CMP-06). 걱정 > 반가움(첫 답, 익숙함 이상, 관계 표현 켜짐) > 정리 > 궁금 > 듣는 중."""
        if self.mood(sid) is None:
            return None
        if g.signal or medical:
            return "worry"
        if first and not self._plain(sid) and self.relationship(sid) != "first":
            return "glad"
        return {"confirm_goal": "think", "ask": "curious"}.get(kind or "", "listen")

    def greeting(self, now: datetime | None = None) -> dict | None:
        """홈에서 먼저 말 걸기 (FR-CMP-07): 점검할 대화가 있을 때만, 하루 1회. 사후 점검이 꺼져 있거나
        의존 높음이면 끔, 위기 이력이 있는 대화는 계기로 쓰지 않음 (Model Spec §9-2·9-3). 보여 준 날을 기록."""
        now = now or _utcnow()
        today = now.astimezone(timezone(timedelta(hours=9))).date().isoformat()
        if self.db.profile().get("greeted_on") == today:
            return None
        dep = self.db.con.execute("SELECT dependency_level FROM ANALYSIS ORDER BY id DESC LIMIT 1").fetchone()
        if dep and dep[0] == "high":
            return None
        due = [f for f in self.due_followups(now) if self.mood(f["session_id"])]
        if not due:
            return None
        stage = self.relationship(now=now)
        topic = self.db.session(due[0]["session_id"])["title"] or "지난 고민"
        self.db.set_profile(greeted_on=today)
        return {"text": GREETING[stage].format(title=self.user_title(), topic=topic),
                "mood": "curious" if stage == "first" else "glad"}

    def _relation_rule(self, sid: str) -> str:
        return PLAIN_RULE if self._plain(sid) else STAGE_RULE[self.relationship(sid)]

    # --- 컴패니언 기억 (F11 M2, FR-CMP-02·03, Model Spec §9-5) ---
    def _mcfg(self) -> dict:
        return {"max_facts": 30, "facts_in_prompt": 8, "topics_in_prompt": 3, "topic_min": 0.15, "sensitive_min": 0.15,
                **self.cfg.get("memory", {})}

    def _start_memory(self, sid: str, rows):
        """사용자 사실 뽑기를 추천 생성과 나란히 시작. 기억이 꺼져 있거나 위기 이력이 있는 대화는 뽑지 않음."""
        said = [t["text"] for t in rows if t["speaker"] == "user" and t["text"] != "(사진)"]
        if not said or not self.db.profile().get("memory_enabled", 1) or self.db.con.execute(
                "SELECT 1 FROM CRISIS_EVENT WHERE session_id = ? LIMIT 1", (sid,)).fetchone():
            return None
        known = [r[0] for r in self.db.con.execute("SELECT text FROM MEMORY_FACT ORDER BY id")]
        return self._pool.submit(memory.extract, said, known, self.turn_model)

    def _save_memory(self, sid: str, fut) -> None:
        """뽑은 사실 저장 (DB 쓰기는 이 스레드에서). 실패해도 결과 화면은 그대로 보여 줌."""
        if fut is None:
            return
        try:
            facts = fut.result().facts
        except Exception as e:  # 기억은 부가 기능이라 LLM·검증 오류 모두 기록만 하고 넘어감
            log.warning("사용자 사실 뽑기 실패: %s", e)
            return
        known = [r[0] for r in self.db.con.execute("SELECT text FROM MEMORY_FACT")]
        new = []
        for f in facts:
            t = guard.sanitize(masking.mask(f.text.strip()))
            if t and all(memory.relevance(t, k) < 0.8 for k in known + [n[0] for n in new]):  # 같은 뜻 반복 방지
                new.append((t, int(f.sensitive)))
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
        rows = self.db.con.execute(
            "SELECT a.title, a.goal, a.issue, a.summary, o.action, f.regret_level, f.executed_rank, f.result FROM ANALYSIS a"
            " LEFT JOIN OPTION o ON o.analysis_id = a.id AND o.rank = 1"
            " LEFT JOIN FOLLOWUP f ON f.session_id = a.session_id AND f.status = 'done'"
            " WHERE a.session_id != ? AND a.forgotten = 0"
            " AND a.round = (SELECT MAX(round) FROM ANALYSIS b WHERE b.session_id = a.session_id)"
            " ORDER BY a.id DESC LIMIT 30", (sid,)).fetchall()
        scored = sorted(((memory.relevance(query, f"{r['title']} {r['goal']} {r['issue']} {r['summary']}"), i, r)
                         for i, r in enumerate(rows)), key=lambda x: (-x[0], x[1]))
        topics = [r for sc, _, r in scored if sc >= c["topic_min"]][:c["topics_in_prompt"]]
        if topics:
            out.append("지난 대화 (지금 이야기와 이어지는 것만 골랐습니다):\n" + "\n".join(
                f"- {r['title']}: 쟁점 '{r['issue']}', 목표 '{r['goal']}', 1순위 추천 '{r['action'] or '-'}'"
                + (f", 사후 점검: {'1순위를 실행함' if r['executed_rank'] == 1 else '다른 방법을 씀' if r['executed_rank'] else '실행 안 함'}"
                   f", 후회 정도 {r['regret_level']}/5(낮을수록 후회가 적음)" + (f", 결과 '{r['result']}'" if r["result"] else "")
                   if r["regret_level"] else ", 실행했는지는 모름") for r in topics))
        facts = self.db.con.execute("SELECT text, sensitive FROM MEMORY_FACT ORDER BY id DESC").fetchall()
        plain = [r["text"] for r in facts if not r["sensitive"]][:c["facts_in_prompt"]]
        # Model Spec §9-5: 건강·위기 사실은 사용자가 지금 그 얘기를 꺼냈을 때만 넘김
        raised = [r["text"] for r in facts if r["sensitive"] and memory.relevance(query, r["text"]) >= c["sensitive_min"]]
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
        dep = self.db.con.execute("SELECT dependency_level FROM ANALYSIS ORDER BY id DESC LIMIT 1").fetchone()
        if dep and dep[0] == "high":
            return None
        r = self.db.con.execute(
            "SELECT f.analysis_id, f.rank, a.title, o.action FROM OPTION_FEEDBACK f"
            " JOIN ANALYSIS a ON a.id = f.analysis_id JOIN OPTION o ON o.analysis_id = f.analysis_id AND o.rank = f.rank"
            " WHERE f.vote = 'up' AND f.done_at IS NULL AND f.asked_at IS NULL AND a.forgotten = 0 AND a.session_id != ?"
            " ORDER BY f.updated_at DESC LIMIT 1", (sid,)).fetchone()
        if r is None:
            return None
        with self.db.con:
            self.db.con.execute("UPDATE OPTION_FEEDBACK SET asked_at = ? WHERE analysis_id = ? AND rank = ?",
                                (_utcnow().isoformat(), r["analysis_id"], r["rank"]))
        return dict(r)

    def memories(self) -> list[tuple[str, str]]:
        """기억 화면 (FR-CMP-03): (표시 문구, 키) 목록. 키 f:사실 id, a:분석 id, p:분석 id:순위."""
        out = [(f"[사실] {r['text']}", f"f:{r['id']}")
               for r in self.db.con.execute("SELECT id, text FROM MEMORY_FACT ORDER BY id DESC")]
        out += [(f"[지난 대화] {r['title']} · 목표 {r['goal']}", f"a:{r['id']}") for r in self.db.con.execute(
            "SELECT a.id, a.title, a.goal FROM ANALYSIS a WHERE a.forgotten = 0"
            " AND a.round = (SELECT MAX(round) FROM ANALYSIS b WHERE b.session_id = a.session_id) ORDER BY a.id DESC")]
        out += [(f"[해 보기로 한 추천] {r['action']}", f"p:{r['analysis_id']}:{r['rank']}") for r in self.db.con.execute(
            "SELECT f.analysis_id, f.rank, o.action FROM OPTION_FEEDBACK f"
            " JOIN ANALYSIS a ON a.id = f.analysis_id JOIN OPTION o ON o.analysis_id = f.analysis_id AND o.rank = f.rank"
            " WHERE f.vote = 'up' AND f.done_at IS NULL AND f.asked_at IS NULL AND a.forgotten = 0 ORDER BY f.updated_at DESC")]
        return out

    def forget(self, keys: list[str]) -> int:
        """기억 지우기. 대화 주제와 분석 결과는 남기고, 응답에 쓰는 기억에서만 뺌. 지운 개수."""
        t = _utcnow().isoformat()
        with self.db.con:
            for k in keys:
                kind, *ids = k.split(":")
                if kind == "f":
                    self.db.con.execute("DELETE FROM MEMORY_FACT WHERE id = ?", (int(ids[0]),))
                elif kind == "a":
                    self.db.con.execute("UPDATE ANALYSIS SET forgotten = 1 WHERE id = ?", (int(ids[0]),))
                elif kind == "p":
                    self.db.con.execute("UPDATE OPTION_FEEDBACK SET asked_at = ? WHERE analysis_id = ? AND rank = ?",
                                        (t, int(ids[0]), int(ids[1])))
                else:
                    raise ValueError(f"기억 키 {k}")
        return len(keys)

    def forget_all(self) -> int:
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

    def _hit(self, sid: str, g: crisis.GateResult) -> bool:
        """위기 누적 점수 (config crisis_score). 이번 말의 신호를 더해 기준을 넘으면 True.
        명확한 위기는 한 번에 기준만큼, 경고 신호·말버릇은 조금씩. 신호 없는 말은 점수를 줄임."""
        c = self.cfg["crisis_score"]
        pts = c["threshold"] if g.crisis else c.get(g.signal, 0) if g.signal else 0
        prev = self.db.con.execute("SELECT crisis_score FROM SESSION WHERE id = ?", (sid,)).fetchone()[0] or 0
        score = prev + pts if pts else prev * c["decay"]
        with self.db.con:
            self.db.con.execute("UPDATE SESSION SET crisis_score = ? WHERE id = ?", (score, sid))
        if pts and not g.crisis:
            log.info("위기 누적 점수 %s +%s → %.0f", g.signal, pts, score)
        return bool(pts) and score >= c["threshold"]

    def _crisis(self, sid: str, idx: int | None, g: crisis.GateResult, masked: str) -> TurnResult:
        self.db.add_crisis_event(sid, idx, g.source or "score", g.rule_ids, g.kind)  # score: 경고 신호가 쌓여 넘음
        self.db.set_status(sid, "CRISIS", "high")
        return TurnResult(crisis=True, user_text=masked, ai_text=None)

    def _turn(self, sid: str, text: str, kind: str, images: list[bytes] | None = None,
              media_path: str | None = None, chip: str | None = None) -> TurnResult:
        masked = masking.mask(text.strip())
        if self.db.session(sid)["status"] == "CRISIS":
            return TurnResult(crisis=True, user_text=masked, ai_text=None)
        if self.db.session(sid)["status"] == "DONE":  # 결과 화면을 거치지 않고 돌아온 경우
            self.db.set_status(sid, "ACTIVE")
        if chip == "sort" and not self._plain(sid):  # 정리하기 칩: 이 말부터 고민 정리 갈래
            kind = "sort"
        elif chip == "rest" and self.sorting(sid):  # 갈래 안의 쉬기 칩: 정리를 그만두고 하루 이야기로
            kind = "sort_end"
        first = not any(t["speaker"] == "ai" for t in self.db.turns(sid))  # 이 대화의 첫 답인지 (반응 상태 '반가워요')
        history = self.history(sid) + [("user", masked or "(사진)")]
        self_first = self._self_first(sid)
        args = (history, self.assistant_name(), self.turn_model, images, self_first, self.user_title(),
                self._reply_extra(sid, masked), self.sorting(sid) or kind == "sort")
        medical = crisis.check_medical(masked)  # 몸 응급 증상: 대화는 그대로, 화면에 119 안내 버튼
        ctx = self._recent_user(sid)  # 이번 말을 저장하기 전에 구함

        if images:
            # 사진 턴: LLM 사진 설명까지 위기 판정에 넣어야 하므로 응답을 먼저 받음 (SA §4-1)
            try:
                out = structurer.reply(*args)
            except LLMError as e:
                idx = self.db.add_turn(sid, "user", kind, masked or "(사진)", media_path)
                g = crisis.gate(masked, ctx, self.crisis_model) if masked else crisis.GateResult(False)
                return self._crisis(sid, idx, g, masked) if self._hit(sid, g) else TurnResult(crisis=False, user_text=masked, ai_text=_fail_msg(e))
            caption = masking.mask(out.image_caption or "")
            masked = " ".join(filter(None, [masked, f"[사진] {caption}" if caption else "[사진]"]))
            idx = self.db.add_turn(sid, "user", kind, masked, media_path)
            g = crisis.gate(masked, ctx, self.crisis_model)
            if self._hit(sid, g):
                return self._crisis(sid, idx, g, masked)
        else:
            idx = self.db.add_turn(sid, "user", kind, masked, media_path)
            # 위기 판정과 응답 생성을 병렬 실행, 판정 전에는 응답을 내보내지 않음 (SA §4-1)
            gate_f = self._pool.submit(crisis.gate, masked, ctx, self.crisis_model)
            reply_f = self._pool.submit(structurer.reply, *args)
            g = gate_f.result()
            if self._hit(sid, g):
                reply_f.cancel()
                return self._crisis(sid, idx, g, masked)
            try:
                out = reply_f.result()
            except LLMError as e:
                return TurnResult(crisis=False, user_text=masked, ai_text=_fail_msg(e))

        reply = (guard.sanitize(out.reply) if guard.check(out.reply) else out.reply).strip()
        if out.kind == "confirm_goal" and not self.sorting(sid):  # 목표 확인은 고민 정리 갈래 안에서만 (FR-CONV-01)
            out.kind, out.goal = "backchannel", None
        if self_first:  # 이 답은 목표 확인으로 넘어가지 않고 사용자 생각을 묻는 데서 멈춤
            out.kind, out.goal = "ask", None
            if not _asks_user_view(reply):
                reply = SELF_FIRST_MSG.format(title=self.user_title())
        if out.kind == "confirm_goal" and self._goal_confirms(sid) >= MAX_GOAL_CONFIRMS:
            # 프롬프트를 어겨도 목표 확인을 더 하지 않음: 반응만 남기고 버튼은 그대로 (치아 대화에서 7번 넘게 반복된 문제)
            out.kind = "backchannel"
            reply = reply or "결과가 궁금하시면 아래 \"이제 뭐할까요?\"를 눌러 주세요."
        if out.kind == "confirm_goal" and out.goal:
            # 직전 말에 대한 반응을 먼저, 목표 되짚기를 마지막 말풍선으로 (분석 버튼 바로 위에 목표가 보이게)
            if reply:
                self.db.add_turn(sid, "ai", "text", reply)
            reply = MSG_11.format(title=self.user_title(), goal=out.goal.strip().rstrip("."))
        # 목표 확인 질문은 kind로 남겨, 대화를 다시 열 때 "이제 뭐할까요?" 버튼을 되살림
        self.db.add_turn(sid, "ai", "confirm_goal" if out.kind == "confirm_goal" else "text", reply)
        return TurnResult(crisis=False, medical=medical, user_text=masked, ai_text=reply, reply_kind=out.kind,
                          goal=out.goal, offer_tone=self._offer_tone(sid), mood=self._mood(sid, out.kind, g, medical, first),
                          choices=self._chips(sid, out.choices))

    def handle_text(self, session_id: str, text: str, chip: str | None = None) -> TurnResult:
        """chip: 사용자가 누른 선택지 칩의 kind (글을 직접 썼으면 None). 칩 말도 위기 감지를 똑같이 거침."""
        return self._turn(session_id, text, "text", chip=chip)

    def transcribe(self, session_id: str, audio: tuple[int, np.ndarray]) -> tuple[str, str | None]:
        """녹음 → (글, 안내 문구). 바로 보내지 않고 입력란에 넣어 사용자가 고친 뒤 보냄 (MVP v0.4.0)."""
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
            self.db.add_crisis_event(sid, rows[-1]["idx"], g.source, g.rule_ids, g.kind)
            self.db.set_status(sid, "CRISIS", "high")
            return SessionResult(session_id=sid, status="CRISIS")
        mem_f = self._start_memory(sid, rows)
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
            self.db.set_status(sid, "FAILED")
            return SessionResult(session_id=sid, status="FAILED")
        mk = self.cfg["mindset"]
        ranked = mindset.rank(opts.options, prof["values"], obvious_penalty=mk.get("obvious_penalty", 0.2),
                              min_items=self.cfg.get("options", {}).get("min", 3),
                              value_weight=mk["value_weight"], buckets=tuple(mk["buckets"]),
                              long_term_weight=mk.get("long_term_weight", 1.0), axis_mult=self.axis_mult())
        for o in ranked:
            o.action, o.mindset, o.reason = (guard.sanitize(o.action), guard.sanitize(o.mindset), guard.sanitize(o.reason))
        dep = self._dependency(st.issue_key, now)
        st.summary = guard.sanitize(st.summary)
        self.db.save_analysis(sid, st, ranked, guard.sanitize(opts.uncertainty), dep, level, prompt_version())
        self._save_memory(sid, mem_f)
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
            "SELECT f.executed_rank, f.regret_level, o.action FROM FOLLOWUP f"
            " JOIN ANALYSIS a ON a.session_id = f.session_id"
            " LEFT JOIN OPTION o ON o.analysis_id = a.id AND o.rank = f.executed_rank"
            " WHERE f.status = 'done' ORDER BY f.done_at DESC LIMIT 5").fetchall()
        return [f"{r['action'] or '실행 안 함'} → 후회 정도 {r['regret_level']}/5" for r in rows]

    def _dependency(self, issue_key: str, now: datetime) -> str:
        since = (now - timedelta(days=7)).isoformat()
        s7 = self.db.con.execute("SELECT COUNT(*) FROM SESSION WHERE started_at >= ?", (since,)).fetchone()[0]
        same = self.db.con.execute(
            "SELECT COUNT(DISTINCT a.session_id) FROM ANALYSIS a JOIN SESSION s ON s.id = a.session_id"
            " WHERE a.issue_key = ? AND s.started_at >= ?", (issue_key, since)).fetchone()[0] + 1
        done, executed = self.db.con.execute(
            "SELECT COUNT(*), COUNT(executed_rank) FROM FOLLOWUP WHERE status = 'done'").fetchone()
        return dependency.level(s7, same, executed, done, self.cfg)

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
        return quick

    def keep(self, session_id: str, next: str) -> str:
        """결과 확정 후 이동 (FR-RES-03~04). resume이면 같은 세션을 ACTIVE로."""
        self.db.keep(session_id)
        if next == "resume":
            self.db.set_status(session_id, "ACTIVE")
        return next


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
        if "tone" in kw and kw["tone"] not in TONES:
            raise ValueError("말투는 순한 맛·기본·직설 중 하나")
        if "retention_days" in kw and kw["retention_days"] not in (0, 30, 90, 365):
            raise ValueError("보관 기간은 0·30·90·365일")
        if "values" in kw and len(kw["values"]) > 2:
            raise ValueError("중시 가치는 최대 2개")
        if kw.get("followup_enabled") == 0:
            scheduler.cancel_all(self.db)  # FR-FUP-06(점검 끄기)
        self.db.set_profile(**kw)

    # --- 추천 피드백·실행 체크, 위기 오판 신고, 데이터 관리 (MVP v0.7.0) ---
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
        return [dict(r) for r in rows]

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
        a, b = mean(recent), mean(prev)  # 지난주 대비: 최근 7일 평균 - 그 전 7일 평균 (MVP v0.7.0)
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
    return hashlib.sha256(llm_client.persona_prompt("mindset.md").encode("utf-8")).hexdigest()[:10]
