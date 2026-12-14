"""대화 마무리 처리 (FR-CONV-02~04, FR-SAFE-06, SDD §3-1 S1): 추천 없이 대화만 해도 기억·의존 판정이 돎."""
from datetime import timedelta

from sojeol.core.session import SELF_FIRST_MSG
from sojeol.llm import client as llm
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
