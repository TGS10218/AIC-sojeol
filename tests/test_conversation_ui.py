"""S4 대화 중심 화면의 컨트롤러 쪽 (IA §3): 고민 정리 결과를 대화 안 말·칩으로, 고른 선택지 기록, 먼저 꺼내기 빈도."""
from datetime import timedelta

import pytest

from sojeol.core.session import REST_CHIP
from test_integration import NOW, make, talk  # noqa: F401 (fixture)


def _sorted(ctl):
    sid = talk(ctl)
    assert ctl.end(sid, NOW).status == "DONE"
    return sid


def test_sort_result_is_chat_reply_with_option_chips_and_no_rank(make):
    ctl, db, _ = make()
    sid = _sorted(ctl)
    r = ctl.sort_reply(sid)
    assert "오늘 따로 문자 보내기" in r.ai_text and "나아 보여요" in r.ai_text and "몫" in r.ai_text  # 판단 + 이유, 고르는 건 사용자
    assert "순위" not in r.ai_text and "점" not in r.ai_text.replace("정리", "")
    assert [c.label for c in r.choices][:3] == ["오늘 따로 문자 보내기", "갚을 날짜 정해 달라고 하기", "모임에서 대놓고 말하기"]
    assert r.choices[-1].label == REST_CHIP
    assert db.turns(sid)[-1]["text"] == r.ai_text  # 대화 기록에 남음


def test_sort_result_withholds_judgment_for_high_dependency(make):
    ctl, db, _ = make()
    sid = _sorted(ctl)
    db.set_profile(dependency_level="high")
    assert "나아 보여요" not in ctl.sort_reply(sid).ai_text


def test_sort_result_keeps_care_and_expert_notices(make):
    """옛 결과 화면의 상담 권유(위험 중간)와 전문가 확인 문구가 대화 안 정리 말에 붙음."""
    from sojeol.core.models import MSG_04, MSG_06
    ctl, db, _ = make()
    sid = _sorted(ctl)
    assert MSG_04 not in ctl.sort_reply(sid).ai_text
    with db.con:
        db.con.execute("UPDATE SESSION SET risk_level = 'mid' WHERE id = ?", (sid,))
        db.con.execute("UPDATE ANALYSIS SET expert_domain = 'money' WHERE session_id = ?", (sid,))
    text = ctl.sort_reply(sid).ai_text
    assert MSG_04 in text and ctl.cfg["contacts"][0]["number"] in text and MSG_06 in text


def test_option_chip_is_recorded_as_chosen(make):
    ctl, db, _ = make()
    sid = _sorted(ctl)
    ctl.handle_text(sid, "오늘 따로 문자 보내기", chip="continue")
    assert [tuple(r) for r in db.con.execute("SELECT rank, vote FROM OPTION_FEEDBACK")] == [(1, "up")]
    ctl.handle_text(sid, "다른 얘기", chip="continue")  # 선택지가 아닌 칩은 기록 안 함
    assert db.con.execute("SELECT COUNT(*) FROM OPTION_FEEDBACK").fetchone()[0] == 1


def test_proactive_off_stops_greeting(make):
    ctl, db, _ = make()
    sid = _sorted(ctl)
    with db.con:
        db.con.execute("INSERT INTO FOLLOWUP (session_id, scheduled_at, status) VALUES (?, ?, 'pending')",
                       (sid, (NOW - timedelta(hours=1)).isoformat()))
    ctl.update_settings(proactive="off")
    assert ctl.greeting(NOW) is None
    ctl.update_settings(proactive="some")
    assert ctl.greeting(NOW)
    with pytest.raises(ValueError):
        ctl.update_settings(proactive="always")
