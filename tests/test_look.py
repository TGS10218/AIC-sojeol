"""화면 디자인 (docs/doc_dev/08.DESIGN): 색 대비, 가사 종이, 초상 끔 조건, 브라우저에 대화가 남지 않는지."""
import pytest

from sojeol import app
from sojeol.core.session import _utcnow
from sojeol.ui import look, render, widgets
from test_integration import make  # noqa: F401 (fixture)


def _ratio(a, b):
    def lum(h):
        v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
        return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
    hi, lo = sorted((lum(look.COLORS[a]), lum(look.COLORS[b])), reverse=True)
    return (hi + .05) / (lo + .05)


@pytest.mark.parametrize("fg,bg,least", [
    ("cream", "night", 4.5), ("cream", "room", 4.5), ("cream", "shelf", 4.5), ("dim", "shelf", 4.5), ("cream", "jade", 4.5),
    ("celadon", "night", 4.5), ("lamp-ink", "lamp", 4.5), ("ink", "paper", 4.5), ("cream", "danger", 4.5), ("edge", "room", 3)])
def test_contrast(fg, bg, least):  # WCAG 2.2 1.4.3(글 4.5:1), 1.4.11(입력칸 테두리 3:1)
    assert _ratio(fg, bg) >= least


def _ai(text, **kw):
    return widgets.chat_html([{"speaker": "user", "kind": "text", "text": "a", "at": None},
                              {"speaker": "ai", "kind": "text", "text": text, "at": None}], **kw)


def test_lyric_line_on_paper():
    t = '긴 하루였네요. "길었던 하루 끝에 작은 쉼표 하나"'
    assert "<div class='lyric'>길었던 하루 끝에 작은 쉼표 하나</div>" in _ai(t)
    assert "class='lyric'" not in _ai(t, plain=True) and "작은 쉼표 하나" in _ai(t, plain=True)  # 글은 그대로 남음
    assert "class='lyric'" not in _ai('동료가 "괜찮았다"고 했군요.')  # 문장 가운데 인용은 가사가 아님
    assert "class='lyric'>푸른빛 햇살이 머물던 곳<" in _ai("오늘은 쉼표 없이 달린 하루네요. '푸른빛 햇살이 머물던 곳'")  # Gemma가 쓰는 작은따옴표
    assert "class='lyric'" not in _ai('팀장님께는 이렇게 말해 보세요. "이번 주는 일정이 어려워요"')  # 조언 문장을 꾸미지 않음
    quoted = [{"speaker": "user", "kind": "text", "text": "나는 아무 쓸모가 없는 것 같아", "at": None},
              {"speaker": "ai", "kind": "text", "text": '그 말이 마음에 남아요. "나는 아무 쓸모가 없는 것 같아."', "at": None}]
    assert "class='lyric'" not in widgets.chat_html(quoted)  # 사용자의 힘든 말을 가사로 꾸미지 않음
    assert "<script>" not in _ai('네. "<script>alert(1)</script>"')


def test_portrait_off_conditions(make):
    assert "class=\"por\"" in render.head_html("소절이", "listen")
    assert "class=\"por\"" not in render.head_html("소절이", "listen", portrait=False)
    crisis = render.head_html("소절이", None)
    assert "AI 소절이" in crisis and "por" not in crisis and "<small>" not in crisis  # AI 표식은 늘 남음
    assert "AI 캐릭터" in render.studio_html(False) and "소절이" not in render.studio_html(True)
    ctl, db, _ = make()
    assert not ctl.calm()
    s = ctl.start()
    with db.con:
        db.con.execute("INSERT INTO CRISIS_EVENT(session_id, turn_idx, source, rule_ids, created_at) VALUES(?,0,'rule','x',?)",
                       (s, _utcnow().isoformat()))
    assert ctl.calm()


def test_screens_follow_calm(make, monkeypatch):  # 부품이 아니라 화면 전환(go)을 거친 결과를 봄
    ctl, db, _ = make(reply='긴 하루였네요. "작은 쉼표 하나"')
    monkeypatch.setattr(app, "ctl", ctl)
    s = ctl.start()
    ctl.handle_text(s, "오늘 발표했어요")
    assert "studio calm" in app.studio.value  # 상태를 확인하기 전에는 얼굴을 내지 않음

    def shown():
        chat = app.go("chat", {app.sid: s, app.chatbot: app.chat_view(s)})
        return ("calm" not in app.go("home")[app.studio], "class=\"por\"" in chat[app.head], "class='lyric'" in chat[app.chatbot])
    assert shown() == (True, True, True)
    other = ctl.start()  # 다른 대화의 위기 기록이어도 30일 동안 모두 뺌
    with db.con:
        db.con.execute("INSERT INTO CRISIS_EVENT(session_id, turn_idx, source, rule_ids, created_at) VALUES(?,0,'rule','x',?)",
                       (other, _utcnow().isoformat()))
    assert shown() == (False, False, False)
    assert app.head not in app.go("chat", {})  # 대화 번호를 안 넘긴 전환이 머리를 지우지 않음
    for name in app.SCREENS:
        assert set(app.go(name)) <= set(app.ALL)


def test_crisis_text_colors():  # Gradio가 글자를 크림색으로 덮어 전화 버튼 글자가 안 보인 적이 있음
    for rule in (".tel a, .tel a * {color:var(--ink) !important}", ".tel a.red, .tel a.red * {color:#fff !important}", ".e01 *, .care, .care * {color:#9A3412 !important}"):
        assert rule in render.CSS


def test_no_browser_run_history(monkeypatch):
    seen = {}
    monkeypatch.setattr(app.demo, "launch", lambda **kw: seen.update(kw))
    app.main()
    assert seen["run_history"] is False and "gradio:run-history" in widgets.NAV_JS  # 새로 안 쌓고, 쌓인 것은 지움


def test_send_notes_follow_models():  # 안내 문구가 실제 모델 설정과 같은지
    local, claude = "ollama/gemma4:e4b", "claude-haiku-5-5"
    talk, photo = app.send_notes({"turn_model": local, "crisis_model": claude})
    assert "Claude" in talk and "이 PC 안의 AI" in photo and "Claude" in photo
    assert app.send_notes({"turn_model": local, "crisis_model": local}) == ("", "이 파일은 이 PC 안의 AI가 읽어요.")
    assert "밖으로" in app.send_notes({"model": claude, "turn_model": local, "crisis_model": local})[0]  # 고민 정리만 외부
    assert "밖으로" in app.send_notes({"turn_model": claude})[0]  # crisis_model이 없으면 turn_model을 씀 (session.py와 같게)
    talk, photo = app.send_notes({"turn_model": claude, "crisis_model": claude})
    assert "밖으로" in talk and photo == app.MSG_10
