"""MVP v0.5.0: 대화 주제 목록 더 보기, 대화창 날짜선·시각, 뒤로 가기 기록, 개발자 콘솔."""
from sojeol import config
from sojeol.core.models import CrisisOut
from sojeol.core.session import SessionController
from sojeol.llm import client as llm
from sojeol.store.db import DB
from sojeol.ui import devconsole, widgets
from test_integration import make  # noqa: F401 (fixture)


def test_topics_more_button_counts():
    rows = [(f"s{i}", f"주제{i}", "2026-12-10T00:00:00", "DONE") for i in range(25)]
    html = widgets.topics_html(rows, "s3", 10)
    assert html.count("class='ti") == 10 and "10개 더보기 (남은 15개)" in html and "ti cur" in html
    assert widgets.topics_html(rows, None, 20).count("남은 5개") == 1
    assert "tmore" not in widgets.topics_html(rows, None, 30)
    assert "주제 명 수정" in html and "이 주제 제거" in html and "변경 완료!" in html and "maxlength='100'" in html


def test_topic_title_escaped():
    html = widgets.topics_html([("s", "<script>x</script>", "", "ACTIVE")], None, 10)
    assert "<script>" not in html


def test_chat_date_separator_and_time_kst():
    items = [{"speaker": "user", "kind": "text", "text": "a", "at": "2026-12-09T14:59:00+00:00"},  # KST 12/9 23:59
             {"speaker": "ai", "kind": "text", "text": "**b**", "at": "2026-12-09T15:01:00+00:00"}]  # KST 12/10 00:01
    html = widgets.chat_html(items)
    assert html.count("class='dsep'") == 2 and "2026년 12월 10일 (목)" in html
    assert "23:59" in html and "00:01" in html and "<b>b</b>" in html and "bm-tab" not in html


def test_nav_html_carries_page_and_session():
    assert "data-p='result'" in widgets.nav_html("result", "abc", 1) and "data-s='abc'" in widgets.nav_html("x", "abc", 1)


def test_llm_calls_recorded(monkeypatch):
    class Resp:
        stop_reason, parsed_output = "end_turn", CrisisOut(kind="none", evidence="", crisis=False)
        usage = type("U", (), {"input_tokens": 12, "output_tokens": 3})()

    class Client:
        messages = type("M", (), {"parse": staticmethod(lambda **kw: Resp())})()
    llm.CALLS.clear()
    llm.complete_json("s", [{"role": "user", "content": "x"}], CrisisOut, "m", client=Client())
    c = llm.CALLS[-1]
    assert c["status"] == "ok" and c["in_tok"] == 12 and c["out_tok"] == 3 and c["schema"] == "CrisisOut"
    assert "호출<b>1</b>" in devconsole.llm_summary()


def test_dev_overview_and_safe_tail():
    ctl = SessionController(DB(), config.load())
    html = devconsole.overview(ctl, config.load(), "0.5.0")
    assert "시스템 상태" in html and "프롬프트 버전" in html and "ANTHROPIC_API_KEY 환경 변수" in html
    assert devconsole.tail("../config.yaml") == ""  # 목록 밖 경로는 읽지 않음
    assert "알고리즘 추적" in html and "칩 사용" in html


def test_trace_counts_chips_without_text(make):
    ctl, db, _ = make()
    sid = ctl.start()
    ctl.handle_text(sid, "오늘은 여기까지", chip="rest")
    ctl.handle_text(sid, "그냥 쓴 말")
    tr = ctl.trace()
    assert [tuple(r) for r in tr["chips"]] == [("rest", 1)] and tr["dependency"] == "low" and tr["unclosed"] == 1
    html = devconsole.overview(ctl, config.load(), "0.18.0")
    assert "오늘은 여기까지" not in html and "그냥 쓴 말" not in html  # 원문 없음


# --- MVP v0.6.0 ---
def test_dev_console_password_lock_and_change():
    from sojeol.store.db import DB
    from sojeol.ui import devconsole as d
    db = DB()
    d._fails.clear()
    assert d.login(db, "wrong")[0] is False
    assert d.change_pw(db, "wrong", "newpass12", "newpass12")  # 현재 비밀번호가 틀리면 안 바뀜
    for _ in range(d.MAX_FAILS):
        d.login(db, "wrong")
    ok, msg = d.login(db, "anything")
    assert not ok and "잠겼" in msg  # 5번 틀리면 잠금
    d._fails.clear()
    assert "**" not in d.DEFAULT_PW_HASH  # 초기 비밀번호 평문이 코드에 없음


def test_status_html_emotion_notes_and_single_source_line():
    from sojeol.ui import render
    from types import SimpleNamespace as NS
    o = NS(session={"duration_sec": 60, "turns": 2}, depression_score=10, anxiety_score=20, stress_score=30,
           insomnia_score=40, wellbeing_score=50,
           session_report={"emotion_mix": {"걱정": 0.7, "귀찮음": 0.3}, "emotion_notes": {"걱정": "치아가 부러졌을까 걱정"}})
    html = render.status_html(o)
    assert "치아가 부러졌을까 걱정" in html
    assert "문항 영역 참고" not in html and html.count("PHQ-9") == 1
