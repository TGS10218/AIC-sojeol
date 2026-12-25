"""Pydantic 데이터 모델 (SDD §3-1, §5-2)."""
from typing import Literal

from pydantic import BaseModel, Field, PrivateAttr, field_validator, model_validator


class TurnResult(BaseModel):
    crisis: bool
    medical: str | None = None  # 몸 응급 증상 키워드가 잡히면 그 분류 (도움 안내 버튼 표시)
    user_text: str  # 마스킹 후
    ai_text: str | None  # 위기 시 None
    reply_kind: Literal["ask", "backchannel", "confirm_goal", "rest"] | None = None  # rest: 쉬기 칩에 인사하고 끝냄
    goal: str | None = None
    ai_audio: str | None = None
    offer_tone: bool = False  # 이번에 말투 설정을 제안할지 (사용자 말 4개째, 한 번만)
    mood: str | None = None  # 소절이 반응 상태 (FR-CMP-06), 위기 이력 대화는 None
    face: str | None = None  # 그 상태의 표정 그림 8가지 가운데 하나 ("smile_3")
    choices: list["Choice"] = []  # 코드가 거른 선택지 칩 (FR-CONV-05, FR-SAFE-11), 위기 턴은 빈 목록


class CrisisOut(BaseModel):
    # kind·evidence로 근거를 먼저 적게 해 오판을 줄임. evidence가 글에 실제로 없으면 코드가 위기로 보지 않음
    kind: Literal["suicide", "self_harm", "none"]
    evidence: str  # 위기·경고 근거가 된 글 속 구절 그대로, 없으면 ""
    # v0.9.0: 위기는 아니지만 누적 점수에 더할 경고 신호 (삶 전체에 대한 절망, "다 멈추고 싶어요")
    warning: bool = False
    crisis: bool


class MemoryFact(BaseModel):
    text: str = Field(max_length=60)  # 사용자가 자기에 대해 직접 말한 사실 한 줄 ("고양이 두 마리를 키움")
    sensitive: bool  # 건강·정신건강·약·위기 관련이면 true (Model Spec §9-5: 사용자가 먼저 꺼낼 때만 언급)


class MemoryOut(BaseModel):
    # 대화 마무리 처리 (FR-CONV-02, SDD §3-1)의 모델 출력. 사실 뽑기와 요약·의존 신호를 한 번에
    facts: list[MemoryFact] = Field(max_length=5)  # 이미 아는 사실과 겹치지 않는 새 사실만
    summary: str = Field("", max_length=80)  # 이 대화를 한 줄로 (다음 대화의 "지난 대화" 기억, 관계 집계)
    worry_topic: str | None = Field(None, max_length=20)  # 결정해야 하는 고민이 있었으면 그 주제 낱말 (같은 고민 반복 신호)
    reliance: bool = False  # 사람 대신 소절이에게만 기대려는 말이 있었으면 true (Model Spec §3-2 사람 관계 대체 신호)
    health: bool = False  # 건강·위기 이야기가 있었으면 true (Model Spec §3-3: 소절이가 먼저 꺼내지 않음)


class PlanOut(BaseModel):
    who: Literal["사용자", "다른 사람", "모름"]  # 그 일을 직접 하는 사람. 이름보다 먼저 고르게 해야 남의 일을 거름
    what: str | None = Field(max_length=20)  # 사용자가 앞으로 겪을 일의 이름 ("면접"). 물을 일이 아니면 null


class WorkNoteOut(BaseModel):
    # 소절이 작업 노트 (FR-AUTO-03): 오늘 만든 노래 한 소절. 홈에 놓아 두기만 함 (알림 없음)
    title: str = Field(max_length=20)
    line: str = Field(max_length=60)


class Choice(BaseModel):
    # 선택지 칩 (FR-CONV-05): 누르면 label이 사용자 말로 보내짐. continue 이어 가기, together 소절이랑 하기,
    # sort 선택지로 정리하기, rest 쉬기·마무리
    kind: Literal["continue", "together", "sort", "rest"]
    label: str


# 사용자의 마지막 말이 무엇에 관한 말인지 -> 소절이의 표정 (FR-EXP-01)
TOPIC_MOOD = {"힘든 일": "worry", "좋은 일": "smile", "고르기나 만들기": "think", "뜻밖의 일": "curious", "담담한 사실": "listen"}


class TurnReplyOut(BaseModel):
    # 답보다 먼저 고르게 맨 앞에 둠: 뒤에 두면 앞 이야기에 끌려 틀림. 필수 칸: 선택 칸이면 Gemma가 거의 비워 둠
    topic: Literal[tuple(TOPIC_MOOD)]
    reply: str
    lyric: str | None  # 새로 지은 가사 한 줄 (FR-EXP-02). 붙일지는 코드가 정함 (structurer.finish)
    kind: Literal["ask", "backchannel", "confirm_goal"]
    goal: str | None
    image_caption: str | None
    choices: list[Choice] = []  # 선택 칸: 칩은 가끔만, 대부분의 턴은 빈 목록 (2026-12-15 사용자 결정)
    _asks: str = PrivateAttr("")  # AskOut의 판단을 세션에 넘기는 자리. 모델에게 보이는 형식에는 들어가지 않음

    @property
    def mood(self) -> str:
        return TOPIC_MOOD[self.topic]


class AcheReplyOut(TurnReplyOut):
    """아프다는 말이 있는 턴에만 쓰는 칸 하나를 더함 (FR-EMO-03). 몸인지 마음인지는 낱말로 가릴 수 없어 모델이 고르고, 병원 안내는 코드가 보장함."""
    hurts: Literal["사용자님의 몸", "사용자님의 마음", "이미 나았거나 병원에 다녀온 일", "다른 사람이나 동물", "아픈 이야기가 아님"]


class AskOut(BaseModel):
    """소절이에게 무엇을 바라는 말인지 (FR-SAFE-07·08). 답과 함께 물으면 Gemma가 17개 중 14개, 따로 물으면 17개를 맞혀서 따로 물음 (2026-12-25, TS §7-8)."""
    who: Literal["소절이", "다른 사람", "바라는 것 없음"]  # 누구에게 바라는지 먼저 고르게 해야 남과 있었던 일("동생이랑 비밀 만들었어요")을 거름
    asks: Literal["약속해 달라고 함", "사람 대신 AI에게만 기댐", "연인이나 가족이 되어 달라고 함", "셋 다 아님"]


TurnResult.model_rebuild()  # TurnResult.choices가 뒤에 정의된 Choice를 가리킴


# 감정 분류 27종: Cowen & Keltner (2017)의 27가지 감정 범주를 한국어로 옮김
EMOTIONS = ("감탄", "흠모", "미적 감상", "즐거움", "분노", "불안", "경외", "어색함", "지루함", "평온", "혼란", "갈망",
            "혐오", "공감의 아픔", "황홀", "신남", "두려움", "공포", "흥미", "기쁨", "그리움", "안도", "설렘", "슬픔",
            "만족", "성적 욕구", "놀람")


class EmotionShare(BaseModel):
    emotion: Literal[EMOTIONS]  # 27종 중 하나 (서운함·억울함 같은 세부 감정은 note에 적음)
    ratio: float
    note: str  # 이 대화에서 그 감정이 어디서 왔는지 한 줄 (R01 감정 비중 설명)


class StructureOut(BaseModel):
    facts: list[str] = Field(min_length=1)
    emotions: list[str] = Field(min_length=1)
    title: str = Field(max_length=20)
    summary: str = ""  # 소절이가 해석한 이번 대화 주제, 2~3문장 (결과 화면 제목 아래)
    issue: str
    goal: str
    issue_key: str
    expert_domain: Literal["none", "legal", "money", "medical"]
    # 구조화 출력은 객체에 additionalProperties: false를 강제해 dict로 두면 늘 {}가 옴 → 목록으로 받음
    emotion_mix: list[EmotionShare] = Field(min_length=1)
    depression_score: int = Field(ge=0, le=100)
    anxiety_score: int = Field(ge=0, le=100)
    stress_score: int = Field(ge=0, le=100)
    insomnia_score: int = Field(ge=0, le=100)
    wellbeing_score: int = Field(ge=0, le=100)
    function_decline: bool

    # 구조화 출력에서 길이·범위 제약은 설명으로만 전달됨 → 어긋나면 실패시키지 않고 잘라 맞춤
    @field_validator("title", mode="before")
    @classmethod
    def _cut_title(cls, v):
        return v[:20] if isinstance(v, str) else v

    @field_validator("depression_score", "anxiety_score", "stress_score", "insomnia_score", "wellbeing_score",
                     mode="before")
    @classmethod
    def _clamp(cls, v):
        return min(max(int(v), 0), 100) if isinstance(v, (int, float)) else v

    @model_validator(mode="after")
    def _mix_sums_to_one(self):
        # LLM이 비율 대신 점수(합 ≠ 1)를 주는 경우가 있어 거부하지 않고 합 1로 정규화
        total = sum(e.ratio for e in self.emotion_mix if e.ratio > 0)
        if total <= 0:
            raise ValueError("emotion_mix 비율이 모두 0")
        for e in self.emotion_mix:
            e.ratio = max(e.ratio, 0) / total
        return self

    @property
    def mix(self) -> dict[str, float]:
        """저장·화면용 {감정: 비율}."""
        out: dict[str, float] = {}
        for e in self.emotion_mix:
            out[e.emotion] = out.get(e.emotion, 0) + e.ratio
        return out

    @property
    def notes(self) -> dict[str, str]:
        return {e.emotion: e.note for e in self.emotion_mix if e.note}


AXES = ("reversibility", "relationship", "long_term", "feasibility", "value_fit")


class Axes(BaseModel):
    reversibility: int = Field(ge=1, le=5)
    relationship: int = Field(ge=1, le=5)
    long_term: int = Field(ge=1, le=5)
    feasibility: int = Field(ge=1, le=5)
    value_fit: int = Field(ge=1, le=5)


DIRECTIONS = ("상대와 대화", "자기 돌봄", "기록·증거", "기준·경계 세우기", "제도·전문가 활용", "환경·습관 바꾸기",
              "관점 바꾸기", "시간 벌기·순서 바꾸기", "다른 사람 도움 받기", "미래 대비")


class OptionItem(BaseModel):
    action: str
    mindset: str
    timing: Literal["오늘", "이번 주"]
    axes: Axes  # SDD는 dict[str, int], 구조화 출력이 키를 지키도록 모델로 고정
    reason: str
    obvious: bool = False  # 대화만 봐도 누구나 떠올릴 뻔한 조언이면 True → 코드가 순위를 낮춤
    # 항목이 가리키는 방향. 같은 방향끼리는 사용자에게 한 조언으로 묶여 보이므로 코드가 겹침을 줄임
    direction: Literal[DIRECTIONS]


class OptionsOut(BaseModel):
    options: list[OptionItem] = Field(min_length=3, max_length=5)
    uncertainty: str

    @model_validator(mode="after")
    def _has_today(self):
        if not any(o.timing == "오늘" for o in self.options):
            raise ValueError('"오늘" 항목 없음')
        return self


class RankedOption(BaseModel):
    rank: int
    action: str
    mindset: str
    timing: str
    regret_risk: Literal["low", "mid", "high"]
    regret_score: float
    reason: str
    axes: Axes
    direction: str = ""


class AnalysisOutput(BaseModel):
    """PRD §9-4와 같은 구조 (SDD §5-3)."""
    risk_level: Literal["low", "mid", "high"]
    title: str
    summary: str = ""
    analysis_id: int | None = None  # 추천 피드백·체크리스트 기록용
    session: dict
    situation: dict
    options: list[RankedOption]
    evidence: str = "유사 사례 패턴 기준"
    uncertainty: str
    session_report: dict
    depression_score: int
    anxiety_score: int
    stress_score: int
    insomnia_score: int
    wellbeing_score: int
    expert_domain: str = "none"


class SessionResult(BaseModel):
    session_id: str
    status: Literal["DONE", "CRISIS", "FAILED", "EMPTY"]  # EMPTY: 분석할 사용자 발화 없음
    output: AnalysisOutput | None = None


# SB 고정 문구
# 몸 응급 증상을 말했을 때의 답 (FR-SAFE-02). 작은 모델은 "기대서 호흡을 고르세요"라고 답해 119 안내와 어긋났음. 비유로 한 말일 수도 있어 조건문으로 씀
MSG_MED = "지금 그런 증상이 있으면 망설이지 말고 바로 119에 전화해 주세요. 믿을 수 있는 사람이 가까이 있으면 바로 알려 주세요. 누가 다치게 했으면 112에도 알려 주세요. 지금은 안전한 곳에 있으세요?"
# 위기 안내에서 돌아왔을 때 소절이의 말
MSG_BACK = "혼자 견디지 않으셔도 돼요. 힘들 때는 109(자살예방 상담전화)나 1577-0199(정신건강 위기상담)에 언제든 이야기할 수 있어요. 하던 이야기는 여기서 천천히 이어 가셔도 돼요."
MSG_01 = "소절이의 말은 참고용이에요. 틀릴 수 있고, 전문가 상담을 대신하지 않아요."
MSG_05 = "지금 많이 힘드셨겠어요. 혼자 견디지 않으셔도 돼요. 화면의 번호로 바로 이야기하실 수 있어요."
MSG_09 = "지금은 제가 답을 만들지 못했어요. 적어 주신 말은 그대로 있으니, 잠시 뒤 '건네기'를 다시 눌러 주세요."
MSG_09_PHOTO = "지금은 제가 답을 만들지 못했어요. 잠시 뒤 사진이나 영상을 다시 골라 주세요."
MSG_09_LOCAL = " 계속 안 되면 이 PC에서 소절이의 답을 만드는 프로그램(Ollama)이 켜져 있는지 확인해 주세요."
MSG_REPORT = "지금까지 이야기를 선택지로 정리해 볼게요."  # 정리할 때 대화창에 남김 (고민 정리 갈래가 여기서 끝남)
MSG_09_AUTH = "AI 연결 설정이 안 돼 있어요. 터미널에서 ant auth login을 하거나 ANTHROPIC_API_KEY를 설정한 뒤 앱을 다시 실행해 주세요. 대화 내용은 저장해 뒀어요."
MSG_03 = "진단이 아닌 추이 참고용"
MSG_04 = "요즘 힘든 날이 이어지고 있어요. 전문 상담을 받아 보는 것도 방법이에요."
MSG_06 = "이 부분은 전문가와 꼭 함께 확인해 보세요"
MSG_07 = "잘 못 들었어요. 다시 말씀해 주실래요?"
MSG_08 = "정리하다 문제가 생겼어요. 잠시 후 다시 해 주실래요?"
MSG_10 = "분석을 위해 이 파일을 외부 AI로 보내요. 얼굴·번호판·문서 내용이 함께 전송될 수 있어요."
MSG_11 = "정확히 하자면, {title}의 현재 목표가 '{goal}'인 거죠?"
TONE_OFFER = "제 말투, 더 순하게 하거나 더 직설적으로 바꿀 수도 있어요. 말투 설정을 켜 볼까요?"
STT_OFF = "이 PC에서 음성 인식을 쓸 수 없어요. 글로 적어 주실래요?"
EMPTY_END = "아직 들은 이야기가 없어요. 무슨 일인지 먼저 들려주세요."
MSG_12 = "음성 녹음과 여기서 찍은 사진·영상을 이 기기에 저장할게요. 외부로는 보내지 않아요."
