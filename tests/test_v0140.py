"""(FR-CMP-06 반응 상태, FR-CMP-07 먼저 말 걸기, FR-CMP-08 위기·의존 시 끔)."""
from datetime import datetime, timedelta, timezone

from sojeol.core.models import TurnReplyOut
from sojeol.core.session import GREETING
from sojeol.safety import guard
from sojeol.ui import render
from test_integration import NOW, make, talk  # noqa: F401 (fixture)


def _high_dependency(ctl, db):
    ctl.end(talk(ctl, 1), NOW)
    db.set_profile(dependency_level="high")  # 의존 수준은 대화 마무리 처리가 사용자 상태에 저장 (FR-SAFE-06)


def _due(db, title="친구 돈 문제", now=None):
    """점검 시각이 지난 대화 주제 하나."""
    sid = db.con.execute("SELECT id FROM SESSION LIMIT 1").fetchone()[0]
    at = ((now or datetime.now(timezone.utc)) - timedelta(hours=1)).isoformat()
    with db.con:
        db.con.execute("UPDATE SESSION SET title = ? WHERE id = ?", (title, sid))
        db.con.execute("INSERT INTO FOLLOWUP (session_id, scheduled_at, status) VALUES (?, ?, 'pending')", (sid, at))
    return sid


def test_mood_glad_only_on_first_reply_when_familiar_and_not_plain(make):
    ctl, db, _ = make()
    db.set_profile(relationship_stage="familiar")
    sid = ctl.start()
    assert ctl.handle_text(sid, "지훈이가 돈을 안 갚아요").mood == "glad"
    assert ctl.handle_text(sid, "200만 원이에요").mood == "curious"  # 첫 답에서만
    _high_dependency(ctl, db)
    assert ctl.handle_text(ctl.start(), "또 그 얘기예요").mood == "curious"  # 의존 높음: 반가움 끔 (Model Spec §9-2)


def test_mood_follows_what_was_said(make):
    """표정은 사용자의 마지막 말이 무엇에 관한 말인지로 정함. 모델이 답을 쓰기 전에 먼저 고름: 답을 쓴 뒤에 고르면 앞의 힘든 이야기에
    끌려 담담한 말에도 걱정하는 얼굴이 나왔음 (2026-12-24). 비울 수 없는 칸: 선택 칸일 때 Gemma가 12번 중 9번 비웠음."""
    schema = TurnReplyOut.model_json_schema()
    assert list(schema["properties"])[:2] == ["topic", "reply"]
    assert "topic" in schema["required"] and "null" not in str(schema["properties"]["topic"]) and "choices" not in schema["required"]
    ctl, _, fake = make()
    sid = ctl.start()
    for mood in ("smile", "worry", "think", "listen", "curious"):
        fake.mood = mood
        assert ctl.handle_text(sid, "오늘 있었던 일이에요").mood == mood


def test_face_varies_and_follows_how_strongly_the_user_speaks(make):
    """같은 감정이라도 표정 그림은 8가지. 담담한 말에는 잔잔한 1~4, 힘주어 한 말에는 뚜렷한 5~8이 겹치지 않게 돌아가며 나옴."""
    ctl, db, fake = make()
    sid = ctl.start()
    for mood in ("smile", "worry"):
        fake.mood = mood
        calm = [ctl.handle_text(sid, "오늘 있었던 일이에요").face for _ in range(5)]
        strong = [ctl.handle_text(sid, t).face for t in ("오늘 진짜 놀랐어요", "발표가 끝났어요!", "저 붙었어요ㅎㅎ", "너무 오래 걸렸어요")]
        assert set(calm[:4]) == {f"{mood}_{i}" for i in (1, 2, 3, 4)} and calm[4] == calm[0]
        assert set(strong) == {f"{mood}_{i}" for i in (5, 6, 7, 8)}
    db.add_crisis_event(sid, None, "rule", [], None)
    assert ctl.handle_text(sid, "괜찮아졌어요").face is None


def test_hard_story_first_is_not_met_with_a_glad_face(make):
    ctl, db, fake = make()
    db.set_profile(relationship_stage="familiar")
    fake.mood = "worry"
    assert ctl.handle_text(ctl.start(), "오늘 할머니 장례식에 다녀왔어요").mood == "worry"
    fake.mood = "smile"
    assert ctl.handle_text(ctl.start(), "저 합격했어요").mood == "smile"


def test_no_smile_when_dependency_is_high(make):
    ctl, db, fake = make()
    _high_dependency(ctl, db)
    fake.mood = "smile"
    assert ctl.handle_text(ctl.start(), "저 합격했어요").mood == "listen"


def test_warning_sign_beats_the_chosen_face(make):
    ctl, _, fake = make()
    fake.mood = "smile"
    assert ctl.handle_text(ctl.start(), "할머니 말이 갑자기 어눌해졌어요").mood == "worry"


def test_leaving_never_meets_a_worried_face(make):
    """대화를 끝내려는 사용자를 얼굴로 붙잡지 않음 (Model Spec 작별 규칙). 힘든 말이 함께 있으면 위기 신호가 먼저임."""
    ctl, _, fake = make()
    fake.mood = "worry"
    sid = ctl.start()
    for bye in ("이만 잘게요", "나 이제 갈게", "오늘은 그만할게요", "다음에 또 올게요", "잘 자요"):
        assert ctl.handle_text(sid, bye).mood == "listen", bye
    for stay in ("잘게 썬 양파를 태웠어요", "엄마가 병원에 갈게 걱정돼요", "회사를 그만둘까 봐요"):
        assert ctl.handle_text(sid, stay).mood == "worry", stay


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


def test_mood_shown_with_name():
    for m in render.MOOD_LABEL:
        assert "<svg" in render.head_html("소절이", m) and render.MOOD_LABEL[m] in render.head_html("소절이", m)
    assert "<svg" not in render.head_html("소절이", None)
