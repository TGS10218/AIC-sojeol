"""개발자 콘솔 마음 추이(T01)·대화 화면 보조 렌더링. 추이 → Plotly·HTML."""
import re
from datetime import datetime, timedelta
from html import escape as e

import plotly.graph_objects as go

from sojeol.core.models import EMOTIONS, MSG_03
from sojeol.ui.widgets import WEEK, _kst

INDEX = {"depression_score": "우울도", "anxiety_score": "불안도", "stress_score": "스트레스 지수",
         "insomnia_score": "수면 불편도", "wellbeing_score": "웰빙 지수"}
EMO_COUNT_NOTE = (f"이 앱은 감정을 {len(EMOTIONS)}가지로 구분해요 ({', '.join(EMOTIONS)}). "
                  "여기에는 그중 지난 7일 대화에서 나온 감정만 보여요.")


def josa(word: str, pair: str | tuple[str, str] = "이가") -> str:
    """받침이 있으면 pair[0], 없으면 pair[1]을 붙임 (설정에서 바꾼 이름에 조사 맞추기)."""
    c = ord(word[-1]) - 0xAC00 if word else -1
    return word + (pair[0] if 0 <= c < 11172 and c % 28 else pair[1])


SESSION_COLORS = ("#1F5049", "#C2622D", "#4A6FA5", "#7A2F55", "#96790F", "#2F8F80", "#53469A", "#B8506E")  # 종이 바탕 대비 3:1 이상, 이웃 색은 색약에서도 구별

CHART = dict(template="none", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="#FBF6EC", colorway=SESSION_COLORS, font=dict(color="#2B2118"))


def trend_figure(t: dict, keys: list[str], rng: tuple | None = None) -> go.Figure:
    """세션마다 점 하나 (분석 시각). x축 눈금은 하루 단위. rng가 있으면 그 구간만 보임."""
    fig = go.Figure()
    pts = t["points"]
    for k in keys:
        # 점끼리 잇지 않음: 감정은 분석과 분석 사이에도 계속 바뀌므로 선은 없던 흐름을 지어냄 (MVP v0.7.0)
        fig.add_trace(go.Scatter(x=[p["at"] for p in pts], y=[p[k] for p in pts], mode="markers",
                                 marker=dict(size=11, line=dict(width=1, color="#fff")),
                                 name=INDEX[k], text=[p["title"] for p in pts],
                                 hovertemplate="%{text}<br>%{x|%m/%d %H:%M}<br>" + INDEX[k] + " %{y:.0f}<extra></extra>"))
    lo, hi = rng or (t["start"], t["end"] + timedelta(hours=12))  # 방금 분석한 점이 오른쪽 끝에 잘리지 않게
    fig.update_layout(**CHART, xaxis=dict(type="date", range=[lo, hi], dtick=86400000, tickformat="%m/%d", gridcolor="#CDBB9C"),
                      yaxis=dict(range=[0, 100], title="0~100", fixedrange=True, gridcolor="#CDBB9C"), height=320,
                      margin=dict(l=40, r=10, t=30, b=30), legend=dict(orientation="h"),
                      title=f"최근 7일, 대화를 분석한 순간마다 한 점 ({MSG_03})", dragmode="pan",  # 끌면 좌우 이동 (터치도 같음)
                      modebar=dict(remove=["zoom", "pan", "select", "lasso", "zoomIn", "zoomOut", "autoScale",
                                           "resetScale"]))  # 사진 저장(카메라)만 남김
    return fig


def delta_figure(t: dict) -> go.Figure:
    """어제 대비·지난주 대비 증감 막대 (0 위아래). 색은 좋아진 쪽 초록, 나빠진 쪽 빨강 (웰빙만 오르면 좋음)."""
    fig = go.Figure()
    names = list(INDEX.values())
    for label, key, pattern in (("어제 대비", "vs_yesterday", ""), ("지난주 대비", "vs_week", "/")):
        d = t.get(key)
        if not d:
            continue
        ys = [d[k] for k in INDEX]
        good = [(v > 0) == (k == "wellbeing_score") for k, v in zip(INDEX, ys)]
        colors = ["#8A7455" if v == 0 else "#2C6A60" if g else "#A8321F" for v, g in zip(ys, good)]
        fig.add_trace(go.Bar(x=names, y=ys, name=label, text=[f"{v:+d}" for v in ys], textposition="outside",
                             marker=dict(color=colors, pattern=dict(shape=pattern)),
                             hovertemplate="%{x} " + label + " %{y:+d}<extra></extra>"))
    top = max([abs(y) for tr in fig.data for y in tr.y] + [10])
    fig.update_layout(**CHART, barmode="group", height=280, margin=dict(l=40, r=10, t=30, b=30), legend=dict(orientation="h"),
                      yaxis=dict(range=[-top * 1.3, top * 1.3], zeroline=True, zerolinewidth=2, title="점수 변화", gridcolor="#CDBB9C",
                                 fixedrange=True), xaxis=dict(fixedrange=True),
                      title="어제·지난주 대비 (초록 좋아짐, 빨강 나빠짐, 빗금은 지난주 대비)")
    if not fig.data:
        fig.add_annotation(text="비교할 기록이 쌓이면 보여 드릴게요 (어제와 오늘, 또는 지난주와 이번 주 기록 필요)",
                           showarrow=False, x=0.5, y=0.5, xref="paper", yref="paper")
        fig.update_layout(xaxis=dict(visible=False), yaxis=dict(visible=False), height=140)
    fig.update_layout(modebar=dict(remove=["zoom", "pan", "select", "lasso", "zoomIn", "zoomOut", "autoScale", "resetScale"]))
    return fig


def week_html(t: dict) -> str:
    """주간 마음 요약 카드."""
    w = t.get("week") or {}
    if t["empty"]:
        return "<div class='week'><b>이번 주 요약</b><p>기록이 쌓이면 마음 흐름을 보여 드릴게요.</p></div>"
    vs = t.get("vs_week")
    best = ""
    if vs:
        k = max(INDEX, key=lambda k: vs[k] if k == "wellbeing_score" else -vs[k])  # 가장 좋아진 지수
        improved = vs[k] > 0 if k == "wellbeing_score" else vs[k] < 0
        best = f"<span>지난주보다 가장 좋아진 것 <b>{INDEX[k]} {vs[k]:+d}</b></span>" if improved else ""
    return ("<div class='week'><b>이번 주 요약 (최근 7일)</b><div class='wk'>"
            f"<span>대화 <b>{w.get('sessions', 0)}개</b></span>"
            f"<span>가장 많이 느낀 감정 <b>{e(w.get('top_emotion') or '-')}</b></span>"
            f"<span>해 본 추천 <b>{w.get('done', 0)}개</b></span>{best}</div></div>")


def trend_html(t: dict, followup_on: bool) -> str:
    if t["empty"]:
        return ""
    parts = ["<h3>7일 감정 분포 <small class='note'>색은 대화마다 달라요</small></h3>", f"<p class='note'>{EMO_COUNT_NOTE}</p>"]
    pts = t["points"]
    color = {p["sid"]: SESSION_COLORS[i % len(SESSION_COLORS)] for i, p in enumerate(pts)}
    total = sum(v for p in pts for v in p["mix"].values()) or 1
    by_emo: dict[str, list[tuple[str, float]]] = {}
    for p in pts:
        for emo, v in p["mix"].items():
            by_emo.setdefault(emo, []).append((p["sid"], v / total))
    for emo, segs in sorted(by_emo.items(), key=lambda kv: -sum(v for _, v in kv[1])):  # 측정된 감정은 모두 보임
        share = sum(v for _, v in segs) * 100
        bar = "".join(f"<span class='seg-s' style='width:{v * 100:.2f}%;background:{color[sid]}'></span>"
                      for sid, v in segs)
        parts.append(f"<div class='bar'><span class='bl'>{e(emo)} <b class='pt'>{share:.0f}%</b></span>"
                     f"<span class='bt stack'>{bar}</span></div>")
    parts.append("<div class='legend'>" + "".join(
        f"<span><i style='background:{color[p['sid']]}'></i>{e(p['title'])} · {p['at']:%m/%d %H:%M}</span>"
        for p in pts) + "</div>")
    parts.append("<h3>해 본 추천 <small class='note'>v0.17 결과 화면에서 ✓ 해봤어요를 누른 기록 (지금은 새로 쌓이지 않음)</small></h3>")
    done = t.get("done_items") or []
    parts.append("<ul class='done'>" + "".join(f"<li>✓ {e(r['action'])} <small>{e(r['title'] or '')} · {_kst(r['done_at']):%Y-%m-%d}</small></li>"
                                                for r in done) + "</ul>" if done else "<p class='note'>아직 없어요.</p>")
    if followup_on:
        parts.append("<h3>사후 점검 결과</h3>")
        rows = t["followups"]
        if not rows:
            parts.append("<p>아직 완료한 점검이 없어요.</p>")
        for r in rows:
            parts.append(f"<p>{_kst(r['done_at']):%Y-%m-%d} · {e(r['action'] or '실행 안 함')} · 후회 정도 {r['regret_level']}/5</p>")
    return "<div class='t01'>" + "".join(parts) + "</div>"


CSS = """
.src {font-size:.8rem; color:var(--soft); margin:.4rem 0 1rem}
.msg01, .msg01 * {margin:0 !important; font-size:.78rem !important; color:var(--soft) !important}
.e01, .e01 * {color:var(--cream) !important} .e01 {font-size:1.05rem; line-height:1.65}
.note, .note p {color:var(--soft); font-size:.88rem; line-height:1.6}
.bar {display:flex; align-items:center; gap:.6rem; margin:.3rem 0}
.bar .bl {width:9rem} .bar .bt {flex:1; height:.7rem; background:var(--leaf); overflow:hidden}
.bar .bf {display:block; height:100%} .bar .bv {width:2.5rem; text-align:right}
"""

CSS += """
.busy {margin:0 40px 0 124px; padding:.2rem 0; color:var(--ink)}
.busy b {display:block; font-size:1.02rem} .busy small {color:var(--soft) !important}
.busy .steps {display:flex; gap:6px; margin-top:.6rem} .busy .steps i {flex:1; height:4px; background:var(--rule)} .busy .steps i.on {background:var(--jade)}
@media (max-width:900px), (max-aspect-ratio:11/10) {.busy {margin:0 18px 0 82px}}
"""

BUSY_STEPS = ("위기 신호 다시 확인", "대화 정리 (사실·감정·쟁점·목표)", "추천 항목 만들고 순위 매기기")


# 소절이 반응 상태 (F11 M4, FR-CMP-06): 그림의 얼굴은 그대로 두고 작업실 소품 그림과 글로 상태를 알림
MOOD_LABEL = {"listen": "듣는 중", "curious": "궁금해요", "think": "정리 중", "worry": "걱정돼요", "glad": "반가워요", "smile": "웃는 중"}
FACE = {"curious": "궁금해하는", "think": "생각하는", "worry": "걱정하는", "glad": "반기는", "smile": "웃는", "listen": "듣는"}
FACES = [f"{m}_{i}" for m in FACE for i in range(1, 9) if (m, i) != ("listen", 1)]  # 표정 그림. 듣는 중 1은 원래 그림이라 없음
_PROP = {
    "listen": '<path d="M9 23v-4a11 11 0 0 1 22 0v4"/><rect x="7" y="22" width="6" height="9" rx="3"/><rect x="27" y="22" width="6" height="9" rx="3"/>',  # 헤드폰
    "curious": '<path d="M15 15a5 5 0 1 1 7 5c-1.5.7-2 1.6-2 3"/><path d="M20 28.5v.1"/>',  # 물음표
    "think": '<path d="M11 29l2-6 12-12 4 4-12 12z"/>',  # 연필
    "worry": '<path d="M10 17h16v6a7 7 0 0 1-7 7h-2a7 7 0 0 1-7-7zM26 19h2a3 3 0 0 1 0 6h-2.5M15 13v-3M21 13v-3"/>',  # 따뜻한 머그
    "glad": '<path d="M16 27V13l12-3v14"/><circle cx="13" cy="27" r="3"/><circle cx="25" cy="24" r="3"/>',  # 음표
    "smile": '<path d="M20 7v4M12 22l4-11h8l4 11zM9 28l3-2M31 28l-3-2M20 27v5"/>',  # 켜진 스탠드
}


FIRST_LINE = "오늘 하루에서 기억에 남은 장면 하나만 적어 주세요."  # 먼저 꺼낼 이야기가 없는 날 첫 장의 한마디


def head_html(name: str, mood: str | None = None, about: bool = False) -> str:
    """그림 위 이름: "AI 이름"(AI 표식 상시, FR-SAFE-03)과 반응 상태. 위기 이력 대화는 이름만. about: 첫 장의 소개."""
    more = ""
    if about:
        more = "<p>밤마다 노래를 만드는 가상 캐릭터예요. 실제 사람이 아니에요.</p>"
    elif mood in _PROP:
        more = ('<small><svg viewBox="0 0 40 40" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" '
                f'stroke-linejoin="round">{_PROP[mood]}</g></svg>{MOOD_LABEL[mood]}</small>')
    return f'<div class="sign"><h2>AI {e(name)}</h2>{more}</div>'


def studio_html(calm: bool, face: str | None = None, was: str = "") -> str:
    """화면 뒤 그림과 소절이의 표정. calm(의존 높음·최근 위기 이력·위기 안내)이면 사람이 없는 책상.
    was(직전에 보이던 그림)를 주면 그 표정이 뚝 끊기지 않고 서서히 풀림."""
    if calm:
        return '<div class="studio calm" role="img" aria-label="밤 작업실의 빈 책상 그림"></div>'
    look = f", {FACE[face.split('_')[0]]} 얼굴" if face else ""
    layer = f'<i class="face face-{face}"></i>' if face in FACES else ""
    old = re.search(r'class="face face-(\w+)"', was or "")
    if old and old[1] in FACES and not layer:
        layer = f'<i class="face face-{old[1]} gone"></i>'
    return (f'<div class="studio" role="img" aria-label="밤 작업실에서 악보를 쓰는 소절이{look}. AI 캐릭터 그림">{layer}<span class="tag" aria-hidden="true">'
            'AI 캐릭터 그림</span></div>')


def says_html(text: str | None = None) -> str:
    """첫 장: 오늘 날짜와 소절이의 한마디. text가 없으면 늘 있는 한마디."""
    d, text = _kst(None), text or FIRST_LINE
    return (f"<p class='day'>{d.month}월 {d.day}일 {WEEK[d.weekday()]}요일</p>"
            f"<h1 class='says{' long' if len(text) > 45 else ''}'>{e(text)}</h1>")


def note_html(n: dict | None, name: str) -> str:
    """소절이 작업 노트 (FR-AUTO-03): 오늘 만든 한 소절을 오선 아래에. 오선은 장식이고 가락이 아님."""
    return (f'<div class="tune"><div class="staff"></div><p>{e(n["line"])}</p><small>{e(name)}의 오늘 작업 노트 〈{e(n["title"])}〉</small></div>'
            if n else "")


def busy_html(step: str, sec: int) -> str:
    """세션 분석 진행 표시. 몇 초마다 다시 그려 멈춘 게 아님을 보여 줌."""
    n = BUSY_STEPS.index(step) + 1 if step in BUSY_STEPS else 0
    bars = "".join(f'<i class="{"on" if i < n else ""}"></i>' for i in range(len(BUSY_STEPS)))
    return (f'<div class="busy" role="status" aria-live="polite"><b>{n}/{len(BUSY_STEPS)} {e(step)}</b>'
            f'<small>{sec}초째 정리하고 있어요. 보통 1분 안팎 걸리니 창을 닫지 말고 기다려 주세요.</small>'
            f'<div class="steps">{bars}</div></div>')

CSS += """
.zoombar {justify-content:center; gap:.4rem !important; flex-wrap:wrap !important}
.bar .bt.stack {display:flex} .bar .bt.stack .seg-s {display:block; height:100%}
.t01 .legend {display:flex; flex-wrap:wrap; gap:.3rem .9rem; font-size:.8rem; margin:.4rem 0}
.t01 .legend i {display:inline-block; width:.7rem; height:.7rem; margin-right:.3rem}
.bar.bd {margin:-.1rem 0 .7rem} .bar .bdt {flex:1; text-align:center; font-size:.78rem; line-height:1.4}
.dev table {border-collapse:collapse; width:100%; font-size:.82rem; margin:.3rem 0 1rem}
.dev th, .dev td {border-bottom:1px solid var(--rule); padding:.3rem .5rem; text-align:left; vertical-align:top}
.dev .kpi {display:flex; flex-wrap:wrap; gap:.6rem 2rem; margin:.4rem 0 1rem}
.dev .kpi div {min-width:7rem}
.dev .kpi b {display:block; font-size:1.2rem} .dev .ok {color:var(--jade)} .dev .bad {color:var(--danger)}
.dev pre {max-height:260px; overflow:auto; font-size:.75rem; background:var(--leaf); padding:.6rem; border-radius:4px}
"""

# 주간 요약, 연락처 버튼, 위기 안내, 오프라인 띠
CSS += """
.bar .bl {width:11rem} .bar .pt {color:var(--jade); margin-left:.2rem; white-space:nowrap}
.bar .bdt {display:flex; flex-direction:column; gap:.1rem} .bar .bdt .talk-n {font-size:.85rem}
.week {margin:.3rem 0 .6rem} .week .wk {display:flex; flex-wrap:wrap; gap:.4rem 1.2rem; margin-top:.3rem; font-size:.9rem}
.t01 ul.done {padding-left:1rem} .t01 ul.done small {color:var(--soft)}
.tel {display:flex; flex-direction:column; gap:.5rem; margin:.6rem 0}
.tel a {display:flex; flex-wrap:wrap; align-items:center; gap:.1rem .8rem; padding:.8rem 1rem; border-radius:4px; text-decoration:none !important;
  background:var(--paper); font-size:1.05rem} .tel a b {font-size:1.6rem; min-width:8.6rem; text-align:left} .tel a span {flex:1 1 13rem; text-align:left} .tel small {font-size:.9rem}
.tel a, .tel a * {color:var(--ink) !important}
.tel a.red {background:var(--danger)} .tel a.red, .tel a.red * {color:#fff !important}
.eg section {margin:1rem 0} .eg h3 {margin:0 0 .3rem; color:#FFB4A6 !important} .eg h4 {margin:.6rem 0 .2rem} .eg ul {margin:.2rem 0; padding-left:1.2rem}
.eg li {margin:.2rem 0; line-height:1.55}
/* 위기·응급 안내: 노트를 덮고 밤 바탕으로. 종이색 전화 버튼이 가장 밝음 */
.help {--body-text-color:var(--cream); --soft:var(--dim); --jade:var(--celadon); --leaf:#223244; --link-text-color:var(--celadon);
  --button-secondary-text-color:var(--cream); --button-secondary-text-color-hover:var(--cream); --button-secondary-border-color:#71879D;
  background:var(--night); color:var(--cream); border-radius:2px 10px 10px 2px}
.help h2, .help h3, .help h4, .help li, .help p {color:var(--cream)}
.offline {position:fixed; top:0; left:0; right:0; z-index:100; background:var(--lamp); color:var(--ink); text-align:center;
  padding:.4rem; font-size:.9rem}
"""


# MVP v0.9.1 긴급 연락망 안내 (몸 응급 증상 분류별). 공공기관 공개 자료에 있는 내용만 옮김, 진단 아님 (PRD §9-7)
KDCA = ("질병관리청, 뇌졸중·심근경색 조기증상과 대처 (2026-02-10)", "https://www.kdca.go.kr/bbs/kdca/42/310061/artclView.do")
SRC_119 = [("정책브리핑, 119 신고 요령", "https://www.korea.kr/news/policyNewsView.do?newsId=148929801"),
           ("행정안전부, 119 신고 방법", "https://www.mois.go.kr/chd/sub/a06/rescue/screen.do")]
EMERGENCY_GUIDE = {  # 분류: (이런 증상이면, 지금 할 일, 하지 말 일, 출처)
    "가슴·호흡": (["가슴이 심하게 아프거나 짓누르는 느낌이 들어요", "턱·목·등이 심하게 아프거나 답답해요",
                 "갑자기 숨이 차거나 숨쉬기 힘들어요", "팔이나 어깨가 아프거나 불편해요"],
                ["바로 119에 전화해 주세요. 심근경색은 빨리 치료할수록 결과가 좋아요.",
                 "가족이 올 때까지 기다리지 말고 먼저 신고해 주세요."],
                ["직접 운전해서 병원에 가지 마세요."], [KDCA]),
    "뇌·의식": (["한쪽 얼굴·팔·다리에 힘이 빠지거나 감각이 이상해요", "말이 어눌해지거나 남의 말을 이해하지 못해요",
               "한쪽 눈이 안 보이거나 시야가 절반쯤 가려져요, 물체가 두 개로 보여요",
               "어지럽고 균형을 잡기 어려워요", "겪어 본 적 없는 심한 두통이 있어요"],
              ["바로 119에 전화해 주세요. 뇌졸중은 빨리 치료할수록 후유증이 줄어요.",
               "증상이 처음 나타난 시각을 기억해 두었다가 구급대원에게 알려 주세요.",
               "가족이 올 때까지 기다리지 말고 먼저 신고해 주세요."],
              ["직접 운전해서 병원에 가지 마세요."], [KDCA]),
    "출혈·부상": (["피가 멈추지 않거나 많이 나요", "크게 다쳐서 움직이기 어려워요"],
                ["피가 많이 나면 바로 119에 전화해 주세요.",
                 "깨끗한 거즈나 헝겊을 두껍게 접어 상처 위에 대고 세게 눌러 주세요.",
                 "다친 곳을 심장보다 높게 두고 편히 누워 주세요."],
                [], [("구로구 보건소, 지혈은 이렇게 합니다", "https://www.guro.go.kr/health/contents.do?key=1464&")]),
    "중독·알레르기": (["약·세제·독성 물질을 삼켰어요", "무언가를 먹거나 닿은 뒤 숨쉬기 힘들거나 얼굴·입술이 부어요"],
                  ["바로 119에 전화해 주세요.",
                   "무엇을, 얼마나, 언제 먹었는지(닿았는지) 구급대원에게 알려 주세요.",
                   "먹은 약이나 물질의 통·포장을 챙겨 구급대원에게 보여 주세요."],
                  [], SRC_119),
}


def emergency_html(cat: str | None) -> str:
    """긴급 연락망 화면 본문: 감지된 분류의 증상·할 일 → 119 신고 요령 → 출처. 분류를 모르면 신고 요령만."""
    g = EMERGENCY_GUIDE.get(cat or "")
    li = lambda xs: "<ul>" + "".join(f"<li>{e(x)}</li>" for x in xs) + "</ul>"
    out = ["<div class='eg'>"]
    srcs = list(SRC_119)
    if g:
        sym, do, dont, src = g
        out.append(f"<section><h3>{e(cat)} 응급 증상</h3><p class='note'>이런 증상이 있으면 응급일 수 있어요.</p>{li(sym)}"
                   f"<h4>지금 할 일</h4>{li(do)}" + (f"<h4>하지 말 일</h4>{li(dont)}" if dont else "") + "</section>")
        srcs = src + [s for s in SRC_119 if s not in src]
    out.append("<section><h3>119에 이렇게 알려 주세요</h3>" + li([
        "먼저 환자가 있다고 말하고, 지금 있는 곳의 주소를 정확히 알려 주세요.",
        "주소를 모르면 근처 큰 건물 이름, 전봇대 번호, 엘리베이터 고유번호를 알려 주세요. 휴대폰 위치(GPS)는 켜 두세요.",
        "말하기 어려우면 119로 문자를 보내도 돼요. 주소가 보이는 사진을 붙이면 더 빨리 연결돼요. '119신고' 앱으로도 신고할 수 있어요.",
        "신고한 뒤에는 상황실 요원의 안내를 따라 주세요.",
        "누군가 위협하거나 범죄 상황이면 112에 신고해 주세요."]) + "</section>")
    out.append("<p class='note'>공공기관 자료를 옮긴 일반 안내이고, 진단이 아니에요. 증상이 애매해도 망설이지 말고 119에 전화해 주세요.</p>"
               "<p class='src'>출처: " + " · ".join(f"<a href='{e(u)}' target='_blank' rel='noopener'>{e(n)}</a>" for n, u in srcs)
               + "</p></div>")
    return "".join(out)


def tel_html(contacts: list[dict], red: bool = False) -> str:
    """누르면 휴대폰 통화 앱에 번호가 바로 들어가는 큰 버튼 (tel: 링크)."""
    return ("<div class='tel'>" + "".join(
        f"<a class='{'red' if red else ''}' href='tel:{e(c['number'])}'><b>{e(c['number'])}</b>"
        f"<span>{e(c['name'])}<br><small>{e(c.get('desc', '누르면 통화 앱에 번호가 입력돼요'))}</small></span></a>"
        for c in contacts) + "</div>")
