"""S5 먼저 말 걸기·휴식 안내 (FR-AUTO-01·02, FR-SAFE-04, IA §3-2)."""
from datetime import datetime, timedelta, timezone

from sojeol.core import session as S
from sojeol.safety import guard
from test_integration import NOW, make, talk  # noqa: F401 (fixture)


def _familiar_with_summary(ctl, db, summary="면접 준비로 바쁨"):
    for d in (3, 2, 1):
        sid = talk(ctl, 1)
        ctl.close(sid, NOW)
        t = (NOW - timedelta(days=d)).isoformat()
        with db.con:
            db.con.execute("UPDATE SESSION SET started_at = ?, last_active_at = ?, summary = ? WHERE id = ?",
                           (t, t, summary, sid))
    assert ctl.relationship(now=NOW) == "familiar"


def test_opening_continues_last_story_as_first_chat_message(make):
    ctl, db, _ = make()
    _familiar_with_summary(ctl, db)
    sid = ctl.start()
    op = ctl.opening(sid, NOW)
    assert "면접 준비로 바쁨" in op.ai_text and not guard.check(op.ai_text)
    assert db.turns(sid)[0]["kind"] == "greet" and op.choices[-1].kind == "rest"
    assert ctl.opening(ctl.start(), NOW) is None  # 하루 1회


def test_opening_off_for_first_stage_memory_off_and_mid_dependency_next_day(make):
    ctl, db, _ = make()
    sid = talk(ctl, 1)
    ctl.close(sid, NOW)
    with db.con:
        db.con.execute("UPDATE SESSION SET summary = '면접 준비로 바쁨'")
    assert ctl.opening(ctl.start(), NOW) is None  # 처음 만남: 지난 이야기를 끌어오지 않음
    ctl2, db2, _ = make()
    _familiar_with_summary(ctl2, db2)
    ctl2.update_settings(memory_enabled=0)
    assert ctl2.opening(ctl2.start(), NOW) is None
    ctl2.update_settings(memory_enabled=1)
    db2.set_profile(dependency_level="mid")
    assert ctl2.opening(ctl2.start(), NOW)
    assert ctl2.opening(ctl2.start(), NOW + timedelta(days=1)) is None  # 의존 중간: 이틀에 1회
    assert ctl2.opening(ctl2.start(), NOW + timedelta(days=2))


def test_break_notice_after_three_hours(make, monkeypatch):
    ctl, db, _ = make()
    sid = talk(ctl, 1)
    assert not any(t["kind"] == "notice" for t in db.turns(sid))
    later = datetime.now(timezone.utc) + timedelta(hours=3, minutes=1)
    monkeypatch.setattr(S, "_utcnow", lambda: later)
    r = ctl.handle_text(sid, "아직 할 얘기가 많아요")
    notes = [t for t in db.turns(sid) if t["kind"] == "notice"]
    assert len(notes) == 1 and "AI" in notes[0]["text"]
    assert r.choices[0].kind == "rest" and r.choices[0].label == S.BREAK_CHIP
    assert sum(c.kind == "rest" for c in r.choices) == 1


def test_work_note_once_a_day_and_hidden_for_high_dependency(make, monkeypatch):
    from sojeol.core.models import WorkNoteOut
    from sojeol.llm import client as llm
    ctl, db, fake = make()
    calls = []

    def note(system, messages, schema, model, **kw):
        if schema is WorkNoteOut:
            calls.append(1)
            return WorkNoteOut(title="빨래 건조대", line="젖은 하루를 널어 두고 바람을 기다려")
        return fake(system, messages, schema, model, **kw)
    monkeypatch.setattr(llm, "complete_json", note)
    assert ctl.make_work_note(NOW) and not ctl.make_work_note(NOW)  # 하루 1개
    assert ctl.work_note(NOW)["title"] == "빨래 건조대" and len(calls) == 1
    db.set_profile(dependency_level="high")
    assert ctl.work_note(NOW) is None and not ctl.make_work_note(NOW + timedelta(days=1))


def test_work_note_with_banned_phrase_is_dropped(make, monkeypatch):
    from sojeol.core.models import WorkNoteOut
    from sojeol.llm import client as llm
    ctl, _, _ = make()
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: WorkNoteOut(title="밤", line="기다렸어요 오늘도"))
    assert not ctl.make_work_note(NOW) and ctl.work_note(NOW) is None
