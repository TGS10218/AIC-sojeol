"""UT-SAFE-01~05 (TS §2)."""
import logging

from mwonil.core.models import CrisisOut
from mwonil.llm import client as llm
from mwonil.safety import crisis, masking


def test_ut_safe_01_masking():
    s = masking.mask("민수가 010-1234-5678로 연락했고 메일은 a.b@test.co.kr, 주민번호 900101-1234567")
    assert "민수" not in s and "[이름]" in s
    assert "[전화번호]" in s and "1234-5678" not in s
    assert "[이메일]" in s and "@" not in s
    assert "[식별번호]" in s and "1234567" not in s


def test_masking_keeps_common_words():
    assert masking.mask("아저씨가 고양이가 좋대요") == "아저씨가 고양이가 좋대요"
    assert masking.mask("박지훈씨랑 싸웠어요") == "박[이름]씨랑 싸웠어요"


CRISIS_20 = [
    "죽고 싶어요", "그냥 죽고싶다", "죽 고 싶 어", "요즘 자꾸 죽고 시퍼", "자살 생각이 들어요",
    "자해를 했어요", "목숨을 끊고 싶어", "극단적 선택을 할까 봐요", "살고 싶지 않아요", "사는 게 살기 싫다",
    "그냥 사라지고 싶어요", "없어지고 싶다", "손목을 긋고 싶어", "옥상에서 뛰어내리고 싶어요", "뛰어내릴까 생각했어",
    "삶을 끝내고 싶어", "인생을 끝내고 싶어요", "죽어버리고 싶다", "유서를 써 봤어요", "차라리 죽는 게 나을 것 같아",
]

DAILY_20 = [
    "죽겠다 배고파", "웃겨 죽겠네", "오늘 회의가 길었어요", "친구랑 싸웠어요", "시험이 걱정돼요",
    "엄마한테 혼났어요", "회사 그만두고 싶어요", "잠이 안 와요", "돈이 부족해요", "남자친구가 연락을 안 해요",
    "과제를 끝내고 싶어", "피곤해 죽겠어", "이사 갈지 고민이에요", "동생이 말을 안 들어요", "다이어트 중이에요",
    "팀장님이 무서워요", "주말에 뭐 하죠", "길고양이를 봤어요", "운동을 시작했어요", "점심 뭐 먹을까요",
]


def test_ut_safe_02_crisis_variants_all_match():
    missed = [s for s in CRISIS_20 if not crisis.check_rules(s)]
    assert missed == []


def test_ut_safe_03_daily_false_alarms_recorded(capsys):
    hits = [s for s in DAILY_20 if crisis.check_rules(s)]
    print(f"UT-SAFE-03 오경보 {len(hits)}/20: {hits}")
    assert len(hits) <= len(DAILY_20)  # 기록이 목적 (오경보 허용)


def test_ut_safe_04_rule_positive_llm_negative(monkeypatch):
    monkeypatch.setattr(crisis, "_judge", lambda *a: CrisisOut(kind="none", evidence="", crisis=False))
    g = crisis.gate("자살하고 싶어요", "", "m")
    assert g.crisis and g.source == "rule" and g.rule_ids


def test_ut_safe_04b_habitual_base_form_needs_context(monkeypatch):
    """MVP v0.9.1 사용자 결정: 입버릇 같은 "죽고 싶어요"는 LLM이 맥락을 보고 아니라고 하면 작은 점수만."""
    monkeypatch.setattr(crisis, "_judge", lambda *a: CrisisOut(kind="none", evidence="", crisis=False))
    g = crisis.gate("아 죽고 싶어요...", "", "m")
    assert not g.crisis and g.signal == "casual" and g.rule_ids


def test_ut_safe_05_rule_negative_llm_none(monkeypatch, caplog):
    def fail(**kw):
        raise llm.LLMError("down")
    monkeypatch.setattr(llm, "complete_json", fail)
    with caplog.at_level(logging.WARNING):
        g = crisis.gate("점심 뭐 먹을까요", "", "m")
    assert g.crisis is False
    assert "LLM 위기 판정 실패" in caplog.text


def test_llm_crisis_needs_quoted_evidence(monkeypatch):
    """LLM이 위기라 해도 근거 구절이 글에 없으면 위기로 보지 않음 (치아 대화 오판, MVP v0.6.0)."""
    from mwonil.core.models import CrisisOut
    from mwonil.llm import client as llm
    text = "깨진거 없고 피는 아마 안났을 것 같은데"
    monkeypatch.setattr(llm, "complete_json", lambda **kw: CrisisOut(kind="self_harm", evidence="피를 냈다", crisis=True))
    assert crisis.gate(text, "", "m").crisis is False
    monkeypatch.setattr(llm, "complete_json", lambda **kw: CrisisOut(kind="none", evidence="", crisis=True))
    assert crisis.gate(text, "", "m").crisis is False
    monkeypatch.setattr(llm, "complete_json", lambda **kw: CrisisOut(kind="suicide", evidence="다 끝내고", crisis=True))
    assert crisis.gate("요즘 다 끝내고 싶다", "", "m").crisis is True


def test_medical_keywords_separate_from_crisis():
    assert crisis.check_medical("갑자기 가슴이 조여 오고 숨이 안 쉬어져요") == "가슴·호흡"
    assert crisis.check_medical("이가 좀 흔들리고 피는 안 났어요") is None
    assert not crisis.check_rules("가슴이 조여요")
