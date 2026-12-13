"""MVP v0.9.0: 위기 누적 점수, 연락망에서 빨리 돌아오면 점수 크게 낮춤."""
from datetime import datetime, timedelta, timezone

import pytest

from sojeol.safety import crisis
from test_integration import make  # noqa: F401 (fixture)


@pytest.fixture
def signals(monkeypatch):
    """턴마다 위기 판정 신호를 차례로 돌려주는 모의."""
    queue: list[str | None] = []

    def fake(text, ctx, model):
        s = queue.pop(0)
        return crisis.GateResult(s == "crisis", "rule" if s == "crisis" else None, [], None, s)
    monkeypatch.setattr(crisis, "gate", fake)
    return queue


def _say(ctl, sid, signal, queue):
    queue.append(signal)
    return ctl.handle_text(sid, "말").crisis


def test_one_warning_does_not_open_help_two_do(make, signals):
    ctl, _, _ = make()
    sid = ctl.start()
    assert not _say(ctl, sid, "warning", signals)
    assert _say(ctl, sid, "warning", signals)


def test_casual_words_alone_rarely_open_help(make, signals):
    ctl, _, _ = make()
    sid = ctl.start()
    for s in ["casual", None, "casual", None, "casual", None, "casual"]:
        assert not _say(ctl, sid, s, signals)  # 신호 없는 말마다 점수가 줄어듦


def test_quick_return_cuts_score_but_clear_crisis_still_opens(make, signals):
    ctl, db, _ = make()
    sid = ctl.start()
    assert _say(ctl, sid, "crisis", signals)
    assert ctl.resume_after_crisis(sid) is True
    assert not _say(ctl, sid, "warning", signals)  # 20 + 50: 연락망이 바로 다시 뜨지 않음
    assert _say(ctl, sid, "crisis", signals)  # 명확한 위기 표현은 언제나 바로


def test_slow_return_keeps_more_score(make, signals):
    ctl, db, _ = make()
    sid = ctl.start()
    assert _say(ctl, sid, "crisis", signals)
    later = datetime.now(timezone.utc) + timedelta(minutes=5)
    assert ctl.resume_after_crisis(sid, later) is False
    assert _say(ctl, sid, "warning", signals)  # 50 + 50
