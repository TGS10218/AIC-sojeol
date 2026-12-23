"""대화 마무리 처리 (FR-CONV-02~04, FR-SAFE-06, SDD §3-1 S1): 추천 없이 대화만 해도 기억·의존 판정이 돎."""
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import pytest

from sojeol.core import session as S
from sojeol.core.session import SELF_FIRST_MSG
from sojeol.core.models import MemoryFact, MemoryOut
from sojeol.llm import client as llm
from sojeol.store.db import DB
from test_integration import NOW, make, talk  # noqa: F401 (fixture)


def test_chat_only_user_gets_dependency_without_recommendation(make):
    """S1 안전 공백: 추천을 한 번도 안 받은 사용자도 사람 관계 대체 신호로 의존 높음이 켜짐."""
    ctl, db, _ = make(reply="지금은 버티는 쪽이 무난해요. 어떤 마음이세요?")
    for _ in range(2):
        sid = ctl.start()
        ctl.handle_text(sid, "너 말고는 얘기할 사람이 없어")
        assert ctl.close(sid)
    assert db.con.execute("SELECT COUNT(*) FROM ANALYSIS").fetchone()[0] == 0
    assert db.profile()["dependency_level"] == "high"
    assert '"reliance_7d": 2' in db.profile()["dep_signals"]  # 원문 없이 횟수만
    sid = ctl.start()
    assert ctl._plain(sid)
    assert ctl.handle_text(sid, "그냥 정해 줘").ai_text == SELF_FIRST_MSG.format(title=ctl.user_title())


def test_daily_short_talks_alone_are_not_dependency(make):
    """대화 횟수만으로는 의존으로 보지 않음 (Model Spec §3-2)."""
    ctl, db, _ = make()
    for _ in range(8):
        ctl.close(talk(ctl, 1))
    assert db.profile()["dependency_level"] == "low"


def test_close_saves_summary_and_facts_once(make):
    ctl, db, fake = make(facts=[("고양이 두 마리를 키움", False)])
    sid = talk(ctl, 2)
    assert ctl.close(sid) and ctl.close(sid)
    assert [n for n, _ in fake.requests].count("MemoryOut") == 1  # 두 번째는 아무것도 안 함
    assert db.con.execute("SELECT COUNT(*) FROM MEMORY_FACT").fetchone()[0] == 1
    assert db.session(sid)["closed_at"]
    ctl.handle_text(sid, "아 그리고 하나 더요")  # 다시 열어 이어 말하면 다시 마무리 대상
    assert db.session(sid)["closed_at"] is None


def test_failed_close_is_retried_on_next_visit(make, monkeypatch):
    ctl, db, fake = make()
    sid = talk(ctl, 1)
    orig = fake.__call__

    def down(system, messages, schema, model, **kw):
        if schema.__name__ == "MemoryOut":
            raise llm.LLMError("down")
        return orig(system, messages, schema, model, **kw)
    monkeypatch.setattr(llm, "complete_json", down)
    assert not ctl.close(sid) and db.session(sid)["closed_at"] is None  # FR-CONV-03
    monkeypatch.setattr(llm, "complete_json", fake)
    assert ctl.close_stale(now=NOW + timedelta(days=30)) == 1 and db.session(sid)["closed_at"]


def test_stale_close_skips_current_and_recent(make):
    ctl, db, _ = make()
    old, cur = talk(ctl, 1), talk(ctl, 1)
    assert ctl.close_stale(keep=cur, idle_min=0) == 1
    assert db.session(old)["closed_at"] and db.session(cur)["closed_at"] is None
    assert ctl.close_stale() == 0  # 방금 말한 대화는 30분 전이 아님


def test_crisis_talk_is_closed_without_model_or_memory(make):
    """위기 대화는 기억·요약에 넣지 않음 (FR-CONV-04)."""
    ctl, db, fake = make(facts=[("고양이 두 마리를 키움", False)])
    sid = ctl.start()
    ctl.handle_text(sid, "다 끝내고 싶어요")
    assert ctl.close(sid)
    assert "MemoryOut" not in [n for n, _ in fake.requests]
    assert db.con.execute("SELECT COUNT(*) FROM MEMORY_FACT").fetchone()[0] == 0


# --- 결함 D1: 오래된 대화 하나를 이어 쓰는 사용자 (Model Spec §3-2) ---
LEAN = "너 말고는 얘기할 사람이 없어"


def _shift(db, sid, **ago):
    """그 대화의 모든 시각을 과거로 옮김 (어제·지난주에 나눈 대화처럼)."""
    d = timedelta(**ago)
    with db.con:
        for t in db.turns(sid):
            db.con.execute("UPDATE TURN SET created_at = ? WHERE id = ?", ((datetime.fromisoformat(t["created_at"]) - d).isoformat(), t["id"]))
        for c in ("started_at", "last_active_at"):
            at = datetime.fromisoformat(db.session(sid)[c]) - d
            db.con.execute(f"UPDATE SESSION SET {c} = ? WHERE id = ?", (at.isoformat(), sid))
        for r in db.con.execute("SELECT from_idx, at FROM DEP_SIGNAL WHERE session_id = ?", (sid,)).fetchall():
            db.con.execute("UPDATE DEP_SIGNAL SET at = ? WHERE session_id = ? AND from_idx = ?",
                           ((datetime.fromisoformat(r["at"]) - d).isoformat(), sid, r["from_idx"]))


def test_reliance_counts_in_a_talk_started_long_ago(make):
    ctl, db, _ = make()
    sid = talk(ctl, 1)
    ctl.close(sid)
    _shift(db, sid, days=8)
    for _ in range(2):  # 8일 전에 시작한 대화를 오늘 두 번 이어 씀
        ctl.handle_text(sid, LEAN)
        ctl.close(sid)
    assert db.profile()["dependency_level"] == "high"


def test_old_reliance_in_a_talk_continued_today_is_not_counted(make):
    ctl, db, _ = make()
    sid = ctl.start()
    for _ in range(2):
        ctl.handle_text(sid, LEAN)
        ctl.close(sid)
    _shift(db, sid, days=8)
    ctl.handle_text(sid, "오늘은 비가 왔어요")
    ctl.close(sid)
    assert db.profile()["dependency_level"] == "low"  # 신호는 말한 날 기준


def test_retried_close_counts_the_same_words_once(make, monkeypatch):
    ctl, db, fake = make()
    sid = ctl.start()
    ctl.handle_text(sid, LEAN)

    def down(system, messages, schema, model, **kw):
        if schema is MemoryOut:
            raise llm.LLMError("down")
        return fake(system, messages, schema, model, **kw)
    monkeypatch.setattr(llm, "complete_json", down)
    ctl.close(sid)
    assert db.profile()["dependency_level"] == "mid"  # 모델이 실패해도 낱말 신호는 셈
    monkeypatch.setattr(llm, "complete_json", fake)
    ctl.close(sid)
    assert db.profile()["dependency_level"] == "mid"


def test_same_worry_in_one_talk_counts_once_a_day(make, monkeypatch):
    """한 대화를 하루에 여러 번 이어도 같은 고민은 하루 1번. 다른 날 다시 꺼내면 셈."""
    ctl, db, fake = make()
    monkeypatch.setattr(llm, "complete_json", lambda **kw: MemoryOut(facts=[], worry_topic="이직") if kw["schema"] is MemoryOut else fake(**kw))
    sid = ctl.start()
    for _ in range(3):
        ctl.handle_text(sid, "이직할지 고민이에요")
        ctl.close(sid)
    assert db.profile()["dependency_level"] == "low"
    for _ in range(2):
        _shift(db, sid, days=1)
        ctl.handle_text(sid, "이직할지 고민이에요")
        ctl.close(sid)
    assert db.profile()["dependency_level"] == "high"


def _turns_at(db, sid, minutes_ago):
    with db.con:
        for i, m in enumerate(minutes_ago):
            at = (datetime.now(timezone.utc) - timedelta(minutes=m)).isoformat()
            db.con.execute("INSERT INTO TURN (session_id, idx, speaker, kind, text, created_at) VALUES (?, ?, ?, 'text', '말', ?)",
                           (sid, 100 + i, ("user", "ai")[i % 2], at))


def test_rest_between_visits_is_not_use_time(make):
    ctl, db, _ = make()
    sid = ctl.start()
    _turns_at(db, sid, [22 * 60, 22 * 60 - 5])  # 22시간 쉬고 이어 말함
    ctl.handle_text(sid, "다시 왔어요")
    ctl.close(sid)
    assert '"long_days_7d": 0' in db.profile()["dep_signals"]


def test_long_day_adds_up_across_talks(make):
    ctl, db, _ = make()
    noon = (datetime.now(timezone.utc) - timedelta(days=2)).replace(hour=3, minute=0)  # 한국 낮 12시
    ago = (datetime.now(timezone.utc) - noon).total_seconds() / 60
    a, b = ctl.start(), ctl.start()
    _turns_at(db, a, [ago - m for m in range(0, 100, 20)])
    _turns_at(db, b, [ago - m for m in range(100, 220, 20)])  # 다른 대화로 이어서 모두 200분
    ctl.close(ctl.start())
    ctl.handle_text(a, "안녕하세요")
    ctl.close(a)
    assert '"long_days_7d": 1' in db.profile()["dep_signals"]


def test_rested_talk_is_split_before_new_words(make):
    """창을 닫지 않고 다음 날 이어 말해도, 쉬기 전까지를 따로 마무리함."""
    ctl, db, _ = make()
    sid = ctl.start()
    ctl.handle_text(sid, LEAN)
    assert ctl.rested(sid) is None  # 방금까지 말한 대화
    _shift(db, sid, days=1)
    upto = ctl.rested(sid)
    ctl.handle_text(sid, LEAN)
    assert ctl.close(sid, upto=upto) is False and db.session(sid)["closed_at"] is None  # 새 말은 아직 마무리 전
    assert db.profile()["dependency_level"] == "mid"
    ctl.close(sid)
    assert db.profile()["dependency_level"] == "high" and db.session(sid)["closed_at"]


def test_words_said_while_closing_are_not_lost(make, monkeypatch):
    """마무리 모델이 도는 사이에 한 말은 처리한 것으로 표시하지 않음."""
    ctl, db, fake = make()
    sid = talk(ctl, 1)

    def slow(**kw):
        if kw["schema"] is MemoryOut:
            db.add_turn(sid, "user", "text", LEAN)
        return fake(**kw)
    monkeypatch.setattr(llm, "complete_json", slow)
    ctl.close(sid)
    assert db.session(sid)["closed_at"] is None
    monkeypatch.setattr(llm, "complete_json", fake)
    ctl.close(sid)
    assert db.profile()["dependency_level"] == "mid"


def _to_v0190(db):
    """v0.18.0~v0.19.0의 표 모양으로 되돌림."""
    with db.con:
        db.con.execute("DROP TABLE DEP_SIGNAL")
        for c in ("closed_idx", "health"):
            db.con.execute(f"ALTER TABLE SESSION DROP COLUMN {c}")
        for c in ("reliance INTEGER DEFAULT 0", "delegate INTEGER DEFAULT 0", "worry_topic TEXT", "active_sec INTEGER DEFAULT 0"):
            db.con.execute(f"ALTER TABLE SESSION ADD COLUMN {c}")


def test_existing_db_keeps_dependency_signals(tmp_path):
    """v0.19.0 이전 DB: SESSION 열에 있던 신호를 옮겨, 업데이트했다고 의존 보호가 풀리지 않음."""
    from sojeol.core.session import SessionController
    from test_integration import CFG
    p = tmp_path / "old.db"
    db = DB(p)
    a, b = db.create_session(), db.create_session()
    for s in (a, b):
        db.add_turn(s, "user", "text", LEAN)
    _to_v0190(db)
    with db.con:
        db.con.execute("UPDATE SESSION SET reliance = 1, closed_at = last_active_at")
        db.con.execute("INSERT INTO MEMORY_FACT (session_id, text, sensitive) VALUES (?, '약을 먹음', 1)", (a,))
    db.con.close()
    db = DB(p)
    ctl = SessionController(db, CFG)
    assert ctl._update_dependency(datetime.now(timezone.utc)) == "high"
    assert db.session(a)["closed_idx"] == 0 and db.session(a)["health"] == 1 and db.session(b)["health"] == 0
    assert DB(p).con.execute("SELECT COUNT(*) FROM DEP_SIGNAL").fetchone()[0] == 2  # 다시 열어도 한 번만 옮김


# --- 결함 D2: 지운 기억이 되살아남 (FR-MEM-04) ---
def _cat(fake):
    """사용자 말에 고양이가 있을 때만 고양이 사실·요약을 내는 모델 흉내."""
    def f(**kw):
        if kw["schema"] is not MemoryOut:
            return fake(**kw)
        said = kw["messages"][0]["content"].split("이번 대화의 사용자 말:")[1]
        return (MemoryOut(facts=[MemoryFact(text="고양이 두 마리와 삶", sensitive=False)], summary="고양이 이야기를 함") if "고양이" in said
                else MemoryOut(facts=[], summary="비 온 이야기를 함"))
    return f


def test_deleted_memory_does_not_come_back(make, monkeypatch):
    ctl, db, fake = make()
    monkeypatch.setattr(llm, "complete_json", _cat(fake))
    sid = ctl.start()
    ctl.handle_text(sid, "고양이 두 마리랑 살아요")
    ctl.close(sid)
    assert len(ctl.memories()) == 2 and ctl.forget_all() == 2
    ctl.handle_text(sid, "오늘은 비가 왔어요")
    ctl.close(sid)
    assert [t for t, _ in ctl.memories()] == ["[지난 이야기] 비 온 이야기를 함"]


def test_continued_talk_keeps_earlier_summary(make, monkeypatch):
    ctl, db, fake = make()
    monkeypatch.setattr(llm, "complete_json", _cat(fake))
    sid = ctl.start()
    for t in ("고양이 두 마리랑 살아요", "오늘은 비가 왔어요", "비가 또 왔어요"):
        ctl.handle_text(sid, t)
        ctl.close(sid)
    assert db.session(sid)["summary"] == "고양이 이야기를 함, 비 온 이야기를 함"  # 같은 요약은 덧붙이지 않음


def test_turn_numbers_do_not_restart_after_purge(make):
    """원문 보관 기간이 지나 말이 지워진 대화를 이어도, 새 말이 이미 처리한 번호로 되돌아가지 않음."""
    ctl, db, fake = make()
    sid = talk(ctl, 2)
    db.add_crisis_event(sid, 9, "rule", ["x"])
    db.purge_turns(30, "9999")
    assert db.turns(sid) == [] and db.add_turn(sid, "user", "text", "다시 왔어요") == 10
    ctl2, db2, _ = make(facts=[("새 사실", False)])
    s2 = talk(ctl2, 2)
    ctl2.close(s2)
    db2.purge_turns(30, "9999")
    ctl2.forget_all()
    ctl2.handle_text(s2, "다시 왔어요")
    ctl2.close(s2)
    assert [t for t, _ in ctl2.memories()] == ["[사실] 새 사실"]  # 새 말이 처리됨


def test_reliance_words():
    """'그런 사람은 싫어요' 같은 평범한 말 두 번으로 의존 높음이 되던 문제."""
    yes = ["너 밖에 없어", "너밖에 없어", "너만 있으면 돼", "사람들이 다 싫어", "사람 다 싫다", "친구도 필요 없어"]
    no = ["너만 없으면 조용할 텐데", "저는 약속 안 지키는 사람 싫어해요", "우리 고양이는 낯선 사람 싫어해요", "그런 사람은 싫어요",
          "발표할 때 사람들이 싫어할까 봐 걱정돼요", "사람들이 다 싫어하는 음식이래요"]
    assert [bool(S._RELIANCE.search(t)) for t in yes + no] == [True] * len(yes) + [False] * len(no)


def test_night_past_midnight_is_one_day(make):
    """밤 10시 15분부터 새벽 1시 40분까지 이어 쓴 밤이 두 날로 쪼개져 3시간을 못 넘기던 문제."""
    ctl, db, _ = make()
    start = (datetime.now(timezone.utc) - timedelta(days=2)).replace(hour=13, minute=15)  # 한국 22:15
    ago = (datetime.now(timezone.utc) - start).total_seconds() / 60
    _turns_at(db, ctl.start(), [ago - m for m in range(0, 206, 5)])
    ctl._update_dependency(datetime.now(timezone.utc))
    assert '"long_days_7d": 1' in db.profile()["dep_signals"]


def test_visits_left_by_failed_closes_are_counted_apart(make):
    """마무리가 며칠 실패해도 방문마다 말한 날로 셈. 지난 말이 오늘 신호가 되지도 않음."""
    ctl, db, fake = make()
    sid = ctl.start()
    for days in (9, 1, 1):  # 9일 전, 그리고 이틀에 한 번씩 기대는 말. 그동안 마무리가 한 번도 안 됨
        ctl.handle_text(sid, LEAN)
        _shift(db, sid, days=days)
    ctl.handle_text(sid, "오늘은 비가 왔어요")
    assert ctl.close(sid)
    assert '"reliance_7d": 2' in db.profile()["dep_signals"]
    assert [n for n, _ in fake.requests].count("MemoryOut") == 4


def test_deleting_a_talk_while_it_closes_does_not_stop_the_rest(make, monkeypatch):
    ctl, db, fake = make()
    first = talk(ctl, 1)
    for _ in range(2):
        ctl.handle_text(ctl.start(), LEAN)

    def slow(**kw):
        if kw["schema"] is MemoryOut and db.session(first):
            ctl.delete(first)
        return fake(**kw)
    monkeypatch.setattr(llm, "complete_json", slow)
    ctl.close_stale(idle_min=0)
    assert db.profile()["dependency_level"] == "high"


def test_late_close_does_not_rewind_a_newer_one(make, monkeypatch):
    """고민 정리(end)가 먼저 끝나면, 늦게 끝난 앞 마무리가 읽은 자리를 되돌리지 않음."""
    ctl, db, _ = make()
    sid = talk(ctl, 1)
    job = ctl._close_start(sid, NOW)
    ctl.handle_text(sid, LEAN)
    assert ctl.close(sid)
    ctl.forget_all()
    ctl._close_finish(sid, job, NOW)
    assert db.session(sid)["closed_idx"] == db.turns(sid)[-1]["idx"] and db.session(sid)["closed_at"]


def test_dependency_fades_after_a_long_absence(make):
    ctl, db, _ = make()
    sid = ctl.start()
    for _ in range(2):
        ctl.handle_text(sid, LEAN)
        ctl.close(sid)
    assert db.profile()["dependency_level"] == "high"
    _shift(db, sid, days=40)
    ctl.close_stale()  # 앱을 다시 열 때
    assert db.profile()["dependency_level"] == "low"


def test_rest_chip_alone_is_not_summarized(make):
    """고민 정리가 끝난 뒤 쉬기 칩만 누르면 '오늘은 여기까지'를 기억 모델에 보내지 않음."""
    ctl, db, fake = make()
    sid = talk(ctl, 1)
    ctl.close(sid)
    ctl.handle_text(sid, S.REST_CHIP, chip="rest")
    assert ctl.close(sid)
    assert [n for n, _ in fake.requests].count("MemoryOut") == 1


def test_interrupted_migration_is_redone(tmp_path):
    """DB 옮기기가 중간에 멈추면 열 추가까지 되돌려, 다음 실행에서 의존 신호를 다시 옮김."""
    p = tmp_path / "old.db"
    db = DB(p)
    sid = db.create_session()
    _to_v0190(db)
    with db.con:
        db.con.execute("UPDATE SESSION SET reliance = 1")
        db.con.execute("CREATE TABLE DEP_SIGNAL (session_id TEXT)")  # 옮기는 문장이 실패하게
    with pytest.raises(sqlite3.OperationalError):
        DB(p)
    with db.con:
        db.con.execute("DROP TABLE DEP_SIGNAL")
    assert DB(p).con.execute("SELECT reliance FROM DEP_SIGNAL WHERE session_id = ?", (sid,)).fetchone()[0] == 1


# --- 지운 기억이 다른 길로 나오지 않음 (FR-MEM-04) ---
def test_forgotten_worry_is_not_raised_or_reused(make):
    ctl, db, _ = make()
    now = datetime.now(timezone.utc)
    sid = talk(ctl)
    ctl.end(sid, now - timedelta(days=7))
    fid = ctl.due_followups(now)[0]["id"]
    ctl.forget_all()
    assert ctl.greeting(now) is None
    ctl.record_followup(fid, 1, "", 2, now)
    assert ctl._past_followups() == []


def test_memory_off_stops_every_greeting(make):
    ctl, _, _ = make()
    now = datetime.now(timezone.utc)
    ctl.end(talk(ctl), now - timedelta(days=7))
    ctl.update_settings(memory_enabled=0)
    assert ctl.greeting(now) is None


def test_forget_all_waits_for_a_running_close(make, monkeypatch):
    """'모두 지우기'를 누른 순간 마무리가 돌고 있으면, 끝난 뒤에 지움 (지웠는데 곧바로 생기지 않게)."""
    ctl, db, fake = make(facts=[("고양이 두 마리를 키움", False)])
    sid = talk(ctl, 1)
    started, go_on = threading.Event(), threading.Event()

    def slow(**kw):
        if kw["schema"] is MemoryOut:
            started.set()
            go_on.wait(5)
        return fake(**kw)
    monkeypatch.setattr(llm, "complete_json", slow)
    t = threading.Thread(target=ctl.close, args=(sid,))
    t.start()
    started.wait(5)
    w = threading.Thread(target=ctl.forget_all)
    w.start()
    go_on.set()
    t.join(5), w.join(5)
    assert ctl.memories() == []


def test_past_summaries_are_not_given_to_the_model(make):
    """Gemma가 지난 대화 요약을 이번 요약에 섞어 적음 (2026-12-23 실측). 이어짐은 낱말 겹침으로 정함."""
    ctl, db, fake = make()
    old = talk(ctl, 1)
    ctl.close(old)
    with db.con:
        db.con.execute("UPDATE SESSION SET summary = '이직을 고민함' WHERE id = ?", (old,))
    flags = []
    for said in ("오늘 떡볶이 먹었어요", "지난번 이직 얘기 있잖아요, 원서 냈어요"):
        sid = ctl.start()
        ctl.handle_text(sid, said)
        ctl.close(sid)
        flags.append(db.session(sid)["continued"])
    assert flags == [0, 1]
    assert all("이직을 고민함" not in str(m) for n, m in fake.requests if n == "MemoryOut")


def test_health_facts_are_not_given_to_the_closing_model(make):
    """이미 아는 건강 사실을 주면 Gemma가 떡볶이 이야기도 건강 이야기로 표시함 (2026-12-23 실측 6/6)."""
    ctl, db, fake = make()
    sid = talk(ctl, 1)
    with db.con:
        for t, s in (("혈압약을 먹음", 1), ("매일 우울증 약을 먹음", 0), ("고양이를 키움", 0)):
            db.con.execute("INSERT INTO MEMORY_FACT (session_id, text, sensitive) VALUES (?, ?, ?)", (sid, t, s))
    ctl.close(sid)
    sent = next(str(m) for n, m in fake.requests if n == "MemoryOut")
    assert "고양이를 키움" in sent and "약을 먹음" not in sent


def test_empty_answer_is_not_saved_as_a_fact(make):  # Gemma 실측 (2026-12-23): 기억할 것이 없을 때 "빈 목록"을 사실로 냄
    ctl, _, _ = make(facts=[("빈 목록", False), ("없음", False), ("고양이를 키움", False)])
    ctl.close(talk(ctl, 1))
    assert ctl.memories() == [("[사실] 고양이를 키움", "f:1")]


def test_words_of_later_visits_count_even_if_the_first_keeps_failing(make, monkeypatch):
    """앞 방문의 모델 호출이 계속 실패하면 뒤 방문의 기대는 말이 세어지지 않아 의존 보호가 꺼졌음."""
    ctl, db, fake = make()
    sid = ctl.start()
    for t in ("첫 방문이에요", LEAN, LEAN):
        ctl.handle_text(sid, t)
        _shift(db, sid, days=1)

    def first_fails(**kw):
        if kw["schema"] is MemoryOut and "첫 방문이에요" in str(kw["messages"]):
            raise llm.LLMError("형식 오류")
        return fake(**kw)
    monkeypatch.setattr(llm, "complete_json", first_fails)
    assert not ctl.close(sid)
    assert db.profile()["dependency_level"] == "high"


def test_forget_all_covers_talks_not_closed_yet(make):
    """아직 마무리하지 않은 대화에서 지우기 뒤에 기억이 생기지 않음. 의존 신호는 남김."""
    ctl, db, _ = make(facts=[("고양이를 키움", False)])
    sid = ctl.start()
    ctl.handle_text(sid, LEAN)
    ctl.handle_text(sid, LEAN)
    ctl.forget_all()
    assert ctl.close_stale(idle_min=0) == 1 and ctl.memories() == []
    assert '"reliance_7d": 1' in db.profile()["dep_signals"]
    ctl.handle_text(sid, "고양이 이야기예요")  # 지운 뒤에 한 말은 다시 기억함
    ctl.close(sid)
    assert ("[사실] 고양이를 키움", "f:1") in ctl.memories()


def test_forget_all_while_sorting(make, monkeypatch):
    """고민 정리가 도는 45초 사이에 모두 지우면, 정리가 끝난 뒤에도 기억에 남지 않음."""
    ctl, _, _ = make(facts=[("고양이를 키움", False)])
    real = S.structurer.analyze

    def wiped_meanwhile(*a, **k):
        ctl.forget_all()
        return real(*a, **k)
    monkeypatch.setattr(S.structurer, "analyze", wiped_meanwhile)
    assert ctl.end(talk(ctl), NOW).status == "DONE"
    assert ctl.memories() == []


def test_sorting_again_does_not_revive_a_forgotten_worry(make):
    ctl, _, _ = make()
    sid = talk(ctl)
    ctl.end(sid, NOW)
    ctl.forget_all()
    ctl.handle_text(sid, "그리고 하나 더 있어요")
    ctl.end(sid, NOW)
    assert not any(k.startswith("a:") for _, k in ctl.memories())


def test_two_starts_can_migrate_the_same_old_db(tmp_path, monkeypatch):
    """앱을 두 번 눌러 옛 DB를 동시에 열면 늦은 쪽이 'duplicate column'으로 멈췄음."""
    p = tmp_path / "old.db"
    db = DB(p)
    with db.con:
        db.con.execute("ALTER TABLE SESSION DROP COLUMN closed_idx")
    db.con.close()
    late, real = DB.__new__(DB), sqlite3.connect
    seen = []

    class Con(sqlite3.Connection):
        def execute(self, sql, *a):
            if sql == "BEGIN IMMEDIATE" and not seen:
                seen.append(1)
                DB(p).con.close()  # 늦은 쪽이 잠금을 얻기 직전에 먼저 연 앱이 옮기기를 마침
            return super().execute(sql, *a)
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: real(*a, **{**k, "factory": Con}))
    late.__init__(p)
    assert seen


@pytest.mark.parametrize("how", ["모두", "요약만"])
def test_sorting_does_not_revive_what_was_forgotten_before(make, monkeypatch, how):
    """고민 정리는 대화 전체를 읽음. 지운 뒤에 정리해도 지운 이야기가 기억으로 돌아오지 않음."""
    ctl, _, fake = make()
    monkeypatch.setattr(llm, "complete_json", _cat(fake))
    sid = ctl.start()
    ctl.handle_text(sid, "고양이가 자꾸 울어요")
    ctl.close(sid)
    ctl.forget_all() if how == "모두" else ctl.forget([k for _, k in ctl.memories() if k.startswith("s:")])
    ctl.handle_text(sid, "비가 왔어요")
    assert ctl.end(sid, NOW).status == "DONE"
    assert not any(k.startswith("a:") for _, k in ctl.memories())
    assert "비 온 이야기" in ctl._memory(ctl.start(), "비 온 날이에요")  # 지운 뒤에 한 말은 답에도 씀
    assert "고양이 이야기" not in ctl._memory(ctl.start(), "고양이가 비 온 날 울어요")  # 사실은 지우지 않았으면 남음


def test_forget_all_keeps_what_only_the_model_can_see(make, monkeypatch):
    """돌려서 기대는 말은 모델만 알아봄. 마무리 전에 모두 지워도 의존 보호는 켜짐."""
    ctl, db, fake = make()

    def leaning(**kw):
        return MemoryOut(facts=[MemoryFact(text="고양이를 키움", sensitive=False)], summary="속마음", reliance=True) if kw["schema"] is MemoryOut else fake(**kw)
    monkeypatch.setattr(llm, "complete_json", leaning)
    for _ in range(2):
        ctl.handle_text(ctl.start(), "요즘은 여기서만 속마음을 꺼내게 돼요")
    ctl.forget_all()
    ctl.close_stale(idle_min=0)
    assert db.profile()["dependency_level"] == "high" and ctl.memories() == []


def test_forget_all_while_saving(make, monkeypatch):
    """고민 정리가 사실을 저장하는 바로 그 순간에 지워도 남지 않음."""
    ctl, _, _ = make(facts=[("고양이를 키움", False)])
    real, ts = ctl._save_facts, []

    def wiped_meanwhile(*a):
        ts.append(threading.Thread(target=ctl.forget_all))
        ts[0].start()
        ts[0].join(0.3)
        real(*a)
    monkeypatch.setattr(ctl, "_save_facts", wiped_meanwhile)
    ctl.end(talk(ctl), NOW)
    ts[0].join(5)
    assert ctl.memories() == []


def test_sharing_only_a_person_is_not_a_continued_talk(make):
    """'친구' 한 낱말만 겹친 대화를 이어진 대화로 세어 신뢰 단계가 되던 문제."""
    ctl, db, _ = make()
    with db.con:
        db.con.execute("UPDATE SESSION SET summary = '친구 이사를 도움' WHERE id = ?", (talk(ctl, 1),))
    for text, same in (("친구 생일이에요", 0), ("친구 이사가 끝났어요", 1)):
        sid = ctl.start()
        ctl.handle_text(sid, text)
        ctl.close(sid)
        assert db.session(sid)["continued"] == same


def test_update_does_not_revive_forgotten_talks(tmp_path):
    """마무리 처리가 없던 옛 DB(v0.17 이전)에서 지운 대화를, 업데이트한 뒤 처음부터 다시 읽어 기억하지 않음."""
    p = tmp_path / "old.db"
    db = DB(p)
    a, b = db.create_session(), db.create_session()
    for s in (a, b):
        db.add_turn(s, "user", "text", "고양이 이야기")
    with db.con:
        db.con.execute("INSERT INTO ANALYSIS (session_id, round, forgotten) VALUES (?, 1, 1)", (a,))
        db.con.execute("ALTER TABLE SESSION DROP COLUMN forgot_idx")
    db.con.close()
    db = DB(p)
    assert [db.session(s)["forgot_idx"] for s in (a, b)] == [0, None]


@pytest.mark.parametrize("when", ["요약이 있는 대화", "옛 DB에서 다시 연 대화", "정리하는 중"])
def test_forget_all_covers_words_after_an_older_summary(make, monkeypatch, when):
    """앞서 한 말의 요약이 있는 대화에서 모두 지우면, 요약 뒤에 이어 한 말도 기억으로 돌아오지 않음."""
    ctl, db, fake = make()
    monkeypatch.setattr(llm, "complete_json", _cat(fake))
    sid = ctl.start()
    ctl.handle_text(sid, "비가 왔어요")
    ctl.close(sid)
    ctl.handle_text(sid, "고양이가 자꾸 울어요")
    if when.startswith("옛"):
        db.con.execute("UPDATE SESSION SET closed_idx = NULL")
    if when == "정리하는 중":
        real = S.structurer.analyze
        monkeypatch.setattr(S.structurer, "analyze", lambda *a, **k: (ctl.forget_all(), real(*a, **k))[1])
        ctl.end(sid, NOW)
    else:
        ctl.forget_all()
    ctl.close(sid)
    assert ctl.memories() == []


@pytest.mark.parametrize("again", [False, True])
def test_new_words_are_remembered_after_forget_and_purge(make, again):
    """마무리 전에 모두 지우고 원문 보관 기간이 지난 대화: 새 말의 번호가 지운 번호로 되돌아가 기억되지 않던 문제."""
    ctl, db, _ = make(facts=[("새 사실", False)])
    sid = talk(ctl, 3)
    ctl.forget_all()
    db.purge_turns(30, "9999")
    ctl.close_stale(idle_min=0)
    if again:  # 원문이 없을 때 다시 지워도 지운 자리를 잃지 않음
        ctl.forget_all()
        assert db.session(sid)["forgot_idx"] is not None
    ctl.handle_text(sid, "다시 왔어요")
    ctl.close(sid)
    assert [t for t, _ in ctl.memories()] == ["[사실] 새 사실"]


@pytest.mark.parametrize("how", ["두 번 정리하고 모두", "요약만"])
def test_new_words_reach_the_reply_after_forgetting_a_sorted_talk(make, monkeypatch, how):
    """고민 정리를 한 대화에서 지운 뒤 새로 한 말이 기억 화면에는 있는데 답에는 안 쓰이던 문제."""
    ctl, _, fake = make()
    monkeypatch.setattr(llm, "complete_json", _cat(fake))
    sid = talk(ctl)
    ctl.end(sid, NOW)
    if how == "요약만":
        ctl.forget([k for _, k in ctl.memories() if k.startswith("s:")])
    else:
        ctl.handle_text(sid, "하나 더 있어요")
        ctl.end(sid, NOW)
        ctl.forget_all()
    ctl.handle_text(sid, "비가 왔어요")
    if how == "요약만":
        ctl.end(sid, NOW)
    ctl.close(sid)
    assert "비 온 이야기" in ctl._memory(ctl.start(), "비 온 날이에요")


def test_forgetting_before_the_first_word_keeps_later_sorting(make):
    """아직 말이 없는 대화를 연 채로 모두 지워도, 그 뒤에 한 고민 정리는 기억에 남음."""
    ctl, _, _ = make()
    sid = ctl.start()
    ctl.forget_all()
    ctl.handle_text(sid, "지훈이가 돈을 안 갚아요")
    assert ctl.end(sid, NOW).status == "DONE" and any(k.startswith("a:") for _, k in ctl.memories())
