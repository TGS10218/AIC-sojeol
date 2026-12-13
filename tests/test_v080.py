"""MVP v0.8.0: KST 날짜, 바꾼 이름의 조사, 원문 삭제 뒤 턴 번호, 감정 분포 전체 표시."""
from sojeol.ui import render, widgets
from test_integration import NOW, make, talk  # noqa: F401 (fixture)


def test_topic_list_date_is_kst():
    # UTC 12-11 19:12 = KST 12-12 04:12 (대화 목록이 하루 전 날짜로 보이던 문제)
    html = widgets.topics_html([("s1", "주제", "2026-12-11T19:12:00+00:00", "DONE")], None, 10)
    assert "2026-12-12" in html and "2026-12-11" not in html


def test_josa_follows_final_consonant():
    assert render.josa("소절이") == "소절이가" and render.josa("노을") == "노을이"


def test_result_titles_use_assistant_name(make):
    ctl, _, _ = make()
    out = ctl.end(talk(ctl, 1), NOW).output
    top, rest = render.mindset_html(out, [], {}, "노을")
    assert "노을이 해석한 이번 대화 주제" in top and "노을이 정리한 상황" in rest and "소절이가" not in top + rest


def test_turn_idx_continues_after_purge(make):
    """원문 삭제 뒤 새 말의 번호가 위기 기록 번호와 겹치지 않음 (위기 재검사가 turn_idx로 거름)."""
    ctl, db, _ = make()
    sid = talk(ctl, 1)
    last = max(t["idx"] for t in db.turns(sid))
    db.con.execute("DELETE FROM TURN WHERE session_id = ? AND idx < ?", (sid, last))
    assert db.add_turn(sid, "user", "text", "다시 왔어요") == last + 1
