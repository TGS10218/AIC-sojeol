"""사용자가 말한 일정 다음 날 한 번만 묻기 (FR-AUTO-01, Model Spec §3-3). 날짜는 코드가 계산하고 모델은 그 일의 이름만 고름."""
from datetime import date, datetime, timedelta, timezone

import pytest

from sojeol.analysis import plans
from sojeol.core.models import PlanOut
from sojeol.llm import client as llm
from sojeol.safety import guard
from test_integration import NOW, make  # noqa: F401 (fixture)

THU = date(2026, 12, 24)


@pytest.mark.parametrize("text, want", [
    ("내일 면접이에요", date(2026, 12, 25)), ("모레 발표해요", date(2026, 12, 26)), ("사흘 뒤에 이사해요", None),
    ("3일 뒤에 시험 봐요", date(2026, 12, 27)), ("다음 주 화요일에 오디션이 있어요", date(2026, 12, 29)),
    ("이번 주 토요일에 결혼식 가요", date(2026, 12, 26)), ("금요일에 공연 봐요", date(2026, 12, 25)),
    ("이번 주말에 여행 가요", date(2026, 12, 27)), ("1월 3일에 입사해요", date(2027, 1, 3)),
    ("지난 금요일에 면접 봤어요", None), ("내일모레 시험이에요", date(2026, 12, 26)), ("오늘 떡볶이 먹었어요", None),
    ("12월 45일에 봐요", None), ("6월 1일에 졸업해요", None), ("이번 주 월요일에 발표했어요", None)])
def test_day_is_counted_by_code(text, want):
    assert plans.when(text, THU) == want  # 두 달보다 먼 날, 지난 날은 계기로 쓰지 않음


def _told(make, monkeypatch, text, what, at=NOW, who="사용자"):
    ctl, db, fake = make()
    asked = []

    def model(system, messages, schema, model, **kw):
        if schema is PlanOut:
            asked.append(messages[0]["content"])
            return PlanOut(who=who, what=what)
        return fake(system, messages, schema, model, **kw)
    monkeypatch.setattr(llm, "complete_json", model)
    sid = ctl.start()
    ctl.handle_text(sid, text)
    with db.con:
        db.con.execute("UPDATE TURN SET created_at = ?", (at.isoformat(),))
    ctl.close(sid, at)
    return ctl, db, asked


def test_asks_once_the_day_after(make, monkeypatch):
    ctl, db, asked = _told(make, monkeypatch, "내일 면접이에요. 떨려요", "면접")
    assert asked == ["내일 면접이에요."]  # 날짜가 든 문장만 모델에 보임
    assert ctl.hello(NOW + timedelta(days=1)) is None  # 그날에는 묻지 않음
    said = ctl.hello(NOW + timedelta(days=2))
    assert "어제가 면접 날이라고 하셨죠" in said.ai_text and not guard.check(said.ai_text) and said.choices[-1].kind == "rest"
    assert ctl.hello(NOW + timedelta(days=2)).ai_text == said.ai_text  # 답할 때까지는 그날 그대로 보임
    assert ctl.hello(NOW + timedelta(days=3)) is None  # 답이 없어도 다시 묻지 않음


def test_late_visit_and_expiry(make, monkeypatch):
    ctl, _, _ = _told(make, monkeypatch, "내일 면접이에요", "면접")
    assert "며칠 전이 면접 날이라고" in ctl.hello(NOW + timedelta(days=4)).ai_text
    ctl, _, _ = _told(make, monkeypatch, "내일 면접이에요", "면접")
    assert ctl.hello(NOW + timedelta(days=9)) is None  # 오래 지난 일은 꺼내지 않음


@pytest.mark.parametrize("text, what", [("내일 병원에서 검사 받아요", "검사"), ("내일 할머니 발인이에요", "발인"),
                                        ("내일 면접이에요", "결혼식"), ("내일 비 온대요", None)])
def test_health_grief_and_made_up_plans_are_not_raised(make, monkeypatch, text, what):
    ctl, db, _ = _told(make, monkeypatch, text, what)
    assert db.con.execute("SELECT COUNT(*) FROM PLAN").fetchone()[0] == 0 and ctl.hello(NOW + timedelta(days=2)) is None


def test_other_peoples_plans_are_not_raised(make, monkeypatch):
    ctl, db, _ = _told(make, monkeypatch, "내일 동생이 시험 봐요", "시험", who="다른 사람")
    assert ctl.hello(NOW + timedelta(days=2)) is None


def test_plan_follows_memory_and_safety_switches(make, monkeypatch):
    later = NOW + timedelta(days=2)
    ctl, db, _ = _told(make, monkeypatch, "내일 면접이에요", "면접")
    key = next(k for t, k in ctl.memories() if "면접" in t and k.startswith("d:"))  # 기억 화면에 보이고 지울 수 있음
    ctl.update_settings(memory_enabled=0)
    assert ctl.hello(later) is None
    ctl.update_settings(memory_enabled=1)
    db.set_profile(dependency_level="high")
    assert ctl.hello(later) is None
    db.set_profile(dependency_level="low")
    ctl.forget([key])
    assert ctl.hello(later) is None and "PLAN" in db.export()


def test_failed_plan_call_does_not_block_closing(make, monkeypatch):
    ctl, db, fake = make()

    def model(system, messages, schema, model, **kw):
        if schema is PlanOut:
            raise llm.LLMError("down")
        return fake(system, messages, schema, model, **kw)
    monkeypatch.setattr(llm, "complete_json", model)
    sid = ctl.start()
    ctl.handle_text(sid, "내일 면접이에요")
    assert ctl.close(sid)


def test_preparation_is_not_the_event(monkeypatch):  # "어제가 발표 준비 날"이 아니라 "발표 날"
    monkeypatch.setattr(llm, "complete_json", lambda **k: PlanOut(who="사용자", what="발표 준비"))
    assert plans.extract([("3일 뒤에 발표가 있어서 준비 중이에요", THU)], "m") == [("발표", date(2026, 12, 27))]
