"""화면 디자인 (docs/doc_dev/08.DESIGN): 색 대비, 대본 형식, 가사, 그림 끔 조건, 첫 장에서 바로 말하기, 분리 전 화면과 겹치지 않는지."""
import importlib.util
import re
from pathlib import Path

import gradio as gr
import numpy as np
import pytest
from PIL import Image, ImageFilter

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
    t = "긴 하루였네요.\n“주머니에 볕이 들어”"  # 코드가 답 끝에 붙인 모양 (structurer.finish)
    assert "긴 하루였네요.<div class='lyric'>주머니에 볕이 들어</div>" in _ai(t)
    assert "class='lyric'" not in _ai(t, plain=True) and "주머니에 볕이 들어" in _ai(t, plain=True)  # 글은 그대로 남음
    assert "class='lyric'" not in _ai('팀장님께는 이렇게 말해 보세요. "이번 주는 일정이 어려워요"')  # 모델이 쓴 인용은 꾸미지 않음
    assert "<script>" not in _ai("네.\n“<script>alert(1)</script>”")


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
    ctl, db, _ = make(reply="긴 하루였네요.\n“작은 쉼표 하나”")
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
    assert "face-smile_" in answered("smile") and "웃는" in answered("smile")
    assert "face-worry_" in answered("worry") and "듣는" in answered("listen")
    assert len({answered("smile") for _ in range(4)}) == 4  # 웃을 때마다 같은 얼굴이 아님
    assert "class=\"face" not in app.on_user("그리고요", s, None)[app.studio]
    # 말을 보내는 순간 웃던 얼굴이 뚝 끊기지 않고 서서히 풀림. 화면에서 온 값이라 아는 표정만 받음
    sent = app.on_user("그리고요", s, None, answered("smile"))[app.studio]
    assert re.search(r'face-smile_\d gone', sent) and "웃는" not in sent
    assert "class=\"face" not in app.on_user("그리고요", s, None, '<i class="face face-x onload">')[app.studio]
    with db.con:
        db.con.execute("INSERT INTO CRISIS_EVENT(session_id, turn_idx, source, rule_ids, created_at) VALUES(?,0,'rule','x',?)",
                       (ctl.start(), _utcnow().isoformat()))
    assert "studio calm" in answered("smile") and "class=\"face" not in answered("smile")
    assert "class=\"face" not in app.on_user("그리고요", s, None, sent.replace(" gone", ""))[app.studio]


def test_faces_still_fade_when_motion_is_reduced():
    """움직임 줄이기 설정이어도 표정은 뚝 바뀌지 않음: 자리가 움직이지 않고 옅어지기만 하는 효과라 남겨 둠."""
    still = re.findall(r"@media \(prefers-reduced-motion:reduce\) \{([^}]*)\}", look.CSS)
    assert still and not any(".face" in rule for rule in still)
    assert "transform" not in "".join(re.findall(r"@keyframes face[^{]*\{.*", look.CSS))


def test_every_mood_has_a_face():
    from PIL import Image
    scene = Image.open(look.ASSETS / "scene.webp").size
    assert set(render.FACE) == set(render.MOOD_LABEL)
    for face in (f"{m}_{i}" for m in render.MOOD_LABEL for i in range(1, 9)):
        html = render.studio_html(False, face)
        assert "AI 캐릭터 그림" in html and "얼굴" in html  # 표정이 바뀌어도 AI 표식은 남음
        if face == "listen_1":
            assert "class=\"face" not in html  # 원래 그림이 듣는 얼굴
            continue
        assert f"face-{face}\"" in html and f".face-{face} " in look.CSS
        assert Image.open(look.ASSETS / f"face_{face}.webp").size == scene  # 크기가 달라지면 얼굴이 어긋남
    assert "class=\"face" not in render.studio_html(True, "smile_1")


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


def _face_tool():
    spec = importlib.util.spec_from_file_location("face_moods", Path(__file__).parents[1] / "docs/tools/face_moods.py")
    fm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fm)
    return fm


def test_smiling_lifts_the_cheeks_and_face_outline_with_the_mouth_corners():
    fm = _face_tool()

    def lift(mood, x, y):  # 원래 (x, y)에 있던 살이 옮겨 간 자리: 위로, 바깥(왼쪽)으로 몇 픽셀
        gx, gy = np.meshgrid(np.arange(x - 8, x + 8, .1), np.arange(y - 8, y + 8, .1))
        px, py = fm.muscles(gx, gy, mood)
        i = np.unravel_index(np.hypot(px - x, py - y).argmin(), px.shape)
        return y - gy[i], x - gx[i]

    for mood in fm.MOODS["smile"] + fm.MOODS["glad"]:
        corner = lift(mood, 645, 304.6)[0]
        assert corner >= 2.7, mood  # 입꼬리. 위로 한계는 아래 온화한 미소 테스트에서 잼
        assert lift(mood, 633, 296)[0] >= corner * .45, mood  # 입꼬리 옆 볼의 윤곽
        assert lift(mood, 628, 278)[1] >= .3, mood  # 밀려 올라온 살로 광대 쪽 윤곽이 도톰해짐


def test_smiling_mouth_is_a_gentle_even_curve():
    """썩은 미소로 보인 원인 (2026-12-24): 입꼬리만 잡아당겨 입이 원래보다 세 배 넘게 휘고 V자에 가깝게 꺾임."""
    fm = _face_tool()
    x0, y0 = np.array(fm.LIP, float).T
    for mood in fm.MOODS["smile"] + fm.MOODS["glad"]:
        gx, gy = np.meshgrid(np.arange(630, 702, .25), np.arange(290, 325, .25))
        px, py = fm.muscles(gx, gy, mood)
        at = lambda x: np.unravel_index(np.hypot(px - x, py - np.interp(x, x0, y0)).argmin(), px.shape)
        ends, mids = [at(644), at(662), at(688)], [at(653), at(675)]  # 입꼬리, 입 가운데, 그 중간
        (lx, cx, rx), (ly, cy, ry) = zip(*((gx[i], gy[i]) for i in ends))
        t = np.tan(np.deg2rad(7.5))  # 눈과 입이 기운 각도
        drop = lambda x, y: (y - cy) - (x - cx) * t  # 입 가운데보다 얼마나 올라왔는지 (위가 -)
        left, right = -drop(lx, ly), -drop(rx, ry)
        assert 3.5 <= left <= 7 and 3.5 <= right <= 7, (left, right, mood)  # 옅지도 과하지도 않음
        assert abs(left - right) <= 1, (left, right, mood)  # 양쪽이 같은 높이
        for i, end in zip(mids, (left, right)):  # 입꼬리와 가운데의 중간 지점이 얼마나 올라왔는지: 원래 입과 둥근 곡선은 .2 안팎, V자는 .5, v0.22.3은 .39까지
            assert -drop(gx[i], gy[i]) <= end * .3, (i, mood)


def test_smiling_never_makes_the_lips_thicker_than_the_original():
    fm = _face_tool()

    def lips(mood):  # 입 폭의 20~80% 자리마다 윗입술, 아랫입술의 세로 두께
        xs = np.arange(636, 700, .5)
        x, y = np.meshgrid(xs, np.arange(290, 335, .1))
        px, py = fm.muscles(x, y, mood)
        if mood.get(12):
            py = fm.thin(px, py, mood[12])
        line, top, bot = (np.interp(px, *np.array(c).T) for c in (fm.LIP, fm.LIP_TOP, fm.LIP_BOTTOM))
        on = (px > 644) & (px < 688)
        up, low = (on & (py >= top) & (py < line)).sum(0) * .1, (on & (py >= line) & (py < bot)).sum(0) * .1
        mouth = xs[up + low > .3]
        at = mouth[0] + np.ptp(mouth) * np.linspace(.2, .8, 5)
        return np.interp(at, xs, up), np.interp(at, xs, low)

    up0, low0 = lips({})
    for mood in fm.MOODS["smile"] + fm.MOODS["glad"]:
        up, low = lips(mood)
        assert (up < up0).all() and (low < low0 * 1.05).all(), mood


def test_smiling_faces_have_no_nasolabial_folds():
    src = Image.open(Path(__file__).parents[1] / "docs/ref/cha/watermarked_img_6480325412283773695.png").convert("RGB")
    for face in [f for f in render.FACES if f.startswith(("smile", "glad"))]:
        im = src.copy()
        layer = Image.open(look.ASSETS / f"face_{face}.webp")
        im.paste(layer, mask=layer)
        g = np.asarray(im.convert("L").filter(ImageFilter.GaussianBlur(1)), float)
        for x0, x1, y0, y1, most in ((690, 716, 290, 302, 1), (631, 641, 286, 295, 2)):  # 오른쪽 볼, 왼쪽 볼. 올라간 입꼬리가 들어오지 않는 높이까지만 잼
            v = g[y0:y1, x0:x1]  # 줄마다 양옆보다 가장 어두운 골의 깊이
            left, right = np.maximum.accumulate(v, 1), np.maximum.accumulate(v[:, ::-1], 1)[:, ::-1]
            assert (np.minimum(left, right) - v).max(1).mean() <= most, face
