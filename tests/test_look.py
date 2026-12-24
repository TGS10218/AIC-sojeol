"""화면 디자인 (docs/doc_dev/08.DESIGN): 색 대비, 대본 형식, 가사, 그림 끔 조건, 첫 장에서 바로 말하기, 분리 전 화면과 겹치지 않는지."""
import gradio as gr
import pytest

from sojeol import app, config
from sojeol.core.session import _utcnow
from sojeol.safety import guard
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
    ("ink", "paper", 4.5), ("ink", "leaf", 4.5), ("soft", "paper", 4.5), ("soft", "leaf", 4.5), ("jade", "paper", 4.5), ("danger", "paper", 4.5),
    ("cream", "jade", 4.5), ("cream", "danger", 4.5), ("ink", "lamp", 4.5), ("ink", "celadon", 4.5), ("ink", "clay", 4.5),
    ("cream", "night", 4.5), ("dim", "night", 4.5), ("celadon", "night", 4.5), ("edge", "field", 3), ("edge", "paper", 3)])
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


def test_talk_reads_like_a_script():
    """말풍선이 아니라 이름과 말. 지금 소절이의 말만 크게."""
    say = lambda who, text, kind="text": {"speaker": who, "kind": kind, "text": text, "at": None}
    html = widgets.chat_html([say("user", "가"), say("ai", "나"), say("user", "다"), say("ai", "라")], name="노을")
    assert "bub" not in html and html.count("<b>노을</b>") == 2 and html.count("<b>나</b>") == 2
    assert html.count(" now") == 1 and html.index(" now") > html.index(">다<")
    waiting = widgets.chat_html([say("ai", "나"), say("user", "다"), say("ai", "", "typing")])
    assert waiting.count(" now") == 1 and waiting.index(" now") > waiting.index(">다<")  # 답을 쓰는 동안에는 그 줄이 지금 줄


def test_picture_off_conditions(make):
    for mood in (None, "listen"):
        assert "AI 소절이" in render.head_html("소절이", mood)  # AI 표식은 늘 남음
    assert "<small>" not in render.head_html("소절이", None) and "실제 사람이 아니에요" in render.head_html("소절이", about=True)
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
        assert "AI 소절이" in chat[app.head]
        return ("calm" not in app.go("home")[app.studio], "calm" not in chat[app.studio], "class='lyric'" in chat[app.chatbot])
    assert shown() == (True, True, True) and "calm" in app.go("help")[app.studio]  # 위기 안내에서는 늘 뺌
    other = ctl.start()  # 다른 대화의 위기 기록이어도 30일 동안 모두 뺌
    with db.con:
        db.con.execute("INSERT INTO CRISIS_EVENT(session_id, turn_idx, source, rule_ids, created_at) VALUES(?,0,'rule','x',?)",
                       (other, _utcnow().isoformat()))
    assert shown() == (False, False, False)
    assert not {app.head, app.studio} & set(app.go("chat", {}))  # 대화 번호를 안 넘긴 전환이 이름과 그림을 바꾸지 않음
    for name in app.SCREENS:
        assert set(app.go(name)) <= set(app.ALL)


def test_face_changes_with_the_talk(make, monkeypatch):
    """답이 오면 소절이의 얼굴이 그 답의 표정으로 바뀌고, 사용자가 말하는 동안에는 듣는 얼굴. 의존 높음·위기 기록이면 얼굴이 없음."""
    ctl, db, fake = make()
    monkeypatch.setattr(app, "ctl", ctl)
    s = ctl.start()

    def answered(mood):
        fake.mood = mood
        return app.show(app.on_reply(s, "오늘 있었던 일이에요"), s, "chat")[app.studio]
    assert "face-smile" in answered("smile") and "웃는" in answered("smile")
    assert "face-worry" in answered("worry") and "class=\"face" not in answered("listen")  # 원래 그림이 듣는 얼굴
    assert "class=\"face" not in app.on_user("그리고요", s, None)[app.studio]
    with db.con:
        db.con.execute("INSERT INTO CRISIS_EVENT(session_id, turn_idx, source, rule_ids, created_at) VALUES(?,0,'rule','x',?)",
                       (ctl.start(), _utcnow().isoformat()))
    assert "studio calm" in answered("smile") and "class=\"face" not in answered("smile")


def test_every_mood_has_a_face():
    from PIL import Image
    scene = Image.open(look.ASSETS / "scene.webp").size
    for m in render.MOOD_LABEL:
        html = render.studio_html(False, m)
        assert "AI 캐릭터 그림" in html  # 표정이 바뀌어도 AI 표식은 남음
        if m != "listen":
            assert f"face-{m}" in html and f".face-{m} " in look.CSS
            assert Image.open(look.ASSETS / f"face_{m}.webp").size == scene  # 크기가 달라지면 얼굴이 어긋남
    assert "class=\"face" not in render.studio_html(True, "smile")


def test_old_crisis_talk_has_no_picture(make, monkeypatch):
    """30일이 지나 평소로 돌아와도, 위기가 있었던 그 대화를 열면 그림과 가사 장식을 뺌."""
    ctl, db, _ = make()
    monkeypatch.setattr(app, "ctl", ctl)
    s = ctl.start()
    with db.con:
        db.con.execute("INSERT INTO CRISIS_EVENT(session_id, turn_idx, source, rule_ids, created_at) VALUES(?,0,'rule','x','2026-01-01T00:00:00+00:00')", (s,))
    assert "calm" not in app.go("home")[app.studio] and "calm" in app.go("chat", {app.sid: s})[app.studio]


@pytest.fixture
def paper(make, monkeypatch):
    ctl, db, _ = make()
    monkeypatch.setattr(app, "ctl", ctl)
    monkeypatch.setattr(app._bg, "submit", lambda f, *a: None)
    return ctl, db


def test_first_page_starts_a_talk(paper):
    """시작 버튼이 없음: 첫 장에 적으면 그 말로 대화가 열리고, 첫 장에서 건넨 소절이의 말도 대화에 남음."""
    from sojeol.core.models import TurnResult
    ctl, db = paper
    said = TurnResult(crisis=False, user_text="", ai_text="지난번 발표 이야기, 이어서 할까요?", mood="glad")
    out = app.on_user("좋아요", None, said)
    assert out[app.where] == "chat" and out[app.to_send] == "좋아요" and out[app.box] == "" and out[app.greet] is None
    assert [t["text"] for t in db.turns(out[app.sid])] == ["지난번 발표 이야기, 이어서 할까요?"] and "좋아요" in out[app.chatbot]
    assert len(ctl.list_sessions()) == 1
    again = app.on_user("네", out[app.sid], None)
    assert again[app.sid] == out[app.sid] and len(ctl.list_sessions()) == 1


def test_first_page_never_writes_into_an_old_talk(paper):
    ctl, _ = paper
    for name in app.SCREENS:
        out = app.go(name)
        assert out[app.greet] is None and render.FIRST_LINE in out[app.says]
    assert app.go("home")[app.sid] is None and ".sheet:has(.page) .desk {display:none" in look.CSS  # 적던 글은 남기고 자리만 감춤


def test_first_words_come_once_a_day(paper, monkeypatch):
    from sojeol.core.models import TurnResult
    ctl, _ = paper
    monkeypatch.setattr(ctl, "greeting", lambda now=None, again=False: {"text": "발표 이야기, 이어서 할까요?", "mood": "glad"})
    out = app.hello()
    assert "발표 이야기" in out[app.says] and out[app.greet].ai_text and out[app.chip_btns[0]]["visible"]
    assert app.late_home("chat", None).keys() == {app.sid}  # 이미 다른 화면이면 아무것도 바꾸지 않음
    assert app.says not in app.late_home("home", TurnResult(crisis=False, user_text="", ai_text="먼저 건넨 말"))
    assert "발표 이야기" in app.late_home("home", None)[app.says]
    monkeypatch.setattr(ctl, "greeting", lambda now=None, again=False: None)
    assert app.hello()[app.greet] is None and not guard.check(render.FIRST_LINE)


def test_now_tab_returns_to_the_open_talk(paper):
    ctl, db = paper
    s = ctl.start()
    assert app.on_now(None)[app.where] == "home" and app.on_now("지워진-대화")[app.where] == "home"
    assert app.on_now(s)[app.where] == "chat" and app.on_now(s)[app.sid] == s
    ctl.handle_text(s, "다 끝내고 싶어요")
    assert app.on_now(s)[app.where] == "help"  # 위기 대화는 도움 안내부터


def test_names_save_without_a_button(paper, monkeypatch):
    ctl, _ = paper
    told = []
    monkeypatch.setattr(app.gr, "Info", lambda *a, **k: told.append(a[0]))
    monkeypatch.setattr(app.gr, "Warning", lambda *a, **k: told.append(a[0]))
    app.on_name(ctl.assistant_name()), app.on_user_title(ctl.user_title())
    assert not told  # 고치지 않고 칸을 나가면 조용함
    app.on_name("노을"), app.on_user_title("민수님")
    assert ctl.assistant_name() == "노을" and ctl.user_title() == "민수님" and len(told) == 2


def test_nothing_left_of_the_old_screen():
    """분리 전 서비스와 같은 뼈대·문구가 되살아나지 않게 함 (2026-12-24 사용자 지시)."""
    blocks = list(app.demo.blocks.values())
    assert not [b for b in blocks if isinstance(b, (gr.Sidebar, gr.Dropdown)) and b not in (app.retention, app.tag_del, app.dev_file)]
    words = {str(getattr(b, k, "") or "") for b in blocks for k in ("value", "label", "placeholder")}
    old = {"새 대화 하기", "### 대화 목록", "종료", "보내기", "저장", "이야기하기", "이렇게 쓰면 돼요", "## 설정", "설정",
           "무슨 일이 있었는지 적어 주세요", "내림차순", "오름차순"}
    assert not words & old and not [w for w in words if "⌂" in w or "MVP v" in w]
    shown = (render.CSS + look.CSS + " ".join(render.SESSION_COLORS)).upper()
    assert not [c for c in ("#FDE7D9", "#9A3412", "#4F46E5", "#14B8A6", "#F59E0B", "#B91C1C") if c in shown]


def test_app_icon_is_the_night_note():  # 휴대폰 앱 아이콘에 분리 전 홈 버튼 모양이 남아 있었음
    from PIL import Image
    night = tuple(int(look.COLORS["night"][i:i + 2], 16) for i in (1, 3, 5))
    icons = [*look.ASSETS.glob("favicon.png"), *(config.ROOT / "mobile/android/res").glob("mipmap-*/ic_launcher.png")]
    assert len(icons) == 6
    for f in icons:
        im = Image.open(f).convert("RGB")
        px = im.getpixel((im.width // 2, im.height // 12))
        assert all(abs(a - b) < 12 for a, b in zip(px, night)), f


def test_crisis_text_colors():  # Gradio가 글자를 크림색으로 덮어 전화 버튼 글자가 안 보인 적이 있음
    for rule in (".tel a, .tel a * {color:var(--ink) !important}", ".tel a.red, .tel a.red * {color:#fff !important}", ".e01, .e01 * {color:var(--cream) !important}"):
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
