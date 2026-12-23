"""개발자 콘솔 마음 추이(T01)·대화 화면 보조 렌더링. 추이 → Plotly·HTML."""
from datetime import timedelta
from html import escape as e

import plotly.graph_objects as go

from sojeol.core.models import EMOTIONS, MSG_03
from sojeol.ui.widgets import _kst

INDEX = {"depression_score": "우울도", "anxiety_score": "불안도", "stress_score": "스트레스 지수",
         "insomnia_score": "수면 불편도", "wellbeing_score": "웰빙 지수"}
EMO_COUNT_NOTE = (f"이 앱은 감정을 {len(EMOTIONS)}가지로 구분해요 ({', '.join(EMOTIONS)}). "
                  "여기에는 그중 지난 7일 대화에서 나온 감정만 보여요.")


def josa(word: str, pair: str = "이가") -> str:
    """받침이 있으면 pair[0], 없으면 pair[1]을 붙임 (설정에서 바꾼 이름에 조사 맞추기)."""
    c = ord(word[-1]) - 0xAC00 if word else -1
    return word + (pair[0] if 0 <= c < 11172 and c % 28 else pair[1])


SESSION_COLORS = ("#4F46E5", "#14B8A6", "#F59E0B", "#EC4899", "#0EA5E9", "#84CC16", "#A855F7", "#F97316")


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
    fig.update_layout(xaxis=dict(type="date", range=[lo, hi], dtick=86400000, tickformat="%m/%d"),
                      yaxis=dict(range=[0, 100], title="0~100", fixedrange=True), height=320,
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
        colors = ["#9ca3af" if v == 0 else "#14B8A6" if g else "#F87171" for v, g in zip(ys, good)]
        fig.add_trace(go.Bar(x=names, y=ys, name=label, text=[f"{v:+d}" for v in ys], textposition="outside",
                             marker=dict(color=colors, pattern=dict(shape=pattern)),
                             hovertemplate="%{x} " + label + " %{y:+d}<extra></extra>"))
    top = max([abs(y) for tr in fig.data for y in tr.y] + [10])
    fig.update_layout(barmode="group", height=280, margin=dict(l=40, r=10, t=30, b=30), legend=dict(orientation="h"),
                      yaxis=dict(range=[-top * 1.3, top * 1.3], zeroline=True, zerolinewidth=2, title="점수 변화",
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
.src {font-size:.8rem; color:var(--dim); margin:.4rem 0 1rem; text-align:center}
.msg01, .msg01 * {font-size:.8rem !important; color:var(--dim) !important; text-align:center}
.e01, .care {background:#FDE7D9; border-radius:16px; padding:1rem}
.e01 .html-container {padding:0 !important} .e01 *, .care, .care * {color:#9A3412 !important}
.note, .note p {color:var(--dim); font-size:.85rem}
.bar {display:flex; align-items:center; gap:.6rem; margin:.3rem 0}
.bar .bl {width:9rem} .bar .bt {flex:1; height:.7rem; background:var(--shelf); border-radius:999px; overflow:hidden}
.bar .bf {display:block; height:100%} .bar .bv {width:2.5rem; text-align:right}
"""

CSS += """
.busy {display:flex; align-items:center; gap:1rem; padding:1rem 1.2rem; border-radius:12px;
  background:var(--shelf); color:var(--cream)}
.busy .spin {width:2rem; height:2rem; flex:none; border-radius:50%; border:4px solid var(--line);
  border-top-color:var(--lamp); animation:spin 0.9s linear infinite}
.busy b {display:block; font-size:1.05rem} .busy small {color:var(--dim) !important}
.busy .steps {display:flex; gap:.4rem; margin-top:.4rem} .busy .steps i {width:1.6rem; height:.35rem;
  border-radius:999px; background:var(--line)} .busy .steps i.on {background:var(--lamp)}
@keyframes spin {to {transform:rotate(360deg)}}
@media (prefers-reduced-motion: reduce) {.busy .spin {animation-duration:3s}}
"""

BUSY_STEPS = ("위기 신호 다시 확인", "대화 정리 (사실·감정·쟁점·목표)", "추천 항목 만들고 순위 매기기")


# 소절이 반응 상태 (F11 M4, FR-CMP-06): 초상의 얼굴은 그대로 두고 작업실 소품 그림과 글로 상태를 알림
MOOD_LABEL = {"listen": "듣는 중", "curious": "궁금해요", "think": "정리 중", "worry": "걱정돼요", "glad": "반가워요"}
_PROP = {
    "listen": '<path d="M9 23v-4a11 11 0 0 1 22 0v4"/><rect x="7" y="22" width="6" height="9" rx="3"/><rect x="27" y="22" width="6" height="9" rx="3"/>',  # 헤드폰
    "curious": '<path d="M15 15a5 5 0 1 1 7 5c-1.5.7-2 1.6-2 3"/><path d="M20 28.5v.1"/>',  # 물음표
    "think": '<path d="M11 29l2-6 12-12 4 4-12 12z"/>',  # 연필
    "worry": '<path d="M10 17h16v6a7 7 0 0 1-7 7h-2a7 7 0 0 1-7-7zM26 19h2a3 3 0 0 1 0 6h-2.5M15 13v-3M21 13v-3"/>',  # 따뜻한 머그
    "glad": '<path d="M16 27V13l12-3v14"/><circle cx="13" cy="27" r="3"/><circle cx="25" cy="24" r="3"/>',  # 음표
}


def face_html(mood: str | None, name: str, portrait: bool = True) -> str:
    """대화 머리의 초상과 반응 상태. None(위기 이력 대화)이면 그리지 않음 (Model Spec §9-2). 의존 높음이면 초상 없이 상태만."""
    if mood not in _PROP:
        return ""
    svg = (f'<svg viewBox="0 0 40 40" role="img" aria-label="{e(name)} 상태: {MOOD_LABEL[mood]}">'
           '<circle cx="20" cy="20" r="19" fill="var(--night)" stroke="var(--celadon)" stroke-width="2"/>'
           f'<g fill="none" stroke="var(--celadon)" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">{_PROP[mood]}</g></svg>')
    return f'<span class="por">{svg}</span>' if portrait else svg


def head_html(name: str, mood: str | None = None, portrait: bool = True) -> str:
    """대화 머리: 초상, "AI 이름"(AI 표식 상시, FR-SAFE-03), 상태 글. 위기 이력 대화는 이름만."""
    label = f"<small>{MOOD_LABEL[mood]}</small>" if mood in _PROP else ""
    return f'<div class="face">{face_html(mood, name, portrait)}<div><h2>AI {e(name)}</h2>{label}</div></div>'


def studio_html(calm: bool) -> str:
    """홈 첫머리 그림. calm(의존 높음·최근 위기 이력)이면 사람이 없는 창가만 작게."""
    if calm:
        return '<div class="studio calm" role="img" aria-label="밤 작업실 창가 그림"></div>'
    return ('<div class="studio" role="img" aria-label="밤 작업실에서 악보를 쓰는 소절이. AI 캐릭터 그림"><span class="tag" aria-hidden="true">'
            'AI 캐릭터</span></div>')


def note_html(n: dict | None, name: str) -> str:
    """소절이 작업 노트 (FR-AUTO-03): 오늘 만든 한 소절을 악보 종이에."""
    return (f'<div class="paper"><p class="line">{e(n["line"])}</p><small>{e(name)} 작업 노트 · 오늘의 한 소절 〈{e(n["title"])}〉</small></div>'
            if n else "")


def busy_html(step: str, sec: int) -> str:
    """세션 분석 진행 표시. 몇 초마다 다시 그려 멈춘 게 아님을 보여 줌."""
    n = BUSY_STEPS.index(step) + 1 if step in BUSY_STEPS else 0
    bars = "".join(f'<i class="{"on" if i < n else ""}"></i>' for i in range(len(BUSY_STEPS)))
    return (f'<div class="busy" role="status" aria-live="polite"><div class="spin"></div><div>'
            f'<b>분석 중이에요 · {n}/{len(BUSY_STEPS)} {e(step)}</b>'
            f'<small>{sec}초 지남 · 보통 1분 안팎 걸려요. 창을 닫지 말고 기다려 주세요.</small>'
            f'<div class="steps">{bars}</div></div></div>')

# 사이드바 대화 목록 (MVP v0.3.0)
CSS += """
.list-head {align-items:center; flex-wrap:nowrap !important}
.list-head h3 {margin:0}
.srow {gap:4px !important; flex-wrap:nowrap !important; margin:0 !important}
.sbtn {justify-content:flex-start !important; text-align:left !important; overflow:hidden; white-space:nowrap;
  text-overflow:ellipsis; display:block !important}
.sdots {font-weight:800 !important; padding:0 !important}
.smenu {border:1px solid var(--edge) !important; border-radius:10px !important; padding:.5rem !important;
  box-shadow:0 6px 18px rgba(0,0,0,.25); margin:2px 0 6px 0 !important}
.ver {margin-top:1rem; opacity:.75}
"""

# MVP v0.4.0: 로고, 페이지 제목
CSS += """
.logo {background:none !important; border:none !important; box-shadow:none !important; font-size:1.35rem !important;
  font-weight:900 !important; justify-content:flex-start !important; padding:.2rem 0 !important; letter-spacing:-.02em}
.ptitle {text-align:center} .ptitle h2 {margin:.4rem 0 .2rem}
.sort-dd input {font-size:.85rem !important; padding-right:1.6rem !important; text-overflow:ellipsis}
.list-head {gap:6px !important}
.howto {list-style:decimal; text-align:left; max-width:560px; margin:0 auto; line-height:1.8}
.howto li {margin:.1rem 0}
.zoombar {justify-content:center; gap:.4rem !important; flex-wrap:wrap !important}
"""
CSS += """
.bar .bt.stack {display:flex} .bar .bt.stack .seg-s {display:block; height:100%}
.t01 .legend {display:flex; flex-wrap:wrap; gap:.3rem .9rem; font-size:.8rem; opacity:.85; margin:.4rem 0}
.t01 .legend i {display:inline-block; width:.7rem; height:.7rem; border-radius:3px; margin-right:.3rem}
"""
CSS += """
.bar.bd {margin:-.1rem 0 .7rem} .bar .bdt {flex:1; text-align:center; font-size:.78rem; opacity:.75; line-height:1.4}
.dev table {border-collapse:collapse; width:100%; font-size:.82rem; margin:.3rem 0 1rem}
.dev th, .dev td {border-bottom:1px solid var(--border-color-primary); padding:.3rem .5rem; text-align:left; vertical-align:top}
.dev .kpi {display:flex; flex-wrap:wrap; gap:.6rem; margin:.4rem 0 1rem}
.dev .kpi div {border:1px solid var(--border-color-primary); border-radius:10px; padding:.5rem .8rem; min-width:7rem}
.dev .kpi b {display:block; font-size:1.2rem} .dev .ok {color:#14B8A6} .dev .bad {color:#F87171}
.dev pre {max-height:260px; overflow:auto; font-size:.75rem; background:var(--block-background-fill); padding:.6rem; border-radius:8px}
.devlink {background:none !important; border:none !important; box-shadow:none !important; font-size:.75rem !important;
  opacity:.85; text-decoration:underline; justify-content:flex-start !important; padding:0 !important; min-height:0 !important}
"""

# MVP v0.7.0: 대화 주제 해석, 점수 옆 표기, 왜 이 순위, 피드백 버튼, 주간 요약, 연락처 버튼, 하단 탭
CSS += """
.bar .bl {width:11rem} .bar .pt {color:var(--lamp); margin-left:.2rem; white-space:nowrap}
.bar .bdt {display:flex; flex-direction:column; gap:.1rem} .bar .bdt .talk {font-size:.85rem; opacity:1; color:var(--body-text-color)}
.week {border:1px solid var(--line); border-radius:14px; padding:.7rem 1rem; margin:.3rem 0 .6rem}
.week .wk {display:flex; flex-wrap:wrap; gap:.4rem 1.2rem; margin-top:.3rem; font-size:.9rem}
.t01 ul.done {padding-left:1rem} .t01 ul.done small {opacity:.6}
.tel {display:flex; flex-direction:column; gap:.5rem; margin:.6rem 0}
.tel a {display:flex; flex-wrap:wrap; align-items:center; gap:.1rem .8rem; padding:.8rem 1rem; border-radius:14px; text-decoration:none !important;
  background:var(--paper); font-size:1.05rem} .tel a b {font-size:1.6rem; min-width:8.6rem; text-align:left} .tel a span {flex:1 1 13rem}
.tel a, .tel a * {color:var(--ink) !important}
.eg section {border:1px solid var(--border-color-primary); border-radius:14px; padding:.8rem 1rem; margin:.6rem 0}
.eg h3 {margin:0 0 .3rem; color:#FFB4A6} .eg h4 {margin:.6rem 0 .2rem} .eg ul {margin:.2rem 0; padding-left:1.2rem}
.eg li {margin:.2rem 0; line-height:1.55} .eg .src {font-size:.8rem; opacity:.8}
.tel a.red {background:#B91C1C} .tel a.red, .tel a.red * {color:#fff !important} .tel a span {text-align:left} .tel small {font-size:.9rem}
.tabbar {display:none !important}
@media (max-width: 768px) {
  .tabbar {display:flex !important; position:fixed; left:0; right:0; bottom:0; z-index:50; gap:0 !important;
    background:var(--background-fill-primary); border-top:1px solid var(--border-color-primary); padding:.3rem !important}
  .tabbar button {flex:1; min-width:0 !important; font-size:.78rem !important; padding:.4rem .2rem !important}
  .gradio-container {padding-bottom:4.5rem !important}
  /* 휴대폰 기준 폭 360px (StatCounter 2026 모바일 해상도 상위, 갤럭시 대부분) */
  .gradio-container {padding-left:.5rem !important; padding-right:.5rem !important}
  .chead {flex-wrap:nowrap !important; align-items:center} .chead > * {min-width:0 !important}
  .chead .ptitle {flex:1 1 auto !important} .chead button {flex:0 0 auto !important; width:auto !important; padding:.3rem .9rem !important}
  .chead .note:empty, .chead .note:has(> div:empty) {display:none}
  .chead {padding-left:.5rem}
  .cw .cs {height:calc(100dvh - 305px); min-height:220px; padding:.6rem}
  .studio {aspect-ratio:1/1; max-height:52dvh; border-radius:14px 14px 0 0; background-position:52% 30%} .studio.calm {aspect-ratio:16/9; max-height:28dvh}
  .paper .line {font-size:1.15rem} .hello h1 {font-size:1.7rem} .gradio-container main {padding-top:.5rem !important}
  .cw .m {max-width:92%}
}
.cw .m .bub {word-break:keep-all; overflow-wrap:anywhere}
.offline {position:fixed; top:0; left:0; right:0; z-index:100; background:#F59E0B; color:#111; text-align:center;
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
