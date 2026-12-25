"""UT-LLM-01~02, UT-STORE-01, IT-03 (TS §2~3). LLM은 모의."""
from types import SimpleNamespace as NS

import pytest

from sojeol.core.models import CrisisOut, TurnReplyOut
from sojeol.core.session import SessionController
from sojeol.llm import client as llm
from sojeol import config
from sojeol.store.db import DB

CFG = {"llm": {"turn_model": "m", "model": "m"}, "crisis_score": config.load()["crisis_score"]}


class FakeClient:
    def __init__(self, results):
        self.results = list(results)
        self.calls = 0
        self.messages = self

    def parse(self, **kw):
        self.calls += 1
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        return NS(stop_reason="end_turn", parsed_output=r)


def call(fake):
    return llm.complete_json("s", [{"role": "user", "content": "x"}], CrisisOut, "m", client=fake)


def test_ut_llm_01_retry_once_then_ok():
    fake = FakeClient([ValueError("bad json"), CrisisOut(kind="suicide", evidence="x", crisis=True)])
    assert call(fake).crisis is True and fake.calls == 2


def test_ut_llm_02_two_failures_raise():
    fake = FakeClient([ValueError("bad"), ValueError("bad")])
    with pytest.raises(llm.LLMError):
        call(fake)


def test_ut_store_01_delete_cascades():
    db = DB()
    sid = db.create_session()
    db.add_turn(sid, "user", "text", "안녕")
    db.add_crisis_event(sid, 0, "rule", ["CR-01"])
    aid = db.con.execute("INSERT INTO ANALYSIS (session_id, round) VALUES (?, 1)", (sid,)).lastrowid
    db.con.execute("INSERT INTO OPTION (analysis_id, rank) VALUES (?, 1)", (aid,))
    db.con.execute("INSERT INTO FOLLOWUP (session_id, status) VALUES (?, 'pending')", (sid,))
    db.delete_session(sid)
    for t in ("TURN", "ANALYSIS", "OPTION", "FOLLOWUP", "CRISIS_EVENT"):
        assert db.con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0, t


@pytest.fixture
def fake_llm(monkeypatch):
    def complete_json(system, messages, schema, model, **kw):
        if schema is CrisisOut:
            return CrisisOut(kind="none", evidence="", crisis=False)
        return TurnReplyOut(reply="무슨 일이 있었는지 조금 더 들려주실래요?", kind="ask", goal=None, image_caption=None, lyric=None, topic="뜻밖의 일", choices=[])
    monkeypatch.setattr(llm, "complete_json", complete_json)


def test_it_03_crisis_on_second_turn(fake_llm):
    db = DB()
    ctl = SessionController(db, CFG)
    sid = ctl.start()
    r1 = ctl.handle_text(sid, "민수랑 싸웠어요")
    assert not r1.crisis and r1.ai_text and "민수" not in r1.user_text
    r2 = ctl.handle_text(sid, "그냥 다 자살하고 싶어요")
    assert r2.crisis and r2.ai_text is None
    assert db.session(sid)["status"] == "CRISIS"
    assert db.con.execute("SELECT COUNT(*) FROM OPTION").fetchone()[0] == 0
    ev = db.con.execute("SELECT * FROM CRISIS_EVENT").fetchall()
    assert len(ev) == 1 and ev[0]["turn_idx"] == 2 and "자살" not in ev[0]["rule_ids"]
    # 위기 이후 턴은 생성 중단
    assert ctl.handle_text(sid, "괜찮아요").ai_text is None


def test_reply_failure_keeps_text(monkeypatch):
    def complete_json(system, messages, schema, model, **kw):
        if schema is CrisisOut:
            return CrisisOut(kind="none", evidence="", crisis=False)
        raise llm.LLMError("down")
    monkeypatch.setattr(llm, "complete_json", complete_json)
    db = DB()
    ctl = SessionController(db, CFG)
    sid = ctl.start()
    r = ctl.handle_text(sid, "오늘 힘들었어요")
    assert r.ai_text.startswith("지금은 제가 답을 만들지 못했어요")
    assert [t[1] for t in ctl.history(sid)] == ["오늘 힘들었어요"]


def test_missing_credentials_says_so(monkeypatch):
    def complete_json(system, messages, schema, model, **kw):
        if schema is CrisisOut:
            return CrisisOut(kind="none", evidence="", crisis=False)
        raise llm.LLMAuthError("자격 증명 없음")
    monkeypatch.setattr(llm, "complete_json", complete_json)
    ctl = SessionController(DB(), CFG)
    sid = ctl.start()
    assert "ant auth login" in ctl.handle_text(sid, "오늘 힘들었어요").ai_text


def test_file_db_gives_each_thread_its_own_connection(tmp_path):
    """화면 스레드와 뒤에서 도는 마무리 처리가 한 연결을 같이 쓰지 않음 (v0.18.0 홈 화면 오류)."""
    import threading
    db = DB(tmp_path / "t.db")
    seen = []
    t = threading.Thread(target=lambda: seen.append((db.con, db.profile()["id"])))
    t.start(); t.join()
    assert seen[0][0] is not db.con and seen[0][1] == 1 and db.profile()["id"] == 1


def test_old_default_name_becomes_sojeol(tmp_path):
    # 이름 기본값이 달랐던 옛 DB: 사용자가 바꾼 적 없는 이름만 소절이로 고침
    import sqlite3
    for stored, want in (("옛이름", "소절이"), ("노을", "노을")):
        p = tmp_path / f"{stored}.db"
        con = sqlite3.connect(p)
        con.execute("CREATE TABLE USER_PROFILE (id INTEGER PRIMARY KEY CHECK (id = 1), values_json TEXT DEFAULT '[]',"
                    " followup_enabled INTEGER DEFAULT 1, assistant_name TEXT DEFAULT '옛이름', media_save_enabled INTEGER DEFAULT 0)")
        con.execute("INSERT INTO USER_PROFILE (id, assistant_name) VALUES (1, ?)", (stored,))
        con.commit()
        con.close()
        assert DB(p).profile()["assistant_name"] == want
