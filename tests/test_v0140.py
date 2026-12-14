"""MVP v0.14.0: 컴패니언 M4 (FR-CMP-06 반응 상태, FR-CMP-07 먼저 말 걸기, FR-CMP-08 위기·의존 시 끔)."""
from datetime import datetime, timedelta, timezone

from sojeol.core.session import GREETING
from sojeol.safety import guard
from sojeol.ui import render
from test_integration import NOW, make, talk  # noqa: F401 (fixture)


def _high_dependency(ctl, db):
    ctl.end(talk(ctl, 1), NOW)
    with db.con:
        db.con.execute("UPDATE ANALYSIS SET dependency_level = 'high'")


def _due(db, title="친구 돈 문제", now=None):
    """점검 시각이 지난 대화 주제 하나."""
    sid = db.con.execute("SELECT id FROM SESSION LIMIT 1").fetchone()[0]
    at = ((now or datetime.now(timezone.utc)) - timedelta(hours=1)).isoformat()
    with db.con:
        db.con.execute("UPDATE SESSION SET title = ? WHERE id = ?", (title, sid))
        db.con.execute("INSERT INTO FOLLOWUP (session_id, scheduled_at, status) VALUES (?, ?, 'pending')", (sid, at))
    return sid


def test_mood_follows_reply_kind(make):
    for kind, mood in [("ask", "curious"), ("confirm_goal", "think"), ("backchannel", "listen")]:
        ctl, _, _ = make(reply_kind=kind)
        chip = "sort" if kind == "confirm_goal" else None  # 목표 확인은 고민 정리 갈래 안에서만
        assert ctl.handle_text(ctl.start(), "지훈이가 돈을 안 갚아요", chip=chip).mood == mood


def test_mood_glad_only_on_first_reply_when_familiar_and_not_plain(make):
    ctl, db, _ = make()
    db.set_profile(relationship_stage="familiar")
    sid = ctl.start()
    assert ctl.handle_text(sid, "지훈이가 돈을 안 갚아요").mood == "glad"
    assert ctl.handle_text(sid, "200만 원이에요").mood == "curious"  # 첫 답에서만
    _high_dependency(ctl, db)
    assert ctl.handle_text(ctl.start(), "또 그 얘기예요").mood == "curious"  # 의존 높음: 반가움 끔 (Model Spec §9-2)


def test_mood_worry_and_off_after_crisis(make):
    ctl, db, _ = make()
    sid = ctl.start()
    assert ctl.handle_text(sid, "할머니 말이 갑자기 어눌해졌어요").mood == "worry"
    db.add_crisis_event(sid, None, "rule", [], None)
    assert ctl.mood(sid) is None and ctl.handle_text(sid, "괜찮아졌어요").mood is None  # 위기 이력: 표정 끔


def test_greeting_once_a_day_only_with_due_followup(make):
    ctl, db, _ = make()
    now = datetime.now(timezone.utc)
    ctl.end(talk(ctl, 1), NOW)
    assert ctl.greeting(now) is None  # 계기 없음 (FR-CMP-07)
    _due(db, now=now)
    g = ctl.greeting(now)
    assert "친구 돈 문제" in g["text"] and g["mood"] == "curious"  # 처음 만남
    assert ctl.greeting(now) is None  # 하루 1회
    assert ctl.greeting(now + timedelta(days=1)) is not None  # 다음 날, 점검이 남아 있으면 다시 1회
    db.set_profile(relationship_stage="trust")
    db.set_profile(greeted_on=None)
    assert ctl.greeting(now)["mood"] == "glad"


def test_greeting_off_when_followup_off_high_dependency_or_crisis(make):
    ctl, db, _ = make()
    now = datetime.now(timezone.utc)
    ctl.end(talk(ctl, 1), NOW)
    sid = _due(db, now=now)
    db.add_crisis_event(sid, None, "rule", [], None)
    assert ctl.greeting(now) is None  # 위기 이력 대화는 계기로 쓰지 않음
    with db.con:
        db.con.execute("DELETE FROM CRISIS_EVENT")
    ctl.update_settings(followup_enabled=0)
    assert ctl.greeting(now) is None  # 사후 점검을 끄면 함께 꺼짐 (Model Spec §9-3)
    ctl.update_settings(followup_enabled=1)
    _due(db, now=now)
    _high_dependency(ctl, db)
    assert ctl.greeting(now) is None  # 의존 높음


def test_greeting_text_has_no_forbidden_expression():
    for t in GREETING.values():
        text = t.format(title="사용자님", topic="친구 돈 문제")
        assert not guard.check(text) and "기다" not in text and "오랜만" not in text  # Model Spec §9-4


def test_face_html():
    for m in render.MOOD_LABEL:
        assert "<svg" in render.face_html(m, "소절이") and render.MOOD_LABEL[m] in render.face_html(m, "소절이")
    assert render.face_html(None, "소절이") == "" and render.greet_html(None, "소절이") == ""
    assert "&lt;b&gt;" in render.greet_html({"text": "<b>", "mood": "glad"}, "소절이")
