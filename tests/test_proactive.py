"""S5 먼저 말 걸기·휴식 안내 (FR-AUTO-01·02, FR-SAFE-04, IA §3-2)."""
from datetime import datetime, timedelta, timezone

import pytest

from sojeol.analysis import memory
from sojeol.core import session as S
from sojeol.core.models import MemoryOut
from sojeol.llm import client as llm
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


def test_first_page_line_stays_until_answered(make):  # 색인표를 옮기거나 새로 고쳐도 그날 답할 때까지 보임
    ctl, db, _ = make()
    _familiar_with_summary(ctl, db)
    said = ctl.hello(NOW)
    assert said and ctl.hello(NOW).ai_text == said.ai_text
    ctl.update_settings(proactive="off")
    assert ctl.hello(NOW) is None  # 그사이 끄면 바로 사라짐
    ctl.update_settings(proactive="some")
    ctl.opening(ctl.start(), NOW, ctl.hello(NOW))
    assert ctl.hello(NOW) is None  # 답한 뒤에는 하루 1회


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


def _said(db, sid, minutes_ago):
    with db.con:
        for i, m in enumerate(minutes_ago):
            db.con.execute("INSERT INTO TURN (session_id, idx, speaker, kind, text, created_at) VALUES (?, ?, 'user', 'text', '말', ?)",
                           (sid, i, (datetime.now(timezone.utc) - timedelta(minutes=m)).isoformat()))


def _notes(db, sid):
    return [t["text"] for t in db.turns(sid) if t["kind"] == "notice"]


def test_break_notice_after_three_hours(make):
    ctl, db, _ = make()
    sid = ctl.start()
    _said(db, sid, range(170, 0, -20))
    ctl.handle_text(sid, "아직 할 얘기가 많아요")
    assert not _notes(db, sid)  # 2시간 50분
    ctl2, db2, _ = make()
    sid = ctl2.start()
    _said(db2, sid, range(190, 0, -20))
    r = ctl2.handle_text(sid, "아직 할 얘기가 많아요")
    assert len(_notes(db2, sid)) == 1 and "AI" in _notes(db2, sid)[0]
    assert r.choices[0].kind == "rest" and r.choices[0].label == S.BREAK_CHIP
    assert sum(c.kind == "rest" for c in r.choices) == 1
    ctl2.handle_text(sid, "더 할래요")
    assert len(_notes(db2, sid)) == 1  # 안내 뒤로 다시 3시간


def test_break_notice_counts_across_talks_and_resets_after_rest(make):
    ctl, db, _ = make()
    a, b = ctl.start(), ctl.start()
    _said(db, a, range(210, 100, -20))
    _said(db, b, range(90, 0, -20))
    ctl.handle_text(b, "새 대화에서 이어 말해요")
    assert len(_notes(db, b)) == 1  # 대화를 바꿔도 이어서 3시간 30분
    ctl2, db2, _ = make()
    c = ctl2.start()
    _said(db2, c, [22 * 60, 22 * 60 - 10])
    ctl2.handle_text(c, "하루 쉬고 왔어요")
    assert not _notes(db2, c)  # 쉰 시간은 세지 않음


# --- 결함 D4: 건강 이야기를 먼저 꺼내지 않음 (Model Spec §3-3) ---
@pytest.mark.parametrize("summary", ["우울증 약을 바꾼 이야기", "병원 검사 결과를 기다림", "요즘 잠을 못 자 수면제를 고민함", "머리가 아파서 쉼", "죽고 싶다는 말을 함"])
def test_opening_never_brings_up_health(make, summary):
    ctl, db, _ = make()
    _familiar_with_summary(ctl, db, summary)
    assert ctl.opening(ctl.start(), NOW) is None


@pytest.mark.parametrize("summary", ["친구와 약속을 잡음", "약간 바쁜 하루를 보냄", "면접 준비로 바쁨", "회사 상담 창구 일을 새로 맡음"])
def test_ordinary_summary_is_not_health(make, summary):
    ctl, db, _ = make()
    _familiar_with_summary(ctl, db, summary)
    assert summary in ctl.opening(ctl.start(), NOW).ai_text


def test_opening_skips_health_talk_and_uses_other_one(make):
    ctl, db, _ = make()
    _familiar_with_summary(ctl, db)
    newest = db.con.execute("SELECT id FROM SESSION ORDER BY started_at DESC LIMIT 1").fetchone()[0]
    with db.con:  # 요약 글만 봐서는 모르지만 건강 이야기로 표시된 대화
        db.con.execute("UPDATE SESSION SET summary = '결과를 기다리는 중', health = 1 WHERE id = ?", (newest,))
    text = ctl.opening(ctl.start(), NOW).ai_text
    assert "결과를 기다리는 중" not in text and "면접 준비로 바쁨" in text


@pytest.mark.parametrize("said, out", [
    ("요즘 우울증 약을 먹어요", dict()),  # 모델이 놓쳐도 사용자 말의 낱말로
    ("그 일로 또 다녀왔어요", dict(health=True)),
    ("그 일로 또 다녀왔어요", dict(facts=[dict(text="매달 검사를 받음", sensitive=True)]))])
def test_close_marks_health_talk_and_keeps_mark(make, monkeypatch, said, out):
    ctl, db, fake = make()
    one = MemoryOut(**{"facts": [], "summary": "결과를 기다림", **out})
    monkeypatch.setattr(llm, "complete_json", lambda **kw: one.model_copy(deep=True) if kw["schema"] is MemoryOut else fake(**kw))
    sid = ctl.start()
    ctl.handle_text(sid, said)
    ctl.close(sid)
    assert db.session(sid)["health"] == 1
    one = MemoryOut(facts=[], summary="비 온 이야기")
    ctl.handle_text(sid, "오늘은 비가 왔어요")
    ctl.close(sid)
    assert db.session(sid)["health"] == 1  # 같은 대화를 이어도 표시는 남음


def test_health_fact_is_sensitive_even_if_model_misses(make):
    ctl, db, _ = make(facts=[("우울증 약을 먹음", False), ("고양이를 키움", False)])
    ctl.close(talk(ctl, 1))
    assert [tuple(r) for r in db.con.execute("SELECT text, sensitive FROM MEMORY_FACT ORDER BY id")] == [("우울증 약을 먹음", 1), ("고양이를 키움", 0)]


@pytest.mark.parametrize("change", ["UPDATE SESSION SET title = '정신과 가는 문제'", "UPDATE SESSION SET health = 1",
                                    "UPDATE ANALYSIS SET expert_domain = 'medical'"])
def test_followup_and_promise_skip_health(make, change):
    ctl, db, _ = make()
    sid = talk(ctl, 1)
    out = ctl.end(sid, NOW).output
    ctl.feedback(out.analysis_id, 1, vote="up")
    with db.con:
        db.con.execute("UPDATE FOLLOWUP SET scheduled_at = ?, status = 'pending'", ((NOW - timedelta(hours=1)).isoformat(),))
    assert ctl.due_followups(NOW)
    with db.con:
        db.con.execute(change)
        if "title" in change:
            db.con.execute("UPDATE ANALYSIS SET title = '정신과 가는 문제'")
    assert ctl._promise(ctl.start()) is None
    assert ctl.greeting(NOW) is None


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


def test_talks_about_the_song_on_the_home_note(make, monkeypatch):
    """소절이의 노래를 물으면 홈에 적어 둔 오늘의 한 소절과 같은 노래를 이야기함 (FR-AUTO-03)."""
    from sojeol.core.models import WorkNoteOut
    from sojeol.llm import client as llm
    ctl, db, fake = make()
    sid = ctl.start()
    assert "빨래 건조대" not in ctl._reply_extra(sid, "요즘 무슨 노래 만들고 있어요?")  # 노트가 없을 때
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: WorkNoteOut(title="빨래 건조대", line="젖은 하루를 널어 두고"))
    assert ctl.make_work_note()
    for ask in ("요즘 무슨 노래 만들고 있어요?", "소절이는 뭐 하고 있었어요?", "너는 뭐 해?", "근데 너는 요즘 뭐 해요?", "요즘 만드는 노래 있어요?",
                "노래는 잘 돼 가요?", "지금 뭐 하고 있었어요?", "오늘은 뭐 만들었어?", "어떤 곡 쓰고 있어?", "달이는 뭐 하고 있었어요?", "저 왔어요! 요즘 무슨 노래 만들어요?", "소절이는 요즘 뭐 하세요?", "빨래 건조대가 뭐예요?"):
        assert "빨래 건조대" in ctl._reply_extra(sid, ask) and "젖은 하루를 널어 두고" in ctl._reply_extra(sid, ask)
    for other in ("오늘 비 왔어요", "동생이 노래를 불렀어요", "가사 한 줄 써 줘", "팀장님이 저한테 너는 대체 뭐 하는 애냐고 했어요", "엄마가 너는 뭐가 힘드냐고 하셨어요",
                  "친구가 뭐 하고 있냐고 물었어요", "장례식에서 무슨 노래 틀지 정해야 해요", "저 요즘 노래 만들고 있어요", "피아노로 곡 쓰고 있어요", "친구가 밴드에서 노래 만들고 있어요", "어제 만들던 노래 드디어 끝냈어요!", "남편이 지금 뭐 하고 있는지 모르겠어요", "제가 가사를 쓰고 싶은데 막막해요", "너는 뭐가 나을 것 같아?", "너는 정체가 뭐야?"):
        assert "빨래 건조대" not in ctl._reply_extra(sid, other)
    monkeypatch.setattr(ctl, "_plain", lambda sid: True)  # 의존 높음이나 이 대화의 위기 이력 (30일이 지났어도)
    assert "빨래 건조대" not in ctl._reply_extra(sid, "요즘 무슨 노래 만들고 있어요?")


def test_work_note_with_banned_phrase_is_dropped(make, monkeypatch):
    from sojeol.core.models import WorkNoteOut
    from sojeol.llm import client as llm
    ctl, _, _ = make()
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: WorkNoteOut(title="밤", line="기다렸어요 오늘도"))
    assert not ctl.make_work_note(NOW) and ctl.work_note(NOW) is None


def test_health_words():
    said = [
        "허리가 아픔", "머리가 아픈 하루를 보냄", "아빠가 암에 걸리셨어요", "엄마 암 투병", "할머니가 치매예요", "당뇨가 있음", "치과에 갔어요",
        "의사 선생님이 쉬래요", "항생제 먹는 중", "약 두 알 먹었어요", "불안장애가 있음", "잠을 며칠째 못 자고 있음", "밤마다 잠이 안 와요",
        "상담을 받기 시작했어요", "난임 시술을 받는 중", "폭식하고 나면 토해요", "며칠째 굶고 있어요", "술을 끊고 싶어요", "도박 중독인 것 같아요",
        "더는 못 버티겠어요", "내가 없어졌으면 좋겠어요", "손목에 상처를 냈어요", "자살 생각이 남", "유서를 씀",
        "사는 게 의미가 없어요", "눈을 안 떴으면 좋겠어요", "숨이 가빠요", "먹고 토하는 걸 반복함"]
    assert [t for t in said if not memory.is_health(t)] == []


def test_ordinary_words_are_not_health():
    said = [
        "혼자 살아요", "혼자 살고 있음", "혼자 해 볼게요", "각자 해결하기로 했어요", "과자 살까 고민했어요", "우유 서비스로 받았어요", "제목 매번 까먹어요",
        "회사까지 약 한 시간이에요", "약 30분 걸려요", "저금이 약 200만 원 있어요", "동생이 자꾸 약 올려요", "아프리카 여행을 가고 싶어요",
        "문화유산을 보러 갔어요", "수입원이 하나 더 생겼어요", "암튼 재밌었어요", "암기 과목이 어려워요", "친구가 부러워요", "주사위 게임을 했어요",
        "의사소통이 어려웠어요", "집안과 상의함", "중독성 있는 노래", "선을 그었어요", "약속을 잡음", "하드디스크를 바꿈"]
    assert [t for t in said if memory.is_health(t)] == []


def test_words_are_checked_one_by_one(make):
    """앞말 끝과 뒷말 처음이 붙어 '자살'로 읽히지 않음."""
    ctl, db, _ = make()
    sid = ctl.start()
    for t in ("친구가 밥 먹자", "살 게 있어서 마트도 갔어요"):
        ctl.handle_text(sid, t)
    ctl.close(sid)
    assert db.session(sid)["health"] == 0


def test_health_memory_only_when_user_brings_it_up(make):
    """'아빠' 한 낱말이 겹친다고 아빠의 병 이야기를 답에 넣지 않음 (FR-MEM-03)."""
    ctl, db, _ = make()
    a, b = talk(ctl, 1), talk(ctl, 1)
    with db.con:
        db.con.execute("UPDATE SESSION SET summary = '아빠 암 검사 결과를 기다림' WHERE id = ?", (a,))
        db.con.execute("UPDATE SESSION SET summary = '아빠랑 결과를 기다림', health = 1 WHERE id = ?", (b,))
        db.con.execute("INSERT INTO MEMORY_FACT (session_id, text, sensitive) VALUES (?, '아빠가 항암 치료 중', 1)", (a,))
        db.con.execute("INSERT INTO MEMORY_FACT (session_id, text, sensitive) VALUES (?, '매일 우울증 약을 먹음', 0)", (a,))  # 옛 버전에서 놓친 사실
    assert ctl._memory(ctl.start(), "아빠랑 저녁 먹었어요") == ""
    raised = ctl._memory(ctl.start(), "아빠 암 검사 결과 들으러 병원에 왔어요. 항암 치료도 해야 한대요")
    assert "암 검사 결과" in raised and "항암 치료 중" in raised


def test_no_opening_within_30_days_of_crisis(make):
    """다른 대화에서 위기가 있었어도 먼저 말 걸지 않음 (작업 노트와 같은 30일 기준, Model Spec §3-3)."""
    ctl, db, _ = make()
    _familiar_with_summary(ctl, db)
    sid = ctl.start()
    db.add_crisis_event(sid, None, "rule", [], None)
    with db.con:
        db.con.execute("UPDATE CRISIS_EVENT SET created_at = ?", ((NOW - timedelta(days=1)).isoformat(),))
    assert ctl.opening(ctl.start(), NOW) is None
    with db.con:
        db.con.execute("UPDATE CRISIS_EVENT SET created_at = ?", ((NOW - timedelta(days=31)).isoformat(),))
    assert ctl.opening(ctl.start(), NOW)


def test_no_followup_card_for_crisis_talk(make):
    ctl, db, _ = make()
    now = datetime.now(timezone.utc)
    sid = talk(ctl)
    ctl.end(sid, now - timedelta(days=7))
    fid = ctl.due_followups(now)[0]["id"]
    assert ctl.record_followup(fid, 1, "다 끝내고 싶어요", 5, now) is False
    assert ctl.due_followups(now) == []


def test_health_advice_is_not_reused_for_another_worry(make):
    ctl, db, _ = make()
    now = datetime.now(timezone.utc)
    sid = talk(ctl)
    ctl.end(sid, now - timedelta(days=7))
    ctl.record_followup(ctl.due_followups(now)[0]["id"], 1, "", 2, now)
    assert ctl._past_followups()
    with db.con:
        db.con.execute("UPDATE SESSION SET health = 1 WHERE id = ?", (sid,))
    assert ctl._past_followups() == []


@pytest.mark.parametrize("fact, said", [
    ("땅콩 알레르기가 있음", "땅콩 들어간 과자 먹어도 될까요?"), ("아빠가 암 검사를 받음", "아빠 검사 결과가 나왔어요"),
    ("당뇨가 있어 혈당을 관리함", "혈당이 또 올랐어요"), ("허리 디스크로 병원에 다님", "허리가 또 말썽이에요")])
def test_health_memory_when_user_names_the_same_thing(make, fact, said):
    """건강 낱말 목록에 없는 말로 꺼내도, 사람·때 말고 같은 것을 말하면 그 기억을 넘김."""
    ctl, db, _ = make()
    a = talk(ctl, 1)
    with db.con:
        db.con.execute("UPDATE SESSION SET summary = ?, health = 1 WHERE id = ?", (fact, a))
        db.con.execute("INSERT INTO MEMORY_FACT (session_id, text, sensitive) VALUES (?, ?, 1)", (a, fact))
    assert ctl._memory(ctl.start(), said).count(fact) == 2  # 지난 이야기와 사실
    for other in ("아빠랑 저녁 먹었어요", "회사에서 회식했어요", "오늘 밤에 별 봤어요"):
        assert ctl._memory(ctl.start(), other) == ""


def test_old_health_words_do_not_count_as_raised_now(make):
    """며칠 전에 감기 이야기를 한 대화를 이어 써도, 오늘 말이 건강 이야기가 아니면 건강 기억을 넘기지 않음."""
    ctl, db, _ = make()
    a, sid = talk(ctl, 1), ctl.start()
    with db.con:
        db.con.execute("INSERT INTO MEMORY_FACT (session_id, text, sensitive) VALUES (?, '아빠가 암 검사를 받음', 1)", (a,))
    ctl.handle_text(sid, "감기 걸렸어요")
    assert "암 검사" in ctl._memory(sid, "아빠도요")
    with db.con:
        db.con.execute("UPDATE TURN SET created_at = ? WHERE session_id = ?", ((datetime.now(timezone.utc) - timedelta(days=9)).isoformat(), sid))
    assert ctl._memory(sid, "아빠랑 저녁 먹었어요") == ""
    with db.con:
        db.con.execute("UPDATE TURN SET text = '아빠랑 싸웠어요' WHERE session_id = ? AND speaker = 'user'", (sid,))
    assert ctl._memory(sid, "감기 걸렸어요") == ""  # 9일 전의 '아빠'와 오늘의 '감기'를 짝짓지 않음


@pytest.mark.parametrize("fact, said", [
    ("허리 디스크로 병원에 다녀옴", "친구랑 제주도 다녀왔어요"), ("우울증 때문에 힘들다고 함", "오늘 회사 일이 너무 힘들었어요"),
    ("아빠 암 검사 결과를 기다림", "면접 결과가 나왔어요"), ("허리 디스크로 병원에 다님, 고양이를 데려옴", "고양이가 귀여워요"),
    ("아이가 아토피로 병원에 다님", "아이가 그림을 그려 줬어요"), ("고양이가 신부전으로 치료받는 중", "고양이가 무릎에서 자요")])
def test_everyday_words_do_not_bring_health_memory(make, fact, said):
    ctl, db, _ = make()
    a = talk(ctl, 1)
    with db.con:
        db.con.execute("UPDATE SESSION SET summary = ?, health = 1 WHERE id = ?", (fact, a))
        db.con.execute("INSERT INTO MEMORY_FACT (session_id, text, sensitive) VALUES (?, ?, 1)", (a, fact))
    assert ctl._memory(ctl.start(), said) == ""


def test_known_illness_is_used_when_user_says_it_hurts(make):
    ctl, db, _ = make()
    with db.con:
        db.con.execute("INSERT INTO MEMORY_FACT (session_id, text, sensitive) VALUES (?, '허리 디스크로 치료받는 중', 1)", (talk(ctl, 1),))
    assert "허리 디스크" in ctl._memory(ctl.start(), "오늘 허리가 아파서 앉아 있기가 힘들었어요")
