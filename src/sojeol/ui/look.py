"""소절이 화면 디자인 (docs/doc_dev/08.DESIGN). 색·글꼴·Gradio 테마·배치와 캐릭터 그림.
화면은 밤 작업실 그림 위에 놓인 악보 노트 한 권: 그림 = 소절이가 있는 곳, 종이 = 적고 읽는 곳, 색인표 = 옮겨 다니는 곳."""
import base64
import inspect
from pathlib import Path

import gradio as gr

from sojeol.ui.render import FACES

ASSETS = Path(__file__).parent / "assets"
FAVICON = str(ASSETS / "favicon.png")  # 음표. 얼굴은 위기 이력·의존 높음일 때 빼야 하는데 탭 아이콘은 바꿀 수 없음

COLORS = {
    "night": "#0F1824", "cream": "#F3EADB", "dim": "#B3BCC4",  # 그림 둘레와 도움 화면의 바탕, 글, 보조 글
    "paper": "#F4EBDA", "leaf": "#E9DDC6", "field": "#FBF6EC", "rule": "#CDBB9C",  # 종이, 겹친 장, 적는 칸, 줄
    "ink": "#2B2118", "soft": "#5E4C36", "edge": "#8A7455",  # 글, 보조 글, 칸 테두리(대비 3:1 이상)
    "jade": "#1F5049", "jade-hi": "#2C6A60", "celadon": "#A9D3C6",  # 청자 머그: 사용자의 말과 누를 것
    "lamp": "#F2BE68", "clay": "#E3A789",  # 스탠드 불빛, 기타: 색인표
    "danger": "#A8321F",
}
# 글꼴은 이 PC·휴대폰에 있는 것만 씀. 외부 글꼴 서버를 부르면 접속 기록이 밖으로 나감
SANS = ("Pretendard Variable", "Pretendard", "Noto Sans KR", "Apple SD Gothic Neo", "Malgun Gothic", "sans-serif")
SERIF = '"Gowun Batang", "Noto Serif KR", "Nanum Myeongjo", "AppleMyungjo", ' + ", ".join(f'"{f}"' for f in SANS[:-1]) + ", sans-serif"  # 없으면 본문 글꼴. 윈도 바탕체는 큰 글씨가 거칠어 뺌


def _data_uri(name: str) -> str:
    return "data:image/webp;base64," + base64.b64encode((ASSETS / name).read_bytes()).decode()


def theme() -> gr.themes.Base:
    """종이 한 벌. 밝은 모드와 어두운 모드에 같은 값을 넣어 PC 설정과 상관없이 같은 화면이 나옴."""
    c = COLORS
    v = {
        "body_background_fill": c["night"], "body_text_color": c["ink"], "body_text_color_subdued": c["soft"],
        "background_fill_primary": c["paper"], "background_fill_secondary": c["leaf"],
        "border_color_primary": c["rule"], "border_color_accent": c["jade"], "color_accent_soft": c["leaf"],
        "link_text_color": c["jade"], "link_text_color_hover": c["ink"], "link_text_color_active": c["jade"], "link_text_color_visited": c["jade"],
        "block_background_fill": "transparent", "block_border_width": "0px", "block_shadow": "none", "block_info_text_color": c["soft"],
        "block_label_background_fill": c["leaf"], "block_label_text_color": c["soft"], "block_label_border_color": c["rule"],
        "block_title_text_color": c["ink"], "block_title_text_weight": "700", "panel_background_fill": "transparent", "accordion_text_color": c["ink"],
        "input_background_fill": c["field"], "input_background_fill_focus": c["field"], "input_background_fill_hover": c["field"],
        "input_border_width": "1px", "input_border_color": c["edge"], "input_border_color_focus": c["jade"], "input_placeholder_color": c["soft"],
        "checkbox_background_color": c["field"], "checkbox_border_color": c["edge"],
        "checkbox_background_color_selected": c["jade"], "checkbox_border_color_selected": c["jade"],
        "checkbox_label_background_fill": "transparent", "checkbox_label_background_fill_hover": c["leaf"],
        "checkbox_label_background_fill_selected": c["leaf"], "checkbox_label_text_color": c["ink"], "checkbox_label_text_color_selected": c["ink"],
        "checkbox_label_border_color": c["rule"], "checkbox_label_border_color_selected": c["jade"],
        "button_primary_background_fill": c["jade"], "button_primary_background_fill_hover": c["jade-hi"],
        "button_primary_text_color": c["cream"], "button_primary_text_color_hover": c["cream"], "button_primary_border_color": c["jade"],
        "button_secondary_background_fill": "transparent", "button_secondary_background_fill_hover": c["leaf"],
        "button_secondary_text_color": c["ink"], "button_secondary_text_color_hover": c["ink"], "button_secondary_border_color": c["edge"],
        "button_cancel_background_fill": c["danger"], "button_cancel_text_color": c["cream"], "button_cancel_border_color": c["danger"],
        "button_cancel_background_fill_hover": "#8A2818", "button_cancel_text_color_hover": c["cream"], "button_cancel_border_color_hover": c["danger"],
        "code_background_fill": c["leaf"], "loader_color": c["jade"], "slider_color": c["jade"],
        "table_even_background_fill": c["paper"], "table_odd_background_fill": c["field"], "table_border_color": c["rule"],
    }
    dark = inspect.signature(gr.themes.Base.set).parameters
    return gr.themes.Base(primary_hue="teal", neutral_hue="stone", font=SANS, radius_size=gr.themes.sizes.radius_sm).set(
        **v, **{f"{k}_dark": x for k, x in v.items() if f"{k}_dark" in dark}, color_accent=c["jade"])


# css=는 본문(.contain) 안에만 걸리므로 바깥 틀은 head=로 넣음
HEAD = """<style>
html, body, gradio-app {background:#0F1824 !important}
.gradio-container .main.app {max-width:none !important; padding:0 !important}
/* 알림: 그림 위에 놓는 쪽지. Gradio 기본은 색인표를 가리고 영어 제목이 붙음 */
.toast-wrap {left:32px !important; right:auto !important; top:72px !important; width:min(380px, calc(100vw - 24px)) !important; align-items:start !important}
.toast-body {background:#F4EBDA !important; border:0 !important; border-radius:4px !important} .toast-body.warning, .toast-body.error {background:#F2BE68 !important}
.toast-icon, .toast-title {display:none !important} .toast-header {position:absolute; top:.35rem; right:.3rem; padding:0 !important}
.toast-message-text {padding:.35rem 2.2rem .35rem .4rem; color:#2B2118 !important; word-break:keep-all !important}
@media (max-width:900px), (max-aspect-ratio:11/10) {.toast-wrap {left:12px !important; top:12px !important}}
</style>"""

CSS = (":root {color-scheme:light; " + "".join(f"--{k}:{v}; " for k, v in COLORS.items())
       + f"--serif:{SERIF}; " + "".join(f"--img-{n}:url({_data_uri(n + '.webp')}); " for n in ("scene", "desk", *(f"face_{f}" for f in FACES)))
       + "--side:clamp(430px, 43vw, 660px); --strip:32dvh}\n")

CSS += """
:focus-visible {outline:3px solid var(--jade) !important; outline-offset:2px}
h1, h2, h3, p, li {word-break:keep-all; overflow-wrap:anywhere}
* {scrollbar-width:thin; scrollbar-color:var(--rule) transparent}
.block.auto-margin {overflow:visible !important}
.sheet .html-container {padding:0 !important}
.room .pending, .sheet .pending {opacity:1 !important}  /* 기다리는 동안 글자를 흐리게 하지 않음 */
.sheet .form, .sheet .gr-group, .sheet .gr-group > .styler {background:none !important; border:0 !important; box-shadow:none !important; gap:1rem !important; overflow:visible !important}
.sheet .block.padded:not(.gr-accordion) {padding:0 !important}
.sheet button.stop {background:none; color:var(--danger)} .sheet button.stop:hover {background:var(--leaf); color:var(--danger)}
.sheet .card button.stop, .desk > button.stop {background:var(--danger); color:var(--cream)}
.sheet button.sm {min-height:44px; font-size:.95rem}

/* 방: 그림이 화면 전체를 채우고, 왼쪽 아래에 이름과 상태 */
.room {position:fixed !important; inset:0; z-index:0; gap:0 !important}
.studio {--at:100% 30%; --fit:cover; --edge:16%; position:fixed; inset:0 9vw 0 0; background:var(--img-scene) var(--at)/var(--fit)}
.studio.calm {--at:30% 40%; --edge:30%; right:calc(var(--side) + 40px); background-image:var(--img-desk)}
.studio::after {content:""; position:absolute; inset:0; background:linear-gradient(to left, var(--night), rgba(15,24,36,0) var(--edge)), linear-gradient(to top, rgba(15,24,36,.92), rgba(15,24,36,0) 34%)}
/* 표정: 작업실 그림과 크기·자리가 같은 투명 그림을 겹침. 살짝 스며들듯 바뀜 */
.studio .face {position:absolute; inset:0; background-position:var(--at); background-size:var(--fit); background-repeat:no-repeat; animation:face .7s ease-in-out}
.studio .gone {opacity:0; animation-name:face-gone}
.wrap.default.full:not(:has(.error, .validation-error)) {display:none !important}  /* Gradio의 영어 진행 표시("processing | 1.0s")가 글자 위에 겹침. 기다림은 앱이 우리말로 알림 */
@keyframes face {from {opacity:0}}
@keyframes face-gone {from {opacity:1}}
.studio .tag {position:absolute; z-index:1; top:28px; left:32px; padding:.25rem .6rem; border-radius:3px; font-size:.8rem; font-weight:700; background:var(--night); color:var(--celadon)}
.sign {position:fixed; left:32px; bottom:30px; max-width:calc(100vw - var(--side) - 150px)}
.sign, .sign * {color:var(--cream) !important}
.sign h2 {margin:0; font-size:2.5rem; line-height:1.15; font-weight:800; letter-spacing:-.02em}
.sign p, .sign small {display:flex; align-items:center; gap:.5rem; margin:.45rem 0 0; font-size:1rem; line-height:1.5}
.sign small {color:var(--celadon) !important} .sign svg {width:28px; height:28px; flex:none}

/* 노트: 겹친 종이와 안쪽 접힌 자리 */
.sheet {position:fixed !important; z-index:2; top:26px; bottom:30px; right:74px; width:var(--side) !important; max-width:none !important;
  flex-wrap:nowrap !important; gap:0 !important; color:var(--ink); border-radius:2px 10px 10px 2px;
  background:linear-gradient(to right, rgba(94,76,54,.28), rgba(94,76,54,0) 26px), var(--paper);
  box-shadow:4px 4px 0 var(--leaf), 5px 5px 0 var(--rule), 9px 9px 0 var(--leaf), 10px 10px 0 var(--rule), 0 24px 60px 8px rgba(5,10,18,.6)}
.sheet:has(.wide) {width:min(1120px, calc(100vw - 110px)) !important} .room:has(~ .sheet .wide) :is(.sign, .tag) {display:none}
.page .row.unequal-height {align-items:flex-end}  /* 이름표 길이가 달라도 칸과 단추의 아래쪽을 맞춤 */
.page {flex:1 1 auto !important; min-height:0; overflow-y:auto; flex-wrap:nowrap !important; gap:1rem !important; padding:38px 40px 34px 46px}
.page > * {flex-shrink:0} .page > .link {align-self:flex-start}
.page h2 {margin:0; font-size:1.7rem; font-weight:800; letter-spacing:-.02em} .page h3 {margin:1rem 0 0; font-size:1.1rem; font-weight:800}
.first, .talk, .page {animation:turn .24s cubic-bezier(.2,.7,.3,1)}
@keyframes turn {from {opacity:0; transform:translateX(14px)}}

/* 색인표 */
.tabs {position:absolute !important; left:100%; top:44px; width:48px !important; min-width:0 !important; flex-direction:column !important; flex-wrap:nowrap !important; gap:8px !important}
.tabs button {writing-mode:vertical-rl; flex:none !important; width:44px !important; min-width:0 !important; height:auto; min-height:124px; padding:.7rem 0 !important;
  border:0 !important; border-radius:0 7px 7px 0 !important; font-size:.95rem !important; font-weight:700 !important; letter-spacing:.04em; color:var(--ink) !important;
  background:var(--tab) !important; box-shadow:3px 4px 10px rgba(5,10,18,.35) !important}
#tab-now {--tab:var(--lamp)} #tab-log {--tab:var(--celadon)} #tab-us {--tab:var(--clay)}
.tabs button {transition:none !important}
.tabs button[aria-current=page] {width:52px !important; background:var(--paper) !important; font-weight:800 !important}
.tabs button:hover {width:52px !important}
.tabs button:focus-visible {outline-color:var(--ink) !important; outline-offset:-5px}  /* 밤 바탕에 묻히지 않게 색인표 안쪽에 어두운 색으로 */

/* 첫 장: 소절이의 한마디 바로 아래에 적음 */
.first {flex:none !important; gap:0 !important; padding:clamp(40px, 11vh, 110px) 40px 26px 46px}
.day {margin:0; font-size:.95rem; font-weight:700; color:var(--jade)}
h1.says {margin:.7rem 0 0; font-size:clamp(1.6rem, 2.5vw, 2.15rem); line-height:1.42; font-weight:800; letter-spacing:-.025em; text-wrap:balance}
h1.says.long {font-size:1.3rem; line-height:1.6; letter-spacing:-.01em}
.low {flex:1 1 auto !important; min-height:0; overflow-y:auto; flex-wrap:nowrap !important; gap:1rem !important; padding:0 40px 28px 46px}
.low::before {content:''; flex:1 0 0}  /* 아래로 붙임. flex-end는 넘칠 때 윗부분이 가려짐 */
.low > * {flex-shrink:0} .low .fine {margin:0; font-size:.85rem; line-height:1.6; color:var(--soft)}
.staff {padding-top:44px; background:repeating-linear-gradient(to bottom, var(--edge) 0 1px, transparent 1px 8px) 0 4px/100% 33px no-repeat}
.tune p {margin:0; font-family:var(--serif); font-size:1.3rem; font-weight:700; line-height:1.55} .tune small {font-size:.85rem; color:var(--soft)}

/* 적는 자리: 상자 없이 밑줄 하나 */
.desk {flex:none !important; max-height:64%; overflow-y:auto; flex-wrap:nowrap !important; gap:.7rem !important; padding:6px 40px 18px 46px}
.desk > * {flex-shrink:0} .sheet:has(.page) .desk {display:none !important}
.composer {flex-wrap:nowrap !important; align-items:flex-end !important; gap:.7rem !important; border-bottom:2px solid var(--ink)}
.composer:focus-within {border-color:var(--jade); box-shadow:0 2px 0 var(--jade)}
.composer textarea, .composer input {border:0 !important; background:none !important; box-shadow:none !important; outline:none !important; padding:.55rem 0 !important; font-size:1.12rem !important; line-height:1.6 !important}
.composer > :last-child {flex:0 0 auto !important; min-width:0 !important; width:auto !important; margin-bottom:6px; padding:.5rem 1.05rem !important; min-height:44px}
.slips {gap:.5rem !important; flex-wrap:wrap !important}
.slips button {flex:0 1 auto !important; width:auto !important; min-height:44px; padding:.45rem .9rem !important; font-size:.95rem !important; font-weight:600 !important;
  border:0 !important; background:var(--celadon) !important; color:var(--ink) !important; text-align:left; white-space:normal !important}
.slips button:hover {background:var(--lamp) !important}
.foot {align-items:flex-start !important; flex-wrap:nowrap !important; gap:1rem !important}
.link, .more > button {flex:none !important; width:auto !important; min-width:0 !important; min-height:44px; padding:0 !important; border:0 !important; background:none !important; box-shadow:none !important;
  font-size:.92rem !important; font-weight:600 !important; color:var(--soft) !important; text-decoration:underline; text-underline-offset:4px; text-decoration-color:var(--rule)}
.link:hover, .more > button:hover {color:var(--ink) !important; text-decoration-color:var(--ink)}
.more > button {display:inline-flex !important; align-items:center; gap:.5rem; text-decoration:none !important} .more > button > span:first-child {text-decoration:underline; text-underline-offset:4px}
.more > button > .icon {margin:0 !important; font-size:.6rem; line-height:1}
.more {border:0 !important; background:none !important; padding:0 !important; box-shadow:none !important}
.card {padding:1rem 1.1rem !important; border-radius:4px !important; background:var(--leaf) !important; gap:.7rem !important}
.card > * {background:none !important}
.lines .wrap {max-height:min(38vh, 340px); overflow-y:auto}  /* 기억이 쌓여도 지우기 버튼과 아래 설정이 첫 화면에 보이게 */
.desk .fine {margin:0; font-size:.88rem; line-height:1.55; color:var(--ink)}

/* 좁거나 세로로 긴 화면: 그림은 위 띠, 노트는 아래 전체, 색인표는 노트 위쪽 */
@media (max-width:900px), (max-aspect-ratio:11/10) {
  .room:has(~ .sheet .talk), .sheet:has(.talk) {--strip:24dvh} .room:has(~ .sheet .page), .sheet:has(.page) {--strip:20dvh}
  .studio, .studio.calm {--at:56% 24%; right:0; bottom:auto; height:calc(var(--strip) + 6px)} .studio.calm {--at:50% 46%}
  .studio::after {background:linear-gradient(to top, rgba(15,24,36,.95), rgba(15,24,36,.74) 48%, rgba(15,24,36,0) 94%)}
  .studio .tag {top:10px; left:auto; right:10px}
  .sign {left:16px; right:16px; bottom:auto; top:calc(var(--strip) - 54px); transform:translateY(-100%); max-width:none}
  .sign h2 {font-size:1.45rem} .sign p, .sign small {margin:.1rem 0 0; font-size:.85rem} .sign svg {width:22px; height:22px} .sign p {text-wrap:balance} .room:has(~ .sheet .page) .sign p {display:none}
  .sheet, .sheet:has(.wide) {top:var(--strip); right:0; bottom:0; width:100% !important; border-radius:0; background:var(--paper); box-shadow:none}
  .tabs {left:0; top:-44px; width:100% !important; height:44px; flex-direction:row !important; gap:5px !important; padding:0 12px}
  .tabs button, .tabs button:hover, .tabs button[aria-current=page] {writing-mode:horizontal-tb; flex:1 1 0 !important; width:auto !important; height:44px; min-height:44px; padding:0 !important; border-radius:7px 7px 0 0 !important; box-shadow:none !important}
  .first {padding:26px 20px 14px} .page {padding:22px 20px 26px} .low {padding:0 20px 20px} .desk {padding:4px 20px 12px}
}
/* 휴대폰의 대화 화면: 표정을 읽을 수 있게 얼굴 쪽으로 가까이 */
@media (max-width:560px) {.room:has(~ .sheet .talk) .studio:not(.calm) {--at:44% 25%; --fit:auto 190%}}
@media (max-height:520px) {.sheet, .room {--strip:92px !important} .first {padding-top:16px} .sign p {display:none} .sign {display:flex; align-items:center; gap:.8rem} .sign small {margin:0}}
@media (prefers-reduced-motion:reduce) {.first, .talk, .page {animation:none}}
"""
CSS += "".join(f".studio .face-{f} {{background-image:var(--img-face_{f})}}\n" for f in FACES)
