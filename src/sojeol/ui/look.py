"""소절이 화면 디자인 (docs/doc_dev/08.DESIGN). 색·글꼴·Gradio 테마와 캐릭터 그림.
색은 확정 캐릭터 그림(밤 작업실)에서 뽑음: 밤 창 = 바탕, 스탠드 불빛 = 누를 것, 악보 종이 = 소절이의 가사, 청자 머그 = 사용자의 말."""
import base64
import inspect
from pathlib import Path

import gradio as gr

ASSETS = Path(__file__).parent / "assets"
FAVICON = str(ASSETS / "favicon.png")  # 음표. 얼굴은 위기 이력·의존 높음일 때 빼야 하는데 탭 아이콘은 바꿀 수 없음

COLORS = {
    "night": "#0F1824", "room": "#172331", "shelf": "#223244", "line": "#3A4E63", "edge": "#71879D",  # 바탕, 판, 올린 판, 구분선, 입력칸 테두리(대비 3:1 이상)
    "cream": "#F3EADB", "dim": "#B3BCC4",  # 글, 보조 글
    "lamp": "#F2BE68", "lamp-hi": "#FFD48A", "lamp-ink": "#291A05",  # 누를 것
    "paper": "#F4EBDA", "paper-line": "#CDBB9C", "ink": "#2B2118",  # 악보 종이 (가사, 작업 노트, 전화 버튼)
    "jade": "#2A5A54", "celadon": "#9CCDBF",  # 사용자의 말, AI 표식·상태
    "danger": "#B3372B",
}
# 글꼴은 이 PC·휴대폰에 있는 것만 씀. 외부 글꼴 서버를 부르면 접속 기록이 밖으로 나감
SANS = ("Pretendard Variable", "Pretendard", "Noto Sans KR", "Apple SD Gothic Neo", "Malgun Gothic", "sans-serif")
SERIF = '"Gowun Batang", "Noto Serif KR", "Nanum Myeongjo", "AppleMyungjo", ' + ", ".join(f'"{f}"' for f in SANS[:-1]) + ", sans-serif"  # 없으면 본문 글꼴. 윈도 바탕체는 큰 글씨가 거칠어 뺌


def _data_uri(name: str) -> str:
    return "data:image/webp;base64," + base64.b64encode((ASSETS / name).read_bytes()).decode()


def theme() -> gr.themes.Base:
    """밤 작업실 한 벌. 밝은 모드와 어두운 모드에 같은 값을 넣어 PC 설정과 상관없이 같은 화면이 나옴."""
    c = COLORS
    v = {
        "body_background_fill": c["night"], "body_text_color": c["cream"], "body_text_color_subdued": c["dim"],
        "background_fill_primary": c["night"], "background_fill_secondary": c["room"],
        "border_color_primary": c["line"], "border_color_accent": c["lamp"], "color_accent_soft": c["shelf"],
        "link_text_color": c["celadon"], "link_text_color_hover": c["cream"], "link_text_color_active": c["celadon"],
        "link_text_color_visited": c["celadon"],
        "block_background_fill": c["room"], "block_border_color": c["line"], "block_info_text_color": c["dim"],
        "block_label_background_fill": c["shelf"], "block_label_text_color": c["dim"], "block_label_border_color": c["line"],
        "block_title_text_color": c["cream"], "panel_background_fill": c["room"], "accordion_text_color": c["cream"],
        "input_background_fill": c["night"], "input_background_fill_focus": c["night"], "input_background_fill_hover": c["night"],
        "input_border_width": "1px", "input_border_color": c["edge"], "input_border_color_focus": c["lamp"], "input_placeholder_color": c["dim"],
        "checkbox_background_color": c["night"], "checkbox_border_color": c["dim"],
        "checkbox_background_color_selected": c["lamp"], "checkbox_border_color_selected": c["lamp"],
        "checkbox_label_background_fill": c["shelf"], "checkbox_label_background_fill_hover": c["line"],
        "checkbox_label_background_fill_selected": c["shelf"], "checkbox_label_text_color": c["cream"],
        "checkbox_label_text_color_selected": c["cream"], "checkbox_label_border_color_selected": c["lamp"],
        "button_primary_background_fill": c["lamp"], "button_primary_background_fill_hover": c["lamp-hi"],
        "button_primary_text_color": c["lamp-ink"], "button_primary_text_color_hover": c["lamp-ink"],
        "button_primary_border_color": c["lamp"],
        "button_secondary_background_fill": c["shelf"], "button_secondary_background_fill_hover": c["line"],
        "button_secondary_text_color": c["cream"], "button_secondary_text_color_hover": c["cream"],
        "button_secondary_border_color": c["line"],
        "button_cancel_background_fill": c["danger"], "button_cancel_text_color": "#FFFFFF", "button_cancel_border_color": c["danger"],
        "button_cancel_background_fill_hover": "#96291F", "button_cancel_text_color_hover": "#FFFFFF", "button_cancel_border_color_hover": c["danger"],
        "code_background_fill": c["shelf"], "loader_color": c["lamp"], "slider_color": c["lamp"],
        "table_even_background_fill": c["room"], "table_odd_background_fill": c["night"], "table_border_color": c["line"],
    }
    dark = inspect.signature(gr.themes.Base.set).parameters
    return gr.themes.Base(primary_hue="amber", neutral_hue="slate", font=SANS, radius_size=gr.themes.sizes.radius_lg).set(
        **v, **{f"{k}_dark": x for k, x in v.items() if f"{k}_dark" in dark}, color_accent=c["lamp"])


# 메뉴가 열려 있으면 본문을 옆으로 비킴. Gradio 계산값은 첫 1~2초 동안 0이라 메뉴가 그림을 덮었음.
# css=는 본문(.contain) 안에만 걸리므로 바깥 틀은 head=로 넣음
HEAD = """<style>@media (min-width: 769px) {
.gradio-container .main.app {max-width:none !important}
.gradio-container .main.app > .wrap:has(.sidebar.open) {padding-left:312px !important; transition:none !important}
}</style>"""

CSS = (":root {color-scheme:dark; " + "".join(f"--{k}:{v}; " for k, v in COLORS.items())
       + f"--serif:{SERIF}; " + "".join(f"--img-{n}:url({_data_uri(n + '.webp')}); " for n in ("scene", "window", "face")) + "}\n")

CSS += """
:focus-visible {outline:3px solid var(--lamp-hi) !important; outline-offset:2px}
.gradio-container h1, .gradio-container h2, .gradio-container h3 {letter-spacing:-.01em; word-break:keep-all}
.gradio-container p, .gradio-container li {word-break:keep-all}

* {scrollbar-width:thin; scrollbar-color:var(--line) transparent}
.block.auto-margin {overflow:visible !important}

/* 홈: 작업실 그림이 아래로 갈수록 밤 바탕에 녹아들고, 오늘의 한 소절 종이가 책상 위에 놓임 */
.home-wrap {max-width:980px; margin:0 auto !important; gap:1rem !important; padding-bottom:2rem}
.studio {position:relative; aspect-ratio:16/9; max-height:46dvh; width:100%; border-radius:20px 20px 0 0; overflow:hidden;
  background:linear-gradient(to bottom, transparent 62%, var(--night) 100%), var(--img-scene) 50% 22%/cover}
.studio.calm {aspect-ratio:21/9; max-height:34dvh; background-image:linear-gradient(to bottom, transparent 55%, var(--night) 100%), var(--img-window)}
.studio .tag {position:absolute; top:.8rem; right:.8rem; padding:.3rem .7rem; border-radius:999px; font-size:.8rem; font-weight:700;
  background:var(--night); color:var(--celadon)}
.paper {background:repeating-linear-gradient(to bottom, transparent 0 9px, var(--paper-line) 9px 10px) 0 .7rem/100% 50px no-repeat var(--paper);
  color:var(--ink); border-radius:6px; padding:4.3rem 1.5rem .9rem; width:min(520px, calc(100% - 2rem)); margin:-5rem auto 0;
  position:relative; box-shadow:0 14px 34px rgba(0,0,0,.45); text-align:center}
.paper p {margin:0; color:var(--ink)} .paper .line {font-family:var(--serif); font-size:1.35rem; line-height:1.6; font-weight:700}
.paper small {display:block; margin-top:.2rem; color:#5E4C36; font-size:.85rem}
.hello {text-align:center} .hello h1 {margin:0 0 .2rem; font-size:1.9rem} .hello p {margin:0; font-size:1.05rem}
.hello .ai-note {margin-top:.4rem; font-size:.85rem; color:var(--dim)}
.home-btn {width:min(320px, 100%) !important; min-height:60px; margin:0 auto !important; border-radius:999px !important;
  font-size:1.2rem !important; font-weight:800 !important; box-shadow:0 0 44px rgba(242,190,104,.28)}
.home-more {max-width:560px; margin:0 auto !important; width:100%}

/* 대화: 머리에 초상·이름·상태, 종료는 조용한 버튼 */
.chat-wrap {max-width:820px; margin:0 auto !important; gap:.7rem !important} .chat-wrap .html-container, .home-wrap .html-container {padding:0 !important}
.chead {align-items:center !important; flex-wrap:nowrap !important; gap:.7rem !important}
.chead > * {flex:0 0 auto !important; min-width:0 !important; width:auto !important}
.chead > :first-child {flex:1 1 auto !important}
.quiet-btn {background:transparent !important; color:var(--cream) !important; border:1px solid var(--line) !important;
  min-height:44px; padding:.3rem 1.1rem !important}
.face {display:flex; align-items:center; gap:.85rem; min-height:48px}
.face h2 {margin:0; font-size:1.2rem; line-height:1.3} .face small {display:block; font-size:.85rem; color:var(--celadon)}
.face .por {position:relative; width:48px; height:48px; flex:none; border-radius:50%; background:var(--img-face) center/cover}
.face svg {width:26px; height:26px; flex:none}
.face .por svg {position:absolute; right:-7px; bottom:-5px; width:24px; height:24px}
.composer {align-items:stretch !important; gap:.5rem !important; flex-wrap:nowrap !important}
.composer > :last-child {flex:0 0 auto !important; min-width:88px !important}
"""
