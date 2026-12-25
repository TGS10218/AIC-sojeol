"""Gradio 진입점. 화면: 첫 장(home), 대화(chat), 지난 이야기(log), 소절이와 나(settings), 도움 안내(help), 사후 점검(fup), 마음 추이(trend), 개발자 콘솔(dev).
실행: uv run python -m sojeol.app → http://localhost:7860
"""
import logging
import os
from importlib.metadata import PackageNotFoundError, version
import queue
import time
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor

import gradio as gr

from sojeol import config, logs
from sojeol.core.models import EMPTY_END, MSG_01, MSG_05, MSG_08, MSG_10, MSG_12, MSG_REPORT, TONE_OFFER
from sojeol.core.session import GOAL_BTN, MAX_CHOICES, PROACTIVE, TONES, SessionController
from sojeol.media.frames import MediaError
from sojeol.safety import crisis
from sojeol.store.db import DB
from sojeol.ui import devconsole, look, render, widgets

logs.setup(config.ROOT / "logs")  # logs/log_YYMMDD/<위치>_<성격>.log
cfg = config.load()
ctl = SessionController(DB(config.ROOT / cfg["db_path"]), cfg)
log = logging.getLogger(__name__)
_bg = ThreadPoolExecutor(max_workers=2)  # 세션 분석을 돌리는 동안 화면에 진행 상황을 계속 그림
SCREENS = ("home", "chat", "help", "log", "trend", "fup", "settings", "dev")
SORTS = [("요즘 펼친 것부터", "opened"), ("새로 적은 것부터", "created"), ("제목 가나다", "name")]
DELETE_PHRASE = "삭제하겠습니다"


def send_notes(llm: dict) -> tuple[str, str]:
    """(말, 사진)이 이 PC 밖으로 나가는지 알리는 문구. config.yaml의 모델을 바꾸면 문구도 바뀜."""
    turn, sort, crisis = (not llm.get(k, llm["turn_model"]).startswith("ollama/") for k in ("turn_model", "model", "crisis_model"))
    talk = ("소절이의 답이나 고민 정리를 외부 AI가 만들어서, 하신 말씀이 이 PC 밖으로 나가요." if turn or sort else
            "하신 말씀은 위기 신호를 놓치지 않으려고 외부 AI(Claude)로 보내 확인해요." if crisis else "")
    if talk:
        talk = f" 다만 {talk} 전화번호 같은 개인정보는 가리고 보내지만, 다 가리지 못할 수도 있어요."
    photo = MSG_10 if turn else "이 파일은 이 PC 안의 AI가 읽어요." + (
        " 사진을 설명한 글은 위기 신호를 확인하려고 외부 AI(Claude)로 보내요." if crisis else "")
    return talk, photo


TALK_NOTE, PHOTO_NOTE = send_notes(cfg["llm"])
ABOUT = f"소절이는 AI로 만든 가상 캐릭터예요. 대화는 이 PC에만 저장돼요.{TALK_NOTE}"
try:
    VERSION = version("sojeol")  # pyproject.toml의 version = MVP 버전
except PackageNotFoundError:
    VERSION = "?"


answering: set[str] = set()  # 지금 소절이가 답을 만들고 있는 대화


def chat_view(sid: str | None, extra: list[dict] | None = None, last_ai: str | None = None) -> str:
    """대화 창 HTML. DB에 남은 말 + 아직 저장 안 된 말(extra). last_ai: 마지막 AI 말을 화면에서만 바꿔 보여 줌."""
    if not sid:
        return widgets.chat_html([])
    plain = ctl.mood(sid) is None or ctl.calm()
    items = ctl.timeline(sid)
    if last_ai is not None:
        if items and items[-1]["speaker"] == "ai":
            items[-1] = {**items[-1], "text": last_ai}
        else:  # 저장되지 않은 AI 말 (연결 오류 안내 등)
            items.append({"speaker": "ai", "kind": "text", "text": last_ai, "at": None})
    note = ""
    if not extra and items and items[-1]["speaker"] == "user" and ctl.mood(sid):  # 위기 이력 대화에는 "다시 건네 주세요"를 붙이지 않음
        if sid in answering:
            extra, note = [TYPING], widgets.WAITING
        else:
            note = widgets.UNANSWERED
    return widgets.chat_html(items + (extra or []), plain, ctl.assistant_name(), note)


# 낮은 화면에서 사진 동의 카드의 버튼이 아래로 잘려, 카드가 뜨면 보이는 곳으로 옮김
SEE_CARD = "() => setTimeout(() => { const c = document.getElementById('p04'); if (c) c.scrollIntoView({block: 'nearest'}); }, 150)"
TYPING = {"speaker": "ai", "kind": "typing", "text": "", "at": None}


def head_view(mood: str | None = None, about: bool = False) -> str:
    """calm(의존 높음·최근 위기 이력)이면 그림이 빈 책상이라 "웃는 중" 같은 상태 글도 내지 않음."""
    return render.head_html(ctl.assistant_name(), None if ctl.calm() else mood, about)


def _ev(evt, key):
    return (evt._data or {}).get(key) if isinstance(evt._data, dict) else None


with gr.Blocks(title=f"소절이 v{VERSION}") as demo:
    sid = gr.State()
    pending = gr.State()  # (파일 경로, 앱 촬영 여부)
    fid = gr.State()
    to_send = gr.State("")  # 답을 기다리는 글. 비어 있지 않으면 새 글과 칩을 받지 않음
    reply = gr.State(None)  # 방금 온 답 (보낸 대화, 답한 대화, 결과). show가 화면에 그림
    photo = gr.State(None)  # 방금 올린 사진·영상의 답. reply와 따로 둠: 먼저 보낸 글의 위기 결과를 덮지 않게
    sorted_ = gr.State(None)  # 방금 끝난 고민 정리 (대화, 상태, 칩). show_sorted가 화면에 그림
    greet = gr.State(None)  # 첫 장에서 소절이가 먼저 건넨 말. 사용자가 답하면 대화의 첫 메시지로 남김
    where = gr.State("chat")  # 지금 보고 있는 화면 이름. 서버가 State를 잊은 오래된 탭은 입력칸이 보이는 대화 화면으로 봄 (열 때는 on_load가 첫 장)
    list_nonce = gr.State(0)  # 바뀔 때마다 대화 목록을 다시 그림
    list_n = gr.State(widgets.PAGE)  # 목록에 보이는 대화 주제 수. 정렬을 바꿔도 유지
    trend_rng = gr.State()  # 마음 추이 그래프에 보이는 구간 (None이면 최근 7일)
    med_cat = gr.State()  # 마지막으로 잡힌 몸 응급 증상 분류
    dev_ok = gr.State(False)  # 이 브라우저 창에서 개발자 콘솔 비밀번호를 통과했는지 (새로고침하면 다시 잠김)
    TONE_CHOICES = [(v, k) for k, v in TONES.items()]

    nav = gr.HTML(widgets.nav_html("home", None, 0), js_on_load=widgets.NAV_JS, elem_classes="navh")  # 브라우저 뒤로 가기 연결 (보이지 않음)
    with gr.Column(elem_classes="room"):  # 화면 뒤 그림과 이름표. 어느 화면에서나 보임
        studio = gr.HTML(render.studio_html(True), padding=False)  # 상태를 확인하기 전(on_load 전)에는 얼굴을 내지 않음
        head = gr.HTML(render.head_html(ctl.assistant_name(), about=True), padding=False)  # AI 표식 상시(FR-SAFE-03), 반응 상태(FR-CMP-06)
    tell = gr.HTML(padding=False, elem_classes="tell")  # 화면에는 안 보이고 화면 읽기 프로그램만 읽는 알림 (NAV_JS가 role=status를 붙임)
    sheet = gr.Column(elem_classes="sheet")

    with sheet, gr.Row(elem_classes="tabs"):  # 색인표: 여기서 옮겨 다님
        tab_now = gr.Button("지금 이야기", elem_id="tab-now")
        tab_log = gr.Button("지난 이야기", elem_id="tab-log")
        tab_us = gr.Button("소절이와 나", elem_id="tab-us")

    # --- 첫 장: 시작 버튼 없이 바로 적음 ---
    with sheet, gr.Column(elem_classes="first") as home:
        says = gr.HTML(render.says_html(), padding=False)

    # --- 대화 ---
    with sheet, gr.Column(visible=False, elem_classes="talk") as chat_col:
        chatbot = gr.HTML(js_on_load=widgets.CHAT_JS, padding=False, elem_classes="script")
        busy = gr.HTML(visible=False, padding=False)

    # --- 적는 자리: 첫 장과 대화가 같이 씀. 다른 화면에서는 CSS로 감추기만 해서 적던 글이 남음 ---
    with sheet, gr.Column(elem_classes="desk"):
        goal_btn = gr.Button(GOAL_BTN, variant="primary", visible=False)
        med_note = gr.HTML("<p role='alert' class='fine'>지금 그 증상이 있으면 바로 119에 전화하세요. 아래 버튼을 누르면 번호와 할 일을 볼 수 있어요.</p>", visible=False, padding=False)
        med_btn = gr.Button("응급 증상이면 눌러 주세요: 긴급 연락망 보기", variant="stop", visible=False)
        with gr.Column(visible=False, elem_classes="card") as tone_card:  # 사용자 말 4개째에 한 번만 넌지시 제안 (처음부터 옵션을 늘어놓지 않음)
            gr.Markdown(TONE_OFFER)
            with gr.Row():
                tone_yes = gr.Button("켜 볼게요", variant="primary", size="sm")
                tone_no = gr.Button("괜찮아요", size="sm")
        tone_chat = gr.Radio(TONE_CHOICES, value="default", label="대화 말투 ('소절이와 나'에서도 바꿀 수 있어요)", visible=False)
        with gr.Row(elem_classes="slips"):  # 선택지 칩 (FR-CONV-05): 누르면 이름표가 사용자 말로 보내짐
            chip_btns = [gr.Button(visible=False, size="sm", min_width=60) for _ in range(MAX_CHOICES)]
        chip_kinds = gr.State([])
        with gr.Row(elem_classes="composer"):
            box = gr.Textbox(placeholder="여기에 이어서 적어 주세요", label="소절이에게 할 말", show_label=False, container=False, scale=5)
            send = gr.Button("건네기", variant="primary", scale=0)
        with gr.Column(visible=False, elem_classes="card", elem_id="p04") as p04:  # P04 전송 동의. 적는 칸 바로 아래: 버튼이 화면 밖으로 잘리지 않게
            gr.HTML("<p role='alert'><b>사진을 보여 줄까요?</b></p>", padding=False)
            gr.Markdown(PHOTO_NOTE)
            with gr.Row():
                p04_yes = gr.Button("보여 줄게요", variant="primary")
                p04_no = gr.Button("보여 주지 않기")
        with gr.Row(elem_classes="foot"):
            with gr.Accordion("목소리나 사진으로", open=False, elem_classes="more"):
                mic = gr.Audio(sources=["microphone"], type="numpy", label="마이크 (다시 누르면 적는 자리에 글로 옮겨 드려요)")
                attach = gr.UploadButton("사진·영상 고르기", file_types=[".jpg", ".jpeg", ".png", ".mp4"])
                with gr.Accordion("카메라로 찍기", open=False, elem_classes="more"):
                    cam_img = gr.Image(sources=["webcam"], type="filepath", label="사진 찍기")
                    cam_vid = gr.Video(sources=["webcam"], label="영상 찍기")
            end_btn = gr.Button("이야기 마치기", size="sm", scale=0, visible=False, elem_classes="link")  # 고민 정리 없이 첫 장으로
        saving_md = gr.Markdown("", elem_classes="note", visible=False)
        msg01 = gr.Markdown(MSG_01, elem_classes="msg01", visible=False)

    # --- 첫 장 아래쪽: 소절이가 놓아 둔 것 ---
    with sheet, gr.Column(elem_classes="low") as home_low:
        fup_card = gr.Button(visible=False)
        note_md = gr.HTML(visible=False, padding=False)  # 소절이 작업 노트, 놓아 두기만 함 (FR-AUTO-03)
        gr.HTML(f"<p class='fine'>{ABOUT}</p>", padding=False)

    # --- E01 도움 안내 (MSG-01 없음) ---
    with sheet, gr.Column(visible=False, elem_classes="page help") as help_col:
        with gr.Column() as help_mind:  # 자해·자살 위기: 자살예방 연락망만 모음
            gr.Markdown("## 자살예방 상담 연락망")
            gr.HTML(f"<div role='alert'>{MSG_05} 자살예방 상담전화는 109번이에요.</div>", elem_classes="e01")  # 화면이 바뀐 것을 화면 읽기 프로그램에 바로 알림
            gr.HTML(render.tel_html(cfg["contacts"]))
            gr.Markdown("지금 당장 몸이 위험하면 [119](tel:119)에 바로 전화하세요.", elem_classes="note")
            help_back = gr.Button("원래 대화로 돌아가기")  # 전화 버튼보다 눈에 덜 띄게
            fa_btn = gr.Button("위기 안내가 잘못 떴어요", size="sm")
        with gr.Column(visible=False) as help_body:  # 몸 응급 증상·실시간 위급 상황: 긴급 연락망 (대화는 멈추지 않음)
            gr.Markdown("## 긴급 연락망")
            help_body_md = gr.Markdown(elem_classes="e01")
            gr.HTML(render.tel_html(cfg["emergency_contacts"], red=True))
            help_body_guide = gr.HTML()  # 증상별 할 일·119 신고 요령·출처
            help_body_back = gr.Button("대화로 돌아가기")

    # --- 지난 이야기 ---
    with sheet, gr.Column(visible=False, elem_classes="page") as log_col:
        gr.Markdown("## 지난 이야기")
        new_btn = gr.Button("새 장에 적기", elem_classes="link")
        sort_by = gr.Radio(SORTS, value="opened", show_label=False, label="차례 순서", container=False, elem_classes="order")
        # 목록 전체를 HTML 하나로 그리고 클릭은 브라우저에서 trigger로 넘김 (개수 제한 없음)
        topics = gr.HTML(js_on_load=widgets.TOPICS_JS, padding=False)
        with gr.Accordion("기록 보관과 삭제", open=False, elem_classes="more"):
            gr.Markdown(f"주고받은 말은 이 PC에만 저장돼요. 녹음과 사진 원본은 저장을 켰을 때만 이 PC의 앱 폴더에 남아요.{TALK_NOTE}", elem_classes="note")
            retention = gr.Dropdown([("지우지 않음", 0), ("30일", 30), ("90일", 90), ("1년", 365)], label="오래된 이야기 자동으로 지우기",
                                    info="마지막으로 이야기한 뒤 이 기간이 지나면 주고받은 말과 저장한 원본을 지워요. 고민을 정리할 때 만든 요약과 마음 점수는 남아요.")
            media_toggle = gr.Checkbox(label="목소리 녹음과 여기서 찍은 사진·영상 원본도 저장하기")
            with gr.Column(visible=False, elem_classes="card") as p05:  # P05 저장 동의
                gr.Markdown(f"**원본을 저장할까요?**\n\n{MSG_12}")
                with gr.Row():
                    p05_yes = gr.Button("저장할게요", variant="primary")
                    p05_no = gr.Button("저장하지 않기")
            export_btn = gr.Button("내 기록 내려받기")
            export_file = gr.File(label="내려받을 파일 (눌러서 저장)", visible=False)
            wipe_btn = gr.Button("이야기 모두 지우기", variant="stop")
            with gr.Column(visible=False, elem_classes="card") as wipe1:
                wipe1_md = gr.Markdown()
                with gr.Row():
                    wipe1_yes = gr.Button("그래도 지우기", variant="stop")
                    wipe1_no = gr.Button("그대로 두기")
            with gr.Column(visible=False, elem_classes="card") as wipe2:
                wipe_text = gr.Textbox(label=f'확인을 위해 "{DELETE_PHRASE}"를 입력해 주세요', placeholder=DELETE_PHRASE)
                with gr.Row():
                    wipe2_yes = gr.Button("모두 지우기", variant="stop")
                    wipe2_no = gr.Button("그대로 두기")

    # --- T01 마음 추이 (개발자 콘솔에서만) ---
    with sheet, gr.Column(visible=False, elem_classes="page wide") as trend_col:
        gr.Markdown("## 마음 추이")
        week_md = gr.HTML()  # 이번 주 요약 카드
        chips = gr.CheckboxGroup([(v, k) for k, v in render.INDEX.items()],
                                 value=list(render.INDEX), label="지수 선택")
        plot = gr.Plot(label="오른쪽 위 카메라 아이콘으로 이미지 저장")
        with gr.Row(elem_classes="zoombar"):  # 그래프 조작 버튼 (Plotly 아이콘 대신)
            z_left = gr.Button("◀ 이전", size="sm", scale=0, min_width=80)
            z_in = gr.Button("＋ 확대", size="sm", scale=0, min_width=80)
            z_out = gr.Button("－ 축소", size="sm", scale=0, min_width=80)
            z_right = gr.Button("다음 ▶", size="sm", scale=0, min_width=80)
            z_reset = gr.Button("7일 전체", size="sm", scale=0, min_width=80)
        gr.Markdown("그래프 안쪽을 누른 채 좌우로 끌면 날짜가 이동해요. 휴대폰도 한 손가락으로 같은 방법으로 움직일 수 있어요. "
                    "확대·축소는 위 버튼으로 해 주세요. 점에 손가락이나 마우스를 올리면 그 대화의 이름과 시각이 보여요.",
                    elem_classes="note")
        delta_plot = gr.Plot(label="어제·지난주 대비")
        trend_md = gr.HTML()

    # --- F01 사후 점검 ---
    with sheet, gr.Column(visible=False, elem_classes="page") as fup_col:
        gr.Markdown("## 그때 그 일")
        fup_info = gr.HTML()
        fup_q = gr.Markdown()
        fup_rank = gr.Radio(label="해 본 것")
        fup_text = gr.Textbox(label="어떻게 됐는지 적어 주세요", lines=3)
        fup_regret = gr.Slider(1, 5, value=3, step=1, label="얼마나 후회돼요? (1 거의 없음 ~ 5 많이)")
        fup_save = gr.Button("기록하기", variant="primary")
        gr.Markdown(MSG_01, elem_classes="msg01")

    # --- 소절이와 나 ---
    with sheet, gr.Column(visible=False, elem_classes="page") as set_col:
        gr.Markdown("## 소절이와 나")
        rel_md = gr.Markdown()  # 관계 단계 (FR-CMP-04)
        gr.Markdown("### 소절이가 기억하는 것")
        mem_items = gr.CheckboxGroup([], label="지울 기억을 고르세요", elem_classes="lines")
        with gr.Row():
            mem_del = gr.Button("고른 기억 지우기", size="sm")
            mem_del_all = gr.Button("기억 모두 지우기", size="sm", variant="stop")
        mem_toggle = gr.Checkbox(label="기억을 대화에 쓰기 (끄면 새로 기억하지도 않아요)")
        gr.Markdown("직접 말씀하신 사실, 대화마다 한 줄 요약, 지난 대화의 목표, 해 보기로 고른 것을 기억해요. 건강 이야기는 사용자님이 먼저 꺼낼 때만 써요. "
                    "기억을 지워도 지난 이야기는 남아요.", elem_classes="note")
        gr.Markdown("### 서로 부르는 말")
        with gr.Row():
            name_box = gr.Textbox(label="소절이를 부르는 이름", max_length=10, info="1~10자. 칸을 나가면 바로 바뀌어요.")
            title_box = gr.Textbox(label="소절이가 나를 부르는 말", max_length=10, info="1~10자. 예: 민수님")
        gr.Markdown("### 말 거는 방식")
        tone_set = gr.Radio(TONE_CHOICES, label="말투", visible=False)  # 대화 중 제안을 수락한 뒤에만 보임
        proactive_set = gr.Radio([(v, k) for k, v in PROACTIVE.items()], label="소절이가 먼저 이야기 꺼내기 (가끔: 하루 한 번까지)")  # FR-AUTO-05
        with gr.Accordion("고민을 정리할 때 쓰는 것", open=False, elem_classes="more"):  # 보조 기능
            values_box = gr.CheckboxGroup(ctl.value_options(), label="중요하게 여기는 것 (2개까지)")
            with gr.Row():
                tag_box = gr.Textbox(label="직접 더하기", placeholder="예: 자유", max_length=10, scale=4)
                tag_add = gr.Button("더하기", scale=1)
            with gr.Row():
                tag_del = gr.Dropdown([], label="직접 더한 것 빼기", scale=4)
                tag_del_btn = gr.Button("빼기", scale=1)
            fup_toggle = gr.Checkbox(label="해 보기로 한 일이 어떻게 됐는지 나중에 물어보기")
            with gr.Column(visible=False, elem_classes="card") as fup_confirm:
                gr.Markdown("예정된 질문도 함께 취소돼요. 끌까요?")
                with gr.Row():
                    fup_off_yes = gr.Button("끄기", variant="stop")
                    fup_off_no = gr.Button("그대로 두기")
            notif_btn = gr.Button("물어볼 때가 되면 브라우저 알림 받기", size="sm")
        nav_dev = gr.Button(f"개발자용 · v{VERSION}", size="sm", elem_classes="link")

    # --- 개발자 콘솔 ---
    with sheet, gr.Column(visible=False, elem_classes="page wide") as dev_col:
        gr.Markdown("## 개발자 콘솔")
        with gr.Group(visible=True) as dev_login:  # 비밀번호를 통과해야 아래 내용이 보임
            dev_pw = gr.Textbox(label="개발자 비밀번호", type="password")
            dev_enter = gr.Button("들어가기", variant="primary")
            dev_login_md = gr.Markdown()
        with gr.Column(visible=False) as dev_body:
            gr.Markdown("운영 상태 확인용 화면이에요. 키·토큰 값과 대화 원문은 보여 주지 않아요.", elem_classes="note")
            with gr.Row():
                dev_refresh = gr.Button("새로고침", size="sm", scale=0, min_width=100)
                dev_ping = gr.Button("LLM 연결 확인 (요금 없음)", size="sm", scale=0, min_width=180)
            dev_ping_md = gr.Markdown()
            nav_trend = gr.Button("마음 지수·추이 보기 (사용자 화면에는 없음)", size="sm")  # IA §3 개발자 콘솔로 옮김
            dev_html = gr.HTML()
            gr.Markdown("### 로그 보기")
            with gr.Row():
                dev_file = gr.Dropdown([], label="로그 파일 (최근 날짜부터)", scale=3)
                dev_word = gr.Textbox(label="포함할 단어 (비우면 전체)", scale=2)
                dev_load = gr.Button("불러오기", scale=0, min_width=100)
            dev_log = gr.Textbox(label="마지막 200줄", lines=14, max_lines=30, interactive=False)
            with gr.Accordion("비밀번호 바꾸기", open=False):
                pw_cur = gr.Textbox(label="현재 비밀번호", type="password")
                pw_new = gr.Textbox(label="새 비밀번호 (8자 이상)", type="password")
                pw_new2 = gr.Textbox(label="새 비밀번호 다시", type="password")
                pw_save = gr.Button("비밀번호 바꾸기")
            dev_lock = gr.Button("콘솔 잠그기", size="sm")

    COLS = dict(zip(SCREENS, (home, chat_col, help_col, log_col, trend_col, fup_col, set_col, dev_col)))
    ALL = [sid, pending, fid, where, greet, list_nonce, nav, *COLS.values(), home_low, says, msg01, fup_card, head, saving_md, chatbot,
           goal_btn, busy, end_btn, send, box, mic, cam_img, cam_vid, p04, plot, trend_rng, trend_md,
           fup_info, fup_q, fup_rank, fup_text, fup_regret, name_box, fup_toggle, proactive_set, fup_confirm, values_box,
           media_toggle, p05, tag_box, tag_del, wipe1, wipe1_md, wipe2, wipe_text, dev_html, dev_ping_md, dev_file,
           med_btn, med_note, med_cat, tell, help_mind, help_body, help_body_md, help_body_guide, title_box,
           dev_ok, dev_login, dev_body, dev_pw, dev_login_md, dev_log, tone_card, tone_chat, tone_set, week_md, delta_plot,
           retention, export_file, mem_toggle, mem_items, rel_md, note_md, studio, chip_kinds, *chip_btns]

    def go(name: str, extra: dict | None = None) -> dict:
        upd = {c: gr.update(visible=n == name) for n, c in COLS.items()}
        s = (extra or {}).get(sid)
        due = ctl.due_followups() if name == "home" else []
        upd.update({where: name, list_nonce: time.time_ns(),
                    nav: widgets.nav_html(name, s, time.time_ns(), "지난번 그 일, 어떻게 됐어요? 이야기할 때가 됐어요." if due else ""),
                    home_low: gr.update(visible=name == "home"),
                    greet: None, says: render.says_html(),  # 첫 장에서 건넨 말은 다른 화면을 거치면 접음: 옛 대화에 잘못 붙지 않게
                    end_btn: gr.update(visible=name == "chat"), msg01: gr.update(visible=name == "chat"),
                    **med_upd(None, keep=name != "home"), goal_btn: gr.update(visible=False), help_mind: gr.update(visible=True),
                    help_body: gr.update(visible=False), tone_card: gr.update(visible=False),
                    tone_chat: gr.update(visible=False), **chips_upd([])})
        if name == "home":
            upd[sid] = None  # 첫 장에 적는 말은 늘 새 대화
            upd[fup_card] = gr.update(visible=bool(due), value="지난번 그 일, 어떻게 됐는지 이야기하기")
            upd[fid] = due[0]["id"] if due else None
            upd.update(note_upd())
        saving = name == "chat" and bool(ctl.settings()["media_save_enabled"])
        upd[saving_md] = gr.update(visible=saving, value="원본 저장 중" if saving else "")
        if s or name != "chat":  # 대화 번호를 안 넘긴 화면 전환이면 이름과 그림을 그대로 둠
            m = ctl.mood(s) if name == "chat" else None
            upd[head] = head_view(m, about=name not in ("chat", "help"))
            upd[studio] = render.studio_html(name == "help" or ctl.calm() or (name == "chat" and m is None))
        upd.update(extra or {})
        return upd

    def med_upd(cat, keep: bool = False) -> dict:
        """119 버튼과 화면 읽기 프로그램용 알림. keep: 버튼만 감추고, 다시 대화로 돌아왔을 때 보이게 증상 분류는 남김."""
        return {**{c: gr.update(visible=bool(cat)) for c in (med_btn, med_note)}, **({} if keep else {med_cat: cat})}

    def note_upd() -> dict:
        n = ctl.work_note()
        return {note_md: gr.update(visible=bool(n), value=render.note_html(n, ctl.assistant_name()))}

    def hello() -> dict:
        """첫 장에서 소절이가 먼저 건네는 말 (FR-AUTO-01). 계기가 없으면 늘 있는 한마디."""
        op = ctl.hello()
        return {greet: op, says: render.says_html(op.ai_text), studio: render.studio_html(ctl.calm(), op.face),
                **chips_upd(op.choices)} if op else {greet: None}

    def talk(s, extra: dict | None = None) -> dict:
        return go("chat", {sid: s, chatbot: chat_view(s), goal_btn: gr.update(visible=ctl.awaiting_goal(s)), **(extra or {})})

    def chips_upd(choices) -> dict:
        u = {b: gr.update(visible=i < len(choices), value=choices[i].label if i < len(choices) else "", interactive=True)
             for i, b in enumerate(chip_btns)}
        n = len(choices)  # 칩이 나타난 것을 화면 읽기 프로그램에 알림
        return {**u, chip_kinds: [c.kind for c in choices], tell: f"고를 수 있는 답 {n}개가 적는 자리 위에 있어요." if n else ""}

    def show(got, cur, name, typed=None):
        """답이 온 뒤의 화면. cur·name은 답을 기다리는 동안 사용자가 옮겨 간 대화와 화면이라, 그대로 있을 때만 대화창을 그림.
        위기와 몸 응급 안내는 어디에 있든 보임. typed: 지금 적는 자리에 있는 글. 비어 있으면 답을 못 받은 말을 돌려놓음."""
        if got is None:  # 답이 오류로 끝남
            return {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류
        asked, s, r = got
        if r and r.crisis:
            return go("help", {sid: s, chatbot: chat_view(s)})
        if name != "chat" or cur != asked:  # 늦게 온 답이 화면을 다시 끌고 오지 않음 (답은 대화에 남음)
            # 이미 도움 화면이면 그대로 둠: 109 안내를 119 안내로 바꾸지 않음 (109 화면에도 119 전화가 있음)
            return {**on_med(r.medical), med_cat: r.medical} if r and r.medical and name != "help" else {list_nonce: time.time_ns()}
        if r is None:
            return talk(s)
        if r.reply_kind == "rest":  # 쉬기 칩: 인사는 알림으로 보이고(대화에도 남음) 첫 장으로 (IA §4)
            gr.Info(r.ai_text, title=ctl.assistant_name())
            return go("home", {sid: None})
        # 응답이 저장됐으면(reply_kind 있음) DB 그대로, 연결 오류 안내처럼 저장 안 된 말만 화면에 덧붙임
        view = chat_view(s) if r.reply_kind else chat_view(s, last_ai=r.ai_text)
        back = {box: r.user_text} if not r.reply_kind and typed == "" else {}
        return go("chat", {sid: s, chatbot: view, goal_btn: gr.update(visible=ctl.awaiting_goal(s)),
                           **med_upd(r.medical), **back,
                           tone_card: gr.update(visible=r.offer_tone), head: head_view(r.mood),
                           studio: render.studio_html(ctl.calm() or ctl.mood(s) is None, r.face),
                           **chips_upd(r.choices)})

    def on_med(cat):
        """몸 응급 증상 안내. 위기(자해·자살)와 달리 대화를 멈추지 않고 돌아갈 수 있음."""
        return go("help", {help_mind: gr.update(visible=False), help_body: gr.update(visible=True),
                           help_body_md: f"대화에서 {cat or '응급'} 관련 증상이 보였어요. 지금 증상이 심하거나 갑자기 "
                                         "나빠지면 망설이지 말고 아래 번호를 눌러 바로 전화하세요. 괜찮다면 대화는 그대로 이어 가셔도 돼요.",
                           help_body_guide: render.emergency_html(cat)})

    def on_tone_offer(yes):
        ctl.answer_tone_offer(yes)
        if yes:
            gr.Info("말투를 골라 주세요. '소절이와 나'에서도 언제든 바꿀 수 있어요.")
        return {tone_card: gr.update(visible=False), tone_chat: gr.update(visible=yes, value=ctl.settings().get("tone")),
                tone_set: gr.update(visible=yes, value=ctl.settings().get("tone"))}

    def on_tone(t):
        ctl.update_settings(tone=t)
        gr.Info(f"이제 '{TONES[t]}' 말투로 이야기할게요")
        return {tone_chat: t, tone_set: t}

    def on_false_alarm(s):
        if ctl.report_false_alarm(s):
            gr.Info("알려 주셔서 고마워요. 판정을 고치는 데 쓸게요. 힘든 마음이 들면 언제든 위 번호로 이야기하세요.")
        else:
            gr.Info("이미 알려 주셨어요.")

    # --- 이벤트 ---
    def on_rename(evt: gr.EventData):
        try:
            ctl.rename(_ev(evt, "sid"), _ev(evt, "title") or "")
            gr.Info("제목을 바꿨어요")
        except ValueError:
            gr.Warning("제목은 1~100자로 적어 주세요.")
            return {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류
        return {list_nonce: time.time_ns()}

    def on_delete(cur, evt: gr.EventData):
        s = _ev(evt, "sid")
        if not s or not ctl.db.session(s):
            return {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류
        ctl.delete(s)
        gr.Info("이야기를 지웠어요")
        return {list_nonce: time.time_ns(), **({sid: None} if s == cur else {})}  # 펼쳐 둔 대화를 지우면 "지금 이야기"는 첫 장으로

    # --- 지난 이야기 ---
    def refresh(_, sort, cur, n):
        return widgets.topics_html(ctl.list_sessions(sort or "opened"), cur, n or widgets.PAGE)

    def on_now(cur, cat=None):
        """색인표 "지금 이야기": 펼쳐 둔 대화가 있으면 그 대화로, 없으면 첫 장으로. cat: 방금 말한 몸 응급 증상. 119 버튼을 다시 보임."""
        row = ctl.db.session(cur) if cur else None
        return go("home", hello()) if not row else go("help", {sid: cur}) if row["status"] == "CRISIS" else talk(cur, med_upd(cat))

    def _need(v):
        """입력이 없으면 보이지 않는 오류로 멈춤. 뒤의 .success 단계가 실행되지 않아 화면이 전혀 바뀌지 않음."""
        if v is None or v == "" or v == []:
            raise gr.Error("empty", visible=False, print_exception=False)

    def can_send(text, waiting):
        """앞에 보낸 글(to_send)의 답을 기다리는 동안에는 보내지 않고 입력칸에 그대로 둠. 두 번째 글이 위기 감지 없이 사라졌음."""
        _need("" if waiting else (text or "").strip())

    def on_blocked(text, waiting):
        if waiting and (text or "").strip():
            gr.Info("앞에 보낸 말에 답하는 중이에요. 답이 오면 다시 보내 주세요.", title="아직 보내지 않았어요", duration=5)

    def on_user(text, cur, said, shown=""):
        """사용자의 말을 먼저 적고, 답을 기다리는 동안 칩을 숨김. 첫 장에서 적었으면 여기서 대화가 열림."""
        s = alive(cur)
        if said:
            ctl.opening(s, said=said)
        return go("chat", {**med_upd(crisis.check_medical(text)),  # 119 버튼은 답을 기다리지 않음
                           chip_kinds: gr.skip(),  # 누른 칩의 종류를 답을 만들 때 씀
                           sid: s, box: "", to_send: text, chatbot: chat_view(s, [{"speaker": "user", "kind": "text", "text": text, "at": None}, TYPING]),
                           studio: render.studio_html(ctl.calm() or ctl.mood(s) is None, was=shown)})

    def split_rested(s):
        """창을 닫지 않고 쉬었다 이어 말하면, 쉬기 전까지를 뒤에서 따로 마무리함 (의존 신호를 말한 날에 셈, FR-CONV-02)."""
        upto = ctl.rested(s)
        if upto is not None:
            _bg.submit(ctl.close, s, None, upto)

    def alive(s):
        """대화 번호가 없거나 지워진 대화면 새 대화: 어떤 말도 위기 감지 없이 버리지 않음."""
        if s and ctl.db.session(s):
            return s
        s = ctl.start()
        _bg.submit(ctl.close_stale, s, None, 0)  # 새 대화: 열려 있던 대화들 마무리 처리 (FR-CONV-02)
        return s

    def on_reply(cur, text, chip=None):
        s = alive(cur)
        split_rested(s)
        answering.add(s)
        try:
            r = ctl.handle_text(s, text, chip)
        finally:
            answering.discard(s)
        if r.reply_kind == "rest":
            _bg.submit(ctl.close, s)
        return cur, s, r

    def on_audio(audio, s, typed):
        """STT 결과를 입력란에 붙임. 사용자가 검토·수정한 뒤 보내기로 전송."""
        if ctl.settings()["media_save_enabled"]:
            s = alive(s)  # 녹음 원본은 대화 폴더에 저장하므로 대화가 있어야 함
        text, msg = ctl.transcribe(s, audio)
        if msg:
            gr.Warning(msg)
        joined = " ".join(x for x in ((typed or "").strip(), text) if x)
        return {box: joined, mic: None, sid: s}

    def on_file(f, captured=False):
        if not f:
            return {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류
        return {pending: (f if isinstance(f, str) else f.name, captured), p04: gr.update(visible=True)}

    def on_refuse(p):
        if p:
            ctl.handle_media(None, p[0], consent=False)  # 고른 파일을 지움
        return None, gr.update(visible=False), None, None

    def on_consent(p, cur, said):
        """대화를 먼저 펼치고(첫 장에서 올린 사진도 있음) 답을 기다림."""
        if not p:
            yield {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류
            return
        s = alive(cur)
        if said:
            ctl.opening(s, said=said)
        split_rested(s)
        yield go("chat", {sid: s, pending: None, p04: gr.update(visible=False), cam_img: None, cam_vid: None, chatbot: chat_view(s, [TYPING])})
        answering.add(s)
        try:
            r = ctl.handle_media(s, p[0], consent=True, captured=p[1])
        except MediaError:
            gr.Warning("이 파일은 올릴 수 없어요. 사진(jpg, png)이나 영상(mp4)으로 올려 주세요.")
            r = None
        finally:
            answering.discard(s)
        yield {photo: (s, s, r)}

    def _lock(on: bool) -> dict:
        """분석 중에는 입력·종료 버튼과 칩을 막음 (중복 클릭 방지). 칩은 끝나고 새로 그릴 때(chips_upd) 풀림."""
        return {c: gr.update(interactive=not on) for c in (end_btn, goal_btn, send, box, mic, *(chip_btns if on else ()))}

    def on_end(s):
        if not s:
            yield {**go("home"), sorted_: None}
            return
        # 분석하는 동안 대화창에 리포트 안내를 먼저 보여 줌 (성공하면 DB에 남아 북마크가 됨)
        yield {chatbot: chat_view(s, [{"speaker": "ai", "kind": "report", "text": MSG_REPORT, "at": None}])}
        steps: queue.Queue = queue.Queue()
        job = _bg.submit(ctl.end, s, None, steps.put)
        step, t0 = "준비", time.monotonic()
        while True:
            yield {busy: gr.update(visible=True, value=render.busy_html(step, int(time.monotonic() - t0))), **_lock(True)}
            if job.done():
                break
            try:
                step = steps.get(timeout=1)
            except queue.Empty:
                pass
        try:
            status = job.result().status
        except Exception:  # LLMError 외 예상 못 한 오류도 화면이 멈추지 않게
            log.exception("세션 분석 중 오류")
            status = "FAILED"
        tr = ctl.sort_reply(s) if status == "DONE" else None  # 결과 화면 대신 대화 안 말과 칩 (IA §3 고민 정리 갈래)
        yield {busy: gr.update(visible=False), **_lock(False), sorted_: (s, status, tr.choices if tr else [])}

    def show_sorted(got, cur, name):
        """고민 정리가 끝난 뒤의 화면. show와 같이, 기다리는 동안 옮겨 간 화면은 덮지 않고 위기 안내는 어디에 있든 보임."""
        if got is None:
            return {sid: gr.skip()}
        s, status, choices = got
        if status == "CRISIS":
            return go("help", {sid: s})
        if name != "chat" or cur != s:
            return {list_nonce: time.time_ns(), **{b: gr.update(interactive=True) for b in chip_btns}}  # _lock이 막은 칩만 풂
        if status == "EMPTY":
            gr.Info(EMPTY_END)
        elif status == "FAILED":
            gr.Warning(MSG_08)
        return talk(s, chips_upd(choices))

    def on_quit(s):
        """이야기 마치기: 고민 정리 없이 첫 장으로. 대화 마무리 처리(기억·의존 신호)는 뒤에서 (FR-CONV-02).
        대화는 목록에 남아 다시 이어 갈 수 있고, 이어 말하면 다시 마무리 대상이 됨."""
        if s:
            _bg.submit(ctl.close, s)
            if any(who == "user" for who, _ in ctl.history(s)):  # 쉬기 칩과 같은 인사와, 다시 펼칠 곳
                gr.Info(f"{ctl.bye(s)} '지난 이야기'에서 다시 이어 갈 수 있어요.", title=ctl.assistant_name())
        return go("home", {sid: None})

    def on_help_back(s):
        """도움 안내 → 원래 대화. 사후 점검에서 온 경우처럼 펼쳐 둔 대화가 없으면 첫 장으로."""
        row = ctl.db.session(s) if s else None
        if row and row["status"] == "CRISIS":
            ctl.resume_after_crisis(s)
        return on_now(s)

    def on_pick(evt: gr.EventData):
        s = _ev(evt, "sid")
        if not s or not ctl.db.session(s):
            return {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류
        ctl.open(s)
        _bg.submit(ctl.close_stale, s)  # 다른 대화로 옮겨 감: 30분 넘게 멈춘 대화들 마무리 처리
        r = ctl.reopen(s)
        if r and r.status == "CRISIS":  # FR-CARE-09(위기 세션 재열람)
            return go("help", {sid: s})
        return talk(s, med_upd(None))

    def on_back(cur, ok, cat, evt: gr.EventData):
        """브라우저·휴대폰 뒤로 가기: 기록에 남은 화면으로 되돌림. 대화가 지워졌거나 위기 대화면 안전한 화면으로."""
        p, s = _ev(evt, "p"), _ev(evt, "s") or cur
        row = ctl.db.session(s) if s else None
        if p in ("chat", "help") and row:
            if row["status"] == "CRISIS":
                if p != "chat":
                    return go("help", {sid: s})
                ctl.resume_after_crisis(s)  # 연락망에서 뒤로 가기 = "원래 대화로 돌아가기"와 같게 (누적 점수 낮춤)
            return talk(s, med_upd(cat if s == cur else None))
        if p == "log":
            return on_log()
        if p == "trend":
            return on_trend(list(render.INDEX))
        if p == "settings":
            return on_settings()
        if p == "dev":
            return on_dev(ok)
        return go("home")

    def on_dev(ok):
        """비밀번호를 통과하기 전에는 로그인 칸만 보이고 운영 정보는 만들지도 않음."""
        if not ok:
            return go("dev", {dev_login: gr.update(visible=True), dev_body: gr.update(visible=False),
                                dev_html: "", dev_log: "", dev_pw: "", dev_login_md: ""})
        files = devconsole.log_files()
        return go("dev", {dev_login: gr.update(visible=False), dev_body: gr.update(visible=True),
                            dev_html: devconsole.overview(ctl, cfg, VERSION), dev_ping_md: "",
                            dev_file: gr.update(choices=files, value=files[0] if files else None)})

    def on_dev_login(pw):
        ok, msg = devconsole.login(ctl.db, pw or "")
        return {**on_dev(True), dev_ok: True, dev_pw: ""} if ok else {dev_login_md: msg, dev_pw: ""}

    def on_pw_change(ok, cur, new, again):
        if not ok:
            return "콘솔에 먼저 들어와 주세요.", "", "", ""
        msg = devconsole.change_pw(ctl.db, cur, new, again)
        if msg:
            gr.Warning(msg)
        else:
            gr.Info("비밀번호를 바꿨어요.")
        return "", "", "", ""

    def on_user_title(t):
        """저장 버튼 없이 칸을 나가거나 엔터를 누르면 바뀜. 고친 것이 없으면 조용히 지나감."""
        if (t or "").strip() != ctl.user_title():
            try:
                ctl.update_settings(user_title=t or "")
                gr.Info(f"이제 {render.josa(ctl.user_title(), ('이라고', '라고'))} 부를게요")
            except ValueError:
                gr.Warning("부르는 말은 1~10자로 적어 주세요.")
        return {title_box: ctl.user_title()}

    def on_trend(keys):
        t = ctl.trend()
        return go("trend", {plot: render.trend_figure(t, keys or []), trend_rng: None, week_md: render.week_html(t),
                              delta_plot: render.delta_figure(t),
                              trend_md: render.trend_html(t, bool(ctl.settings()["followup_enabled"]))})

    def on_zoom(op, keys, rng):
        """버튼으로 보이는 구간을 바꿈. 확대·축소는 오른쪽 끝(최근)을 고정, 이동은 구간의 절반씩."""
        t = ctl.trend()
        lo, hi = rng or (t["start"], t["end"] + timedelta(hours=12))
        width = hi - lo
        if op == "in":
            lo = hi - max(width / 2, timedelta(hours=6))
        elif op == "out":
            lo = hi - min(width * 2, timedelta(days=30))
        elif op in ("left", "right"):
            step = width / 2 if op == "right" else -width / 2
            lo, hi = lo + step, hi + step
        new = None if op == "reset" else (lo, hi)
        return {plot: render.trend_figure(t, keys or [], new), trend_rng: new}

    def on_fup(f):
        if not f:
            return go("home")
        d = ctl.followup_detail(f)
        o = d["output"]
        info = (f"<p>{widgets._kst(d['scheduled_at']):%Y-%m-%d} · {widgets.e(o.situation['issue'])}</p>"
                + "".join(f"<p>{x.rank}. {widgets.e(x.action)}</p>" for x in o.options)) if o else ""
        choices = [(f"{x.rank}. {x.action}", x.rank) for x in (o.options if o else [])] + [("안 함", 0)]
        return go("fup", {fid: f, fup_info: info, fup_q: f"### {d['question']}",
                            fup_rank: gr.update(choices=choices, value=None), fup_text: "", fup_regret: 3})

    def on_fup_save(f, rank, text, regret):
        if rank is None:
            gr.Warning("해 본 것을 골라 주세요.")
            return {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류
        if not ctl.record_followup(f, rank or None, text, int(regret)):
            return go("help")
        gr.Info("기록해 뒀어요")
        return go("home")

    def on_log():
        p = ctl.settings()
        return go("log", {retention: p.get("retention_days") or 0, export_file: gr.update(visible=False, value=None),
                          media_toggle: bool(p["media_save_enabled"]), p05: gr.update(visible=False),
                          wipe1: gr.update(visible=False), wipe2: gr.update(visible=False)})

    def on_settings():
        p = ctl.settings()
        return go("settings", {name_box: p["assistant_name"], title_box: ctl.user_title(), fup_toggle: bool(p["followup_enabled"]),
                                 proactive_set: "off" if p.get("proactive") == "off" else "some",
                                 tone_set: gr.update(visible=bool(p.get("tone_enabled")), value=p.get("tone") or "default"),
                                 **_values_ui(), **_mem_ui(), fup_confirm: gr.update(visible=False)})

    def _mem_ui() -> dict:
        items = ctl.memories()
        return {rel_md: ctl.relationship_text(), mem_toggle: bool(ctl.settings().get("memory_enabled", 1)),
                mem_items: gr.update(choices=items, value=[], label="지울 기억을 고르세요"
                                     if items else "아직 기억하는 것이 없어요")}

    def on_proactive(v):
        ctl.update_settings(proactive=v)
        gr.Info("이제 먼저 이야기를 꺼내지 않을게요." if v == "off" else "이제 하루 한 번까지 먼저 이야기를 꺼낼게요.")

    def on_mem_toggle(on):
        ctl.update_settings(memory_enabled=int(on))
        gr.Info("이제 기억을 대화에 써요." if on else "이제 기억을 쓰지 않아요. 지금 있는 기억은 지우기 전까지 남아 있어요.")
        return {mem_toggle: on}

    def on_mem_del(keys):
        if not keys:
            gr.Info("지울 기억을 먼저 골라 주세요.")
            return {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류
        near = ctl.similar_memories(keys)
        n = ctl.forget(keys)
        left = [t.partition("] ")[2] for t, k in ctl.memories() if k in near]  # 요약과 함께 지워진 일정은 빠짐
        gr.Info(f"기억 {n}개를 지웠어요. 이후 대화에 쓰지 않아요."
                + (f" 비슷한 기억이 남아 있어요: {widgets.e(', '.join(left))}. 함께 지우려면 골라서 한 번 더 눌러 주세요." if left else ""))
        return _mem_ui()

    def on_mem_del_all():
        n = ctl.forget_all()
        gr.Info(f"기억 {n}개를 모두 지웠어요." if n else "지울 기억이 없어요.")
        return _mem_ui()

    def _values_ui() -> dict:
        p = ctl.settings()
        return {values_box: gr.update(choices=ctl.value_options(), value=p["values"]),
                tag_del: gr.update(choices=p["custom_values"], value=None), tag_box: ""}

    def on_tag_add(t):
        try:
            ctl.add_value_tag(t or "")
        except ValueError as e:
            gr.Warning(f"{e}로 적어 주세요." if "1~10" in str(e) else f"{e}예요.")
            return {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류
        return _values_ui()

    def on_tag_del(t):
        if not t:
            return {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류
        ctl.remove_value_tag(t)
        return _values_ui()

    def on_wipe_start():
        n = len(ctl.list_sessions())
        if not n:
            gr.Info("지울 이야기가 없어요.")
            return {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류
        return {wipe1: gr.update(visible=True), wipe2: gr.update(visible=False),
                wipe1_md: f"**정말 모든 이야기를 지울까요?**\n\n이야기 {n}개와 거기서 나온 요약·점수·도움 안내 기록, "
                          "저장한 원본 파일까지 모두 지워져요. 되돌릴 수 없어요."}

    def on_wipe_confirm(text):
        if (text or "").strip() != DELETE_PHRASE:
            gr.Warning(f'"{DELETE_PHRASE}"를 정확히 입력해 주세요.')
            return {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류
        n = ctl.delete_all()
        gr.Info(f"이야기 {n}개를 모두 지웠어요.")
        return {**on_log(), sid: None, wipe_text: ""}

    def on_retention(d):
        ctl.update_settings(retention_days=int(d or 0))
        gr.Info(f"다음에 앱을 열 때부터 마지막 대화 뒤 {d}일이 지난 말을 지워요." if d else "이제 자동으로 지우지 않아요.")
        return {retention: d}

    def on_export():
        import tempfile
        from pathlib import Path
        path = ctl.export_json(Path(tempfile.mkdtemp()) / f"sojeol_data_{time.strftime('%y%m%d_%H%M')}.json")
        gr.Info("아래에 생긴 파일을 누르면 저장돼요.")
        return {export_file: gr.update(visible=True, value=str(path))}

    def on_name(n):
        if (n or "").strip() != ctl.assistant_name():
            try:
                ctl.update_settings(assistant_name=n)
                gr.Info("이름을 바꿨어요")
            except ValueError:
                gr.Warning("이름은 1~10자로 적어 주세요.")
        return {name_box: ctl.assistant_name(), head: head_view(about=True)}

    def on_fup_toggle(on):
        if on:
            ctl.update_settings(followup_enabled=1)
            return {fup_confirm: gr.update(visible=False)}
        return {fup_confirm: gr.update(visible=True)}

    def on_fup_off(yes):
        if yes:
            ctl.update_settings(followup_enabled=0)
        return {fup_confirm: gr.update(visible=False), fup_toggle: not yes}

    def on_values(v):
        if len(v) > 2:
            gr.Warning("중시하는 가치는 2개까지 고를 수 있어요.")
            v = v[:2]
        ctl.update_settings(values=v)
        return {values_box: v}

    def on_media_toggle(on):
        if on and not ctl.settings()["media_save_enabled"]:
            return {p05: gr.update(visible=True)}
        if not on and ctl.settings()["media_save_enabled"]:
            ctl.update_settings(media_save_enabled=0)
            gr.Info("이제부터 저장하지 않아요. 이미 저장한 파일은 이 PC의 앱 폴더에 남아 있어요.")
        return {sid: gr.skip()}  # 빈 dict는 Gradio가 값 1개로 봐서 오류

    def on_p05(yes):
        ctl.update_settings(media_save_enabled=int(yes))
        return {p05: gr.update(visible=False), media_toggle: yes}

    tab_now.click(on_now, [sid, med_cat], ALL)
    tab_log.click(on_log, None, ALL)
    tab_us.click(on_settings, None, ALL)
    new_btn.click(lambda: go("home", hello()), None, ALL)
    for trig, src, answer, more in (
            (box.submit, box, on_reply, []), (send.click, box, on_reply, []),
            *((b.click, b, lambda s, t, ks, i=i: on_reply(s, t, ks[i] if i < len(ks) else None), [chip_kinds]) for i, b in enumerate(chip_btns))):
        sent = trig(can_send, [src, to_send], None, show_progress="hidden", queue=False)
        sent.failure(on_blocked, [src, to_send], None, show_progress="hidden")  # 큐를 거쳐야 안내가 화면에 뜸
        answered = sent.success(on_user, [src, sid, greet, studio], [*ALL, to_send], show_progress="hidden", queue=False).then(
            answer, [sid, to_send, *more], reply, show_progress="hidden")
        shown = answered.then(show, [reply, sid, where, box], ALL, show_progress="hidden")  # 답이 온 순간의 대화와 화면을 다시 읽음
        for ended in (answered.failure, shown.failure, shown.then):  # 오류로 끝나면 .then은 불리지 않음. 그때도 다음 글을 보낼 수 있게 비움
            ended(lambda: ("", None), None, [to_send, reply], show_progress="hidden", queue=False)
    mic.stop_recording(_need, mic, None, show_progress="hidden", queue=False).success(
        on_audio, [mic, sid, box], [box, mic, sid], show_progress="minimal")
    attach.upload(_need, attach, None, show_progress="hidden", queue=False).success(
        on_file, attach, ALL, show_progress="hidden").then(None, None, None, js=SEE_CARD)
    for cam in (cam_img, cam_vid):  # 촬영본을 지울 때(None)도 change가 불리므로 걸러 냄
        cam.change(_need, cam, None, show_progress="hidden", queue=False).success(
            lambda f: on_file(f, True), cam, ALL, show_progress="hidden").then(None, None, None, js=SEE_CARD)
    p04_yes.click(on_consent, [pending, sid, greet], [photo, *ALL], show_progress="hidden").then(
        show, [photo, sid, where], ALL, show_progress="hidden").then(lambda: None, None, photo, show_progress="hidden", queue=False)
    p04_no.click(on_refuse, pending, [pending, p04, cam_img, cam_vid], show_progress="hidden")
    end_btn.click(on_quit, [sid], ALL)
    goal_btn.click(on_end, sid, [*ALL, sorted_], show_progress="hidden").then(
        show_sorted, [sorted_, sid, where], ALL, show_progress="hidden")
    help_back.click(on_help_back, sid, ALL)
    fa_btn.click(on_false_alarm, sid, None)
    tone_yes.click(lambda: on_tone_offer(True), None, ALL)
    tone_no.click(lambda: on_tone_offer(False), None, ALL)
    for r_ in (tone_chat, tone_set):
        r_.input(on_tone, r_, ALL)
    retention.input(on_retention, retention, ALL)
    mem_toggle.input(on_mem_toggle, mem_toggle, ALL)
    mem_del.click(on_mem_del, mem_items, ALL)
    mem_del_all.click(on_mem_del_all, None, ALL,
                      js="() => { if (!confirm('기억을 모두 지울까요? 되돌릴 수 없어요.')) throw new Error('취소'); }")
    export_btn.click(on_export, None, ALL)
    notif_btn.click(None, js="""() => { if (!('Notification' in window)) { alert('이 브라우저는 알림을 지원하지 않아요.'); return; }
      Notification.requestPermission().then((p) => alert(p === 'granted' ? '알림을 허용했어요. 점검할 때가 되면 알려 드릴게요.'
        : '알림이 꺼져 있어요. 브라우저 주소창 왼쪽 설정에서 바꿀 수 있어요.')); }""")
    nav.nav_back(on_back, [sid, dev_ok, med_cat], ALL)
    med_btn.click(on_med, med_cat, ALL)
    help_body_back.click(on_now, [sid, med_cat], ALL)
    for box_, save in ((name_box, on_name), (title_box, on_user_title)):
        box_.submit(save, box_, ALL)
        box_.blur(save, box_, ALL, show_progress="hidden")
    LIST_IN = [list_nonce, sort_by, sid, list_n]
    list_nonce.change(refresh, LIST_IN, topics, show_progress="hidden", queue=False)
    sort_by.input(refresh, LIST_IN, topics, show_progress="hidden", queue=False)
    topics.t_more(lambda n: n + widgets.PAGE, list_n, list_n, show_progress="hidden", queue=False).then(
        refresh, LIST_IN, topics, show_progress="hidden", queue=False)
    topics.t_pick(on_pick, None, ALL)
    topics.t_rename(on_rename, None, ALL)
    topics.t_remove(on_delete, sid, ALL)
    nav_dev.click(on_dev, dev_ok, ALL)
    dev_refresh.click(on_dev, dev_ok, ALL)
    dev_enter.click(on_dev_login, dev_pw, ALL)
    dev_pw.submit(on_dev_login, dev_pw, ALL)
    dev_lock.click(lambda: {**on_dev(False), dev_ok: False}, None, ALL)
    pw_save.click(on_pw_change, [dev_ok, pw_cur, pw_new, pw_new2], [dev_login_md, pw_cur, pw_new, pw_new2])
    # 잠긴 상태에서 숨은 버튼이 불려도 아무것도 내주지 않음
    dev_ping.click(lambda ok: devconsole.ping() if ok else "", dev_ok, dev_ping_md)
    dev_load.click(lambda ok, f, w: devconsole.tail(f, word=w) if ok else "", [dev_ok, dev_file, dev_word], dev_log,
                   show_progress="hidden")
    dev_word.submit(lambda ok, f, w: devconsole.tail(f, word=w) if ok else "", [dev_ok, dev_file, dev_word], dev_log,
                    show_progress="hidden")
    nav_trend.click(on_trend, chips, ALL)
    chips.change(on_trend, chips, ALL)
    for b, op in ((z_left, "left"), (z_in, "in"), (z_out, "out"), (z_right, "right"), (z_reset, "reset")):
        b.click(lambda k, r, op=op: on_zoom(op, k, r), [chips, trend_rng], [plot, trend_rng], show_progress="hidden")
    fup_card.click(on_fup, fid, ALL)
    fup_save.click(on_fup_save, [fid, fup_rank, fup_text, fup_regret], ALL)
    fup_toggle.input(on_fup_toggle, fup_toggle, ALL)
    proactive_set.input(on_proactive, proactive_set, None)
    fup_off_yes.click(lambda: on_fup_off(True), outputs=ALL)
    fup_off_no.click(lambda: on_fup_off(False), outputs=ALL)
    values_box.input(on_values, values_box, ALL)
    media_toggle.input(on_media_toggle, media_toggle, ALL)
    p05_yes.click(lambda: on_p05(True), outputs=ALL)
    p05_no.click(lambda: on_p05(False), outputs=ALL)
    tag_add.click(on_tag_add, tag_box, ALL)
    tag_box.submit(on_tag_add, tag_box, ALL)
    tag_del_btn.click(on_tag_del, tag_del, ALL)
    wipe_btn.click(on_wipe_start, None, ALL)
    wipe1_no.click(lambda: {wipe1: gr.update(visible=False)}, None, ALL)
    wipe1_yes.click(lambda: {wipe1: gr.update(visible=False), wipe2: gr.update(visible=True), wipe_text: ""}, None, ALL)
    wipe2_no.click(lambda: {wipe2: gr.update(visible=False), wipe_text: ""}, None, ALL)
    wipe2_yes.click(on_wipe_confirm, wipe_text, ALL)
    wipe_text.submit(on_wipe_confirm, wipe_text, ALL)
    def on_load():
        n = ctl.apply_retention()  # 보관 기간이 지난 대화 원문 정리
        if n:
            gr.Info(f"보관 기간이 지난 이야기 {n}개에서 주고받은 말을 지웠어요. 고민을 정리할 때 만든 요약은 남아 있어요.")
        return go("home", hello())

    def settle():
        """첫 장을 먼저 보여 주고 뒤에서: 30분 넘게 멈춘 대화와 실패했던 마무리 처리(FR-CONV-02·03), 오늘의 한 소절(FR-AUTO-03)."""
        for job in (ctl.close_stale, ctl.make_work_note):
            try:
                job()
            except Exception:  # 부가 처리: 실패해도 첫 장은 그대로
                log.exception("앱을 연 뒤 정리 실패")

    def late_home(name, said):
        """정리가 끝난 뒤에도 첫 장이면 새로 생긴 작업 노트와 먼저 건넬 말을 놓음."""
        return {sid: gr.skip()} if name != "home" else {**note_upd(), **({} if said else hello())}

    demo.load(on_load, outputs=ALL).then(settle, None, None, show_progress="hidden").then(
        late_home, [where, greet], ALL, show_progress="hidden")


def launch_opts(env=os.environ) -> dict:
    """실행 주소. 기본은 이 PC만(127.0.0.1). 휴대폰 접속은 mobile/serve_lan.ps1이 SOJEOL_HOST=0.0.0.0과
    자체 서명 인증서(HTTPS)를 넣어 줌. 휴대폰 브라우저는 HTTPS여야 마이크·카메라를 허락함."""
    o = {"server_name": env.get("SOJEOL_HOST", "127.0.0.1"), "server_port": int(env.get("SOJEOL_PORT", 7860))}
    if env.get("SOJEOL_CERT"):
        o |= {"ssl_certfile": env["SOJEOL_CERT"], "ssl_keyfile": env["SOJEOL_KEY"], "ssl_verify": False}
    return o


def main():
    # run_history=False: Gradio 기본값은 대화 화면을 브라우저 저장소에 따로 쌓아, 앱의 삭제·보관 기간이 닿지 않음. 이미 쌓인 것은 NAV_JS가 지움
    demo.launch(**launch_opts(), css=look.CSS + render.CSS + widgets.CSS, head=look.HEAD, theme=look.theme(), favicon_path=look.FAVICON,
                run_history=False, footer_links=[])


if __name__ == "__main__":
    main()
