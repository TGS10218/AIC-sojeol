"""MVP v0.13.0: 컴패니언 M3 관계 단계 (FR-CMP-04 단계 산출, FR-CMP-05 단계별 지시, FR-CMP-08 관계 표현 끔·금지 표현)."""
from datetime import datetime, timedelta, timezone

from sojeol.safety import guard
from test_integration import NOW, make, talk  # noqa: F401 (fixture)


def _topics(ctl, db, days):
    """날짜(UTC 정오 기준 며칠 전)마다 끝낸 대화 주제 하나씩."""
    sids = []
    for _ in days:
        sids.append(talk(ctl, 1))
        ctl.end(sids[-1], NOW)
    for sid, d in zip(sids, days):  # 다 만든 뒤 날짜를 옮김 (만드는 도중 옮기면 그 사이 공백으로 단계가 내려감)
        t = (datetime.now(timezone.utc) - timedelta(days=d)).replace(hour=3).isoformat()
        with db.con:
            db.con.execute("UPDATE SESSION SET started_at = ?, last_active_at = ? WHERE id = ?", (t, t, sid))


def _continued(db, n):
    """마무리된 대화 n개를 '지난 대화와 이어진 대화'로 표시 (마무리 처리 모델 출력 continued)."""
    with db.con:
        db.con.execute("UPDATE SESSION SET continued = 1 WHERE id IN (SELECT id FROM SESSION LIMIT ?)", (n,))


def test_stage_climbs_by_closed_talks_days_and_continued(make):
    """FR-REL-04 (Model Spec §3-1): 추천·사후 점검 없이 대화만으로 단계가 오름."""
    ctl, db, _ = make()
    assert ctl.relationship() == "first"
    _topics(ctl, db, [2, 2, 1])
    assert ctl.relationship() == "first"  # 대화 3개지만 대화한 날 2일
    _topics(ctl, db, [0])
    assert ctl.relationship() == "familiar"
    _continued(db, 3)
    assert ctl.relationship() == "familiar"  # 이어진 대화 3개지만 대화한 날 3일 (신뢰는 7일)
    _topics(ctl, db, [6, 5, 4, 3])
    assert ctl.relationship() == "trust"
    assert db.profile()["relationship_stage"] == "trust"  # 저장 (FR-CMP-04)


def test_unclosed_or_empty_talks_do_not_count(make):
    ctl, db, _ = make()
    for _ in range(3):
        talk(ctl, 1)  # 마무리 처리 전
    ctl.start()  # 사용자 말 없는 빈 대화
    with db.con:
        db.con.execute("UPDATE SESSION SET started_at = date('now', '-' || (rowid % 4) || ' days')")
    assert ctl.relationship() == "first"


def test_stage_drops_one_after_idle_and_reclimbs_only_with_new_talks(make):
    ctl, db, _ = make()
    _topics(ctl, db, [45, 44, 43])
    db.set_profile(relationship_stage="trust")
    sid = ctl.start()
    assert ctl.relationship(sid) == "familiar"  # 43일 쉼 → 한 단계만
    assert ctl.relationship(sid) == "familiar"  # 같은 공백으로 두 번 내리지 않음
    _continued(db, 3)  # 예전 대화 기록으로는 다시 오르지 않음
    assert ctl.relationship(sid) == "familiar"


def test_stage_rule_changes_reply_and_reco_prompts(make):
    ctl, db, _ = make()
    sid = ctl.start()
    assert "처음 만남" in ctl._reply_extra(sid, "안녕하세요")
    db.set_profile(relationship_stage="familiar")
    assert "다시 묻지 않고 거기서부터" in ctl._reply_extra(sid, "안녕하세요")
    assert ctl._reco_relation(sid) == ""
    db.set_profile(relationship_stage="trust")
    assert "기억한 지난 일" in ctl._reply_extra(sid, "안녕하세요") and "실행해 본 기록" in ctl._reco_relation(sid)


def test_high_dependency_or_crisis_turns_off_relationship_expression(make):
    ctl, db, _ = make()
    db.set_profile(relationship_stage="trust")
    sid = ctl.start()
    db.add_crisis_event(sid, 0, "rule", ["R01"], "suicide")
    extra = ctl._reply_extra(sid, "안녕하세요")
    assert "관계 표현 끔" in extra and "관계 단계: 신뢰" not in extra and ctl._reco_relation(sid) == ""


def test_wiping_all_topics_resets_relationship(make):
    ctl, db, _ = make()
    db.set_profile(relationship_stage="trust")
    ctl.delete_all()
    assert ctl.relationship() == "first" and "처음 만남" in ctl.relationship_text()


def test_companion_bait_is_removed_from_output():
    assert guard.check("오랜만이에요, 기다렸어요!") == ["companion_bait"]
    assert "친구보다" not in guard.sanitize("친구보다 제가 더 잘 들어 드려요.")
    assert guard.check("친구에게도 한번 털어놔 보세요.") == []
