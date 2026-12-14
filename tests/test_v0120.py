"""MVP v0.12.0: 컴패니언 M2 기억 (FR-CMP-02 기억 3층·관련성, FR-CMP-03 기억 화면, Model Spec §9-5)."""
from sojeol.analysis import memory
from test_integration import NOW, make, talk  # noqa: F401 (fixture)

ABOUT_MONEY = "지훈이가 빌려간 돈을 아직도 안 갚아요"


def _done_topic(ctl, facts=()):
    """사실을 뽑는 대화 하나를 끝내고 새 대화를 엶."""
    ctl.end(talk(ctl, 2), NOW)
    return ctl.start()


def test_relevance_ignores_endings_and_keeps_one_letter_nouns():
    assert memory.relevance(ABOUT_MONEY, "친구에게 빌려준 돈 돌려받기") >= 0.15
    assert memory.relevance("오늘 너무 피곤해요", "고양이 두 마리를 키움") == 0
    assert memory.relevance("", "아무 기억") == 0


def test_facts_are_saved_after_result_and_recalled(make):
    ctl, db, fake = make(facts=[("고양이 두 마리를 키움", False), ("고양이 두 마리 키움", False)])
    sid = _done_topic(ctl)
    assert [r[0] for r in db.con.execute("SELECT text FROM MEMORY_FACT")] == ["고양이 두 마리를 키움"]  # 같은 뜻은 한 번만
    assert "고양이 두 마리를 키움" in ctl._reply_extra(sid, "요즘 집에 오면 너무 피곤해요")


def test_sensitive_fact_only_when_user_raises_it(make):
    ctl, db, _ = make(facts=[("불면증 약을 먹고 있음", True)])
    sid = _done_topic(ctl)
    assert "불면증" not in ctl._reply_extra(sid, "팀장이 또 주말에 일을 시켰어요")
    assert "불면증 약을 먹고 있음 (사용자님이 지금 꺼낸 이야기." in ctl._reply_extra(sid, "약 먹는 걸 자꾸 깜빡해요")


def test_unrelated_past_topic_is_not_recalled(make):
    ctl, _, _ = make()
    sid = _done_topic(ctl)
    assert "친구에게 빌려준 돈" not in ctl._reply_extra(sid, "이사할 집을 고르고 있어요")
    assert "친구에게 빌려준 돈" in ctl._reply_extra(sid, ABOUT_MONEY)


def test_forgotten_memory_never_reaches_prompt(make):
    """FR-CMP-03: 지운 기억이 이후 응답에 0건."""
    ctl, db, _ = make(facts=[("회사원이고 팀장과 자주 부딪힘", False)])
    sid = _done_topic(ctl)
    keys = [k for _, k in ctl.memories()]
    assert {k[0] for k in keys} == {"f", "a"}
    assert ctl.forget_all() == 2 and ctl.memories() == []
    extra = ctl._reply_extra(sid, ABOUT_MONEY + " 팀장도 짜증나요")
    assert "팀장과 자주" not in extra and "친구에게 빌려준 돈" not in extra
    assert db.con.execute("SELECT COUNT(*) FROM ANALYSIS").fetchone()[0] == 1  # 대화 주제·분석은 그대로


def test_memory_off_stops_recall_and_extraction(make):
    ctl, db, fake = make(facts=[("고양이 두 마리를 키움", False)])
    ctl.update_settings(memory_enabled=0)
    sid = _done_topic(ctl)
    assert db.con.execute("SELECT COUNT(*) FROM MEMORY_FACT").fetchone()[0] == 0
    # 마무리 처리 모델 호출은 의존 신호(안전) 때문에 하지만, 사실·요약은 저장하지 않음
    done = db.con.execute("SELECT summary, closed_at FROM SESSION WHERE id != ?", (sid,)).fetchone()
    assert done["summary"] == "" and done["closed_at"]
    assert "기억" not in ctl._reply_extra(sid, ABOUT_MONEY)


def test_deleting_topic_deletes_its_facts(make):
    ctl, db, _ = make(facts=[("고양이 두 마리를 키움", False)])
    first = talk(ctl, 2)
    ctl.end(first, NOW)
    ctl.delete(first)
    assert db.con.execute("SELECT COUNT(*) FROM MEMORY_FACT").fetchone()[0] == 0


def test_crisis_topic_is_not_mined_for_facts(make):
    ctl, db, fake = make(facts=[("고양이 두 마리를 키움", False)])
    sid = talk(ctl, 2)
    db.add_crisis_event(sid, 0, "rule", ["R01"], "suicide")  # 도움 안내 뒤 돌아와 끝낸 대화
    db.set_status(sid, "ACTIVE")
    ctl.end(sid, NOW)
    assert db.con.execute("SELECT COUNT(*) FROM MEMORY_FACT").fetchone()[0] == 0


def test_liked_option_is_asked_once_in_next_topic(make):
    ctl, db, _ = make()
    first = talk(ctl, 2)
    aid = ctl.end(first, NOW).output.analysis_id
    ctl.feedback(aid, 1, vote="up")
    assert any(k == f"p:{aid}:1" for _, k in ctl.memories())
    sid = ctl.start()
    assert "오늘 따로 문자 보내기" not in ctl._reply_extra(sid, "오늘은 다른 얘기예요")  # v0.13.0: 처음 만남엔 묻지 않음
    db.set_profile(relationship_stage="familiar")
    assert "오늘 따로 문자 보내기" in ctl._reply_extra(sid, "오늘은 다른 얘기예요")
    assert "오늘 따로 문자 보내기" not in ctl._reply_extra(ctl.start(), "또 다른 얘기예요")  # 한 번만
