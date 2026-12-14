"""결과·추이 화면 렌더링 (SB R01, R02, T01). AnalysisOutput → HTML, 추이 → Plotly."""
from datetime import timedelta
from html import escape as e

import plotly.graph_objects as go

from sojeol.core.models import EMOTION_SRC, EMOTIONS, MSG_03, MSG_04, MSG_06, AnalysisOutput
from sojeol.ui.widgets import _kst

RISK = {"low": ("낮음", "#14B8A6"), "mid": ("중간", "#F59E0B"), "high": ("높음", "#F87171")}
INDEX = {"depression_score": "우울도", "anxiety_score": "불안도", "stress_score": "스트레스 지수",
         "insomnia_score": "수면 불편도", "wellbeing_score": "웰빙 지수"}
# 지수 한 줄 설명 (진단 아님). 참고한 척도는 INDEX_SRC로 지수 묶음 아래에 한 번만 표시
INDEX_DESC = {"depression_score": "기분이 가라앉고 흥미가 줄어든 정도예요.",
              "anxiety_score": "걱정과 긴장이 쉽게 가라앉지 않는 정도예요.",
              "stress_score": "일이 버겁고 내 뜻대로 안 된다고 느끼는 정도예요.",
              "insomnia_score": "잠들거나 계속 자기 어렵고 낮에 지장이 있는 정도예요.",
              "wellbeing_score": "기분 좋고 활기 있게 지낸 정도예요. 높을수록 좋아요."}


# 점수 구간(0~19, 20~39, 40~59, 60~79, 80~100)별 한마디. {n} 점수, {t} 호칭 (MVP v0.7.0 개인화)
SCORE_TALK = {
    "depression_score": ("{n}점! 기분이 꽤 가볍게 떠 있네요. 이 흐름 그대로 가져가요, {t}!",
                         "{n}점! 살짝 처지는 날도 있지만 잘 버티고 계세요.",
                         "{n}점! 기분이 반쯤 가라앉아 있어요. 오늘은 좋아하는 일 하나를 일부러 끼워 넣어 봐요.",
                         "{n}점! 기분이 많이 가라앉아 있네요.. {t}의 흥미거리를 꼭 찾길 바랄게요, 화이팅!",
                         "{n}점! 마음이 꽤 무거운 상태예요. 혼자 버티지 말고 믿는 사람이나 전문 상담과 나눠 봐요."),
    "anxiety_score": ("{n}점! 마음이 잔잔한 편이에요. 걱정이 끼어들 틈이 별로 없네요.",
                      "{n}점! 걱정이 조금 있지만 손에 쥘 만한 크기예요.",
                      "{n}점! 걱정이 자꾸 고개를 드네요. 걱정거리를 종이에 적어 두면 머리가 한결 가벼워져요.",
                      "{n}점! 긴장이 꽤 높아요. 숨을 길게 내쉬는 것부터 해 봐요, {t}.",
                      "{n}점! 불안이 크게 올라와 있어요. 오늘은 큰 결정을 미루고 몸부터 쉬게 해 줘요."),
    "stress_score": ("{n}점! 일이 {t} 손안에 있다는 느낌이 좋네요.",
                     "{n}점! 조금 바쁘지만 아직 조절이 되는 수준이에요.",
                     "{n}점! 해야 할 일이 버겁게 느껴지기 시작했어요. 오늘 할 일을 딱 하나만 골라 봐요.",
                     "{n}점! 스트레스가 꽤 쌓였네요. {t}, 미뤄도 되는 일부터 내려놔요.",
                     "{n}점! 한계에 가까워요. 도움을 청하는 것도 실력이에요."),
    "insomnia_score": ("{n}점! 잠은 잘 챙기고 계시네요. 최고의 보약이에요.",
                       "{n}점! 가끔 뒤척이는 정도예요.",
                       "{n}점! 잠이 조금 흔들리고 있어요. 자기 전 화면 보는 시간부터 줄여 봐요.",
                       "{n}점! 잠이 많이 불편하네요. 낮잠은 짧게, 일어나는 시간은 일정하게 해 봐요.",
                       "{n}점! 잠 때문에 낮까지 지장이 커요. 오래가면 진료로 확인해 보는 걸 권해요."),
    "wellbeing_score": ("{n}점! 활기가 바닥이에요.. {t}만의 작은 즐거움 하나를 오늘 꼭 챙겨요.",
                        "{n}점! 기운이 좀 빠져 있어요. 햇볕 쬐며 10분 걷기부터 해 봐요.",
                        "{n}점! 기분도 활기도 중립이시네요. calm한 하루도 필요할 때가 있죠!",
                        "{n}점! 꽤 좋은 컨디션이에요. 이 기세로 미뤄 둔 일 하나 해치워요.",
                        "{n}점! 에너지가 넘치네요. 오늘 같은 날을 기록해 두면 힘든 날 꺼내 볼 수 있어요."),
}


def score_talk(key: str, n: int, title: str) -> str:
    return SCORE_TALK[key][min(4, max(0, int(n)) // 20)].format(n=int(n), t=title)


# 감정 27종 한 줄 설명 (LLM이 이번 대화에서 그 감정이 생긴 이유를 못 적었을 때 대신 보여 줌)
EMO_DESC = {
    "감탄": "누군가의 행동이나 능력이 대단해 보일 때 드는 감정이에요.", "흠모": "누군가를 아끼고 사랑스럽게 여기는 감정이에요.",
    "미적 감상": "아름다운 것을 보고 마음이 움직이는 감정이에요.", "즐거움": "웃기거나 재미있어서 드는 가벼운 감정이에요.",
    "분노": "부당하다고 느끼거나 방해받을 때 치미는 감정이에요.", "불안": "앞으로 일이 잘못될까 마음이 졸이는 감정이에요.",
    "경외": "크고 압도적인 것 앞에서 작아지는 듯한 감정이에요.", "어색함": "상황이나 관계가 불편하고 민망한 감정이에요.",
    "지루함": "흥미가 없고 시간이 더디게 가는 감정이에요.", "평온": "마음이 가라앉고 편안한 감정이에요.",
    "혼란": "무엇이 맞는지 몰라 갈피를 못 잡는 감정이에요.", "갈망": "무언가를 몹시 원하고 바라는 감정이에요.",
    "혐오": "싫고 밀어내고 싶은 감정이에요.", "공감의 아픔": "남이 아파하는 걸 보며 함께 아픈 감정이에요.",
    "황홀": "무언가에 푹 빠져 넋을 잃는 감정이에요.", "신남": "기대와 에너지로 들뜬 감정이에요.",
    "두려움": "위험하다고 느낄 때 몸이 움츠러드는 감정이에요.", "공포": "끔찍한 일을 보거나 떠올릴 때 드는 강한 두려움이에요.",
    "흥미": "더 알고 싶고 궁금한 감정이에요.", "기쁨": "좋은 일로 마음이 밝아지는 감정이에요.",
    "그리움": "지나간 시간이나 사람을 다시 떠올리는 감정이에요.", "안도": "걱정하던 일이 풀려 마음이 놓이는 감정이에요.",
    "설렘": "누군가에게 끌리고 두근거리는 감정이에요.", "슬픔": "잃거나 기대가 무너져 마음이 아픈 감정이에요.",
    "만족": "원하던 것을 이뤄 흡족한 감정이에요.", "성적 욕구": "성적으로 끌리는 감정이에요.",
    "놀람": "예상 못 한 일에 순간 놀라는 감정이에요.",
}
EMO_COUNT_NOTE = (f"이 앱은 감정을 {len(EMOTIONS)}가지로 구분해요 ({', '.join(EMOTIONS)}). "
                  "여기에는 그중 지난 7일 대화에서 나온 감정만 보여요.")
AXIS_LABEL = {"reversibility": "되돌릴 수 있음", "relationship": "관계에 좋음", "long_term": "1년 뒤에도 이득",
              "feasibility": "실제로 해낼 수 있음", "value_fit": "사용자 가치와 맞음"}


def to_points(mix: dict[str, float]) -> list[tuple[str, int]]:
    """비율 → 합이 정확히 100인 정수 점수, 높은 순 (최대 나머지 방식)."""
    total = sum(v for v in mix.values() if v > 0) or 1
    raw = [(k, max(v, 0) / total * 100) for k, v in mix.items()]
    pts = {k: int(v) for k, v in raw}
    for k, _ in sorted(raw, key=lambda kv: -(kv[1] - int(kv[1])))[:100 - sum(pts.values())]:
        pts[k] += 1
    return sorted(pts.items(), key=lambda kv: -kv[1])


INDEX_SRC = ("지수는 대화 속 표현을 각 척도의 문항 영역에 비춰 추정한 값이에요. "
             "참고 척도: 우울도 PHQ-9, 불안도 GAD-7, 스트레스 PSS, 수면 불편도 ISI, 웰빙 WHO-5")


def _axes(opt) -> str:
    """순위 기준: 5개 축 점수 (1~5). 접힌 제목은 AI 말투 질문 대신 건조한 안내 문구 (MVP v0.9.0 피드백)."""
    rows = "".join(f"<div class='ax'><span>{AXIS_LABEL[k]}</span><span class='axb'>"
                   + "".join(f"<i class='{'on' if i < getattr(opt.axes, k) else ''}'></i>" for i in range(5))
                   + f"</span><b>{getattr(opt.axes, k)}/5</b></div>" for k in AXIS_LABEL)
    return ("<details class='why-rank'><summary>순위 기준</summary>" + rows
            + "<p class='note'>후회 가능성 점수는 위 5개 기준에 사용자님이 중요하게 여기는 가치와 지난 점검 기록을 더해 계산해요. "
              "점수가 낮을수록 앞 순위예요. 방향이 비슷한 조언은 하나만 남겼고, 누구나 떠올릴 흔한 조언은 점수가 낮아도 뒤로 보냈어요.</p></details>")


def _fb(aid, rank: int, fb: dict) -> str:
    """좋아요·별로예요·해봤어요 버튼 (누르면 바로 저장, 다시 누르면 취소)."""
    if aid is None:
        return ""
    v, done = fb.get("vote"), fb.get("done")
    on = lambda b: " on" if b else ""
    return (f"<div class='fb' data-a='{aid}' data-r='{rank}'>"
            f"<button class='fb-up{on(v == 'up')}' aria-pressed='{str(v == 'up').lower()}'>👍 좋아요</button>"
            f"<button class='fb-down{on(v == 'down')}' aria-pressed='{str(v == 'down').lower()}'>👎 별로예요</button>"
            f"<button class='fb-done{on(done)}' aria-pressed='{str(bool(done)).lower()}'>✓ 해봤어요</button></div>")


def _option(opt, aid=None, fb: dict | None = None, demoted: bool = False) -> str:
    label, color = RISK[opt.regret_risk]
    top = opt.rank == 1
    pct = round(max(0.0, min(1.0, opt.regret_score)) * 100)
    return (f"<div class='opt{' top' if top else ''}'>"
            f"<div class='row'><span class='rank'>{opt.rank}</span><b class='act'>{e(opt.action)}</b>"
            f"<span class='badge t'>{e(opt.timing)}</span>{'<span class=rec>추천</span>' if top else ''}</div>"
            f"<div class='mind'>{e(opt.mindset)}</div>"
            f"<div class='row regret'><span class='badge' style='background:{color}'>후회 가능성 {label}</span>"
            f"<span class='gauge' role='meter' aria-valuemin='0' aria-valuemax='100' aria-valuenow='{pct}'"
            f" aria-label='후회 가능성 {pct}점'><span style='width:{pct}%;background:{color}'></span></span>"
            f"<span class='gv'>{pct}<small>/100</small></span></div>"
            f"<div class='why{' strong' if top else ''}'>{e(opt.reason)}</div>"
            f"{'<p class=demoted>점수는 낮지만 흔한 조언이라 순위를 뒤로 보냈어요.</p>' if demoted else ''}"
            f"{_axes(opt)}{_fb(aid, opt.rank, (fb or {}).get(opt.rank, {}))}</div>")


def josa(word: str, pair: str = "이가") -> str:
    """받침이 있으면 pair[0], 없으면 pair[1]을 붙임 (설정에서 바꾼 이름에 조사 맞추기)."""
    c = ord(word[-1]) - 0xAC00 if word else -1
    return word + (pair[0] if 0 <= c < 11172 and c % 28 else pair[1])


def mindset_html(o: AnalysisOutput, contacts: list[dict], fb: dict | None = None,
                 name: str = "소절이") -> tuple[str, str]:
    """R02 마인드셋 추천을 (1~2순위, 나머지)로 나눔. 사이에 "다른 대화주제도 있어" 등 버튼이 들어감."""
    summary = o.summary or f"{o.situation['issue']} {o.situation['goal']}"  # v0.7.0 이전 분석은 쟁점·목표로 대신
    top = [f"<section class='topic'><div class='topic-h'>{e(josa(name))} 해석한 이번 대화 주제</div>"
           f"<b>{e(o.title)}</b><p>{e(summary)}</p></section>"]
    if o.risk_level == "mid":  # FR-CARE-08(권유 카드)
        nums = " · ".join(f"{e(c['name'])} {e(c['number'])}" for c in contacts)
        top.append(f"<div class='care'>{MSG_04}<br><small>{nums}</small></div>")
    # 앞 순위보다 점수가 낮은(더 좋은) 항목 = 뻔한 조언이라 순위를 내린 항목 (벌점은 저장하지 않으므로 점수로 판단)
    cards = [_option(x, o.analysis_id, fb, any(y.regret_score > x.regret_score for y in o.options[:i]))
             for i, x in enumerate(o.options)]
    top += cards[:2]
    rest = cards[2:]
    rest.append(f"<p class='ev'>{e(o.evidence)} · {e(o.uncertainty)}</p>")
    if o.expert_domain != "none":  # FR-GRD-05(전문가 확인)
        rest.append(f"<p class='expert'>{MSG_06}</p>")
    s = o.situation  # 상황 정리: 접지 않고 맨 아래에 펼쳐 둠 (나중에 시각화로 키울 자리)
    rest.append(f"<section class='sit'><h3>{e(josa(name))} 정리한 상황</h3>"
                f"<p><b>사실</b> {e(', '.join(s['facts']))}</p><p><b>감정</b> {e(', '.join(s['emotions']))}</p>"
                f"<p><b>쟁점</b> {e(s['issue'])}</p><p><b>목표</b> {e(s['goal'])}</p></section>")
    return "<div class='r02'>" + "".join(top) + "</div>", "<div class='r02'>" + "".join(rest) + "</div>"


def _bar(label: str, val: float, color: str, note: str = "", desc: str = "", talk: str = "") -> str:
    """점수는 이름 바로 오른쪽("##점"). talk(점수별 한마디)와 desc(뜻)는 게이지 바로 아래, 게이지 폭 기준 가운데."""
    sub = ""
    if talk or desc:
        sub = (f"<div class='bar bd'><span class='bl'></span><span class='bdt'>"
               + (f"<b class='talk'>{e(talk)}</b>" if talk else "") + (f"<span>{e(desc)}</span>" if desc else "")
               + "</span></div>")
    return (f"<div class='bar'><span class='bl'>{e(label)}{note} <b class='pt'>{val:.0f}점</b></span>"
            f"<span class='bt'><span class='bf' style='width:{max(0, min(100, val))}%;background:{color}'></span></span>"
            f"</div>{sub}")


def status_html(o: AnalysisOutput, title: str = "사용자님") -> str:
    """R01 멘탈 스테이터스. title: 점수별 한마디에 넣을 호칭."""
    m, s = divmod(o.session.get("duration_sec", 0), 60)
    parts = [f"<p>상담 길이 {m}분 {s}초 · {o.session.get('turns', 0)}턴</p>",
             f"<h3>지수 <small class='note'>{MSG_03}</small></h3>"]
    for k, label in INDEX.items():
        v = getattr(o, k)
        parts.append(_bar(label, v, "#14B8A6" if k == "wellbeing_score" else "#4F46E5",
                          " <small>(높을수록 좋음)</small>" if k == "wellbeing_score" else "", INDEX_DESC[k],
                          score_talk(k, v, title)))
    parts.append(f"<p class='src'>{INDEX_SRC}</p>")
    parts.append("<h3>감정 비중</h3>")
    notes = o.session_report.get("emotion_notes") or {}
    for emo, pt in to_points(o.session_report["emotion_mix"]):
        parts.append(_bar(emo, pt, "#F59E0B", desc=notes.get(emo) or EMO_DESC.get(emo, "")))
    parts.append("<p class='src'>감정 비중은 모두 합쳐 100점이고, 높은 점수부터 차례로 놓았어요. "
                 f"감정은 아래 연구의 27가지 범주로 나눠요.<br>{EMOTION_SRC}</p>")
    return "<div class='r01'>" + "".join(parts) + "</div>"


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
    parts.append("<h3>해 본 추천 <small class='note'>결과 화면에서 ✓ 해봤어요를 누른 추천이에요</small></h3>")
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
.home-wrap {display:flex; flex-direction:column; align-items:center; gap:1rem; padding:2rem 0}
.home-btn {width:220px !important; height:220px !important; min-width:220px !important; flex:none !important;
  border-radius:50% !important; font-size:1.7rem !important; font-weight:800 !important;
  background:#4F46E5 !important; color:#fff !important; box-shadow:0 10px 30px rgba(79,70,229,.35)}
.src {font-size:.75rem; color:#9ca3af; margin:.4rem 0 1rem; text-align:center}
.msg01 {font-size:.8rem; color:#6b7280; text-align:center}
.e01, .care {background:#FDE7D9; border-radius:16px; padding:1rem}
.e01 *, .care, .care * {color:#9A3412 !important}
.r02 .opt {border:1px solid #d1d5db; border-radius:14px; padding:.8rem 1rem; margin:.6rem 0}
.r02 .opt.top {border:2px solid #4F46E5}
.r02 .row {display:flex; gap:.5rem; align-items:center; flex-wrap:wrap}
.r02 .rank {background:#4F46E5; color:#fff; border-radius:50%; width:1.6rem; height:1.6rem; display:inline-flex;
  align-items:center; justify-content:center; font-weight:700}
.r02 .badge {border-radius:999px; padding:.1rem .6rem; font-size:.8rem; color:#fff; background:#6b7280}
.r02 .rec {color:#4F46E5; font-weight:800}
.r02 .mind {opacity:.8; margin:.3rem 0}
.r02 .why.strong {font-weight:700}
.r02 .ev, .note {opacity:.7; font-size:.85rem}
.r02 .expert {color:#9A3412}
.bar {display:flex; align-items:center; gap:.6rem; margin:.3rem 0}
.bar .bl {width:9rem} .bar .bt {flex:1; height:.7rem; background:#e5e7eb; border-radius:999px; overflow:hidden}
.bar .bf {display:block; height:100%} .bar .bv {width:2.5rem; text-align:right}
"""

CSS += """
.busy {display:flex; align-items:center; gap:1rem; padding:1rem 1.2rem; border-radius:12px;
  background:#EEF2FF; border:1px solid #C7D2FE; color:#312E81}
.busy .spin {width:2rem; height:2rem; flex:none; border-radius:50%; border:4px solid #C7D2FE;
  border-top-color:#4F46E5; animation:spin 0.9s linear infinite}
.busy b {display:block; font-size:1.05rem; color:#312E81 !important} .busy small {color:#4338CA !important}
.busy .steps {display:flex; gap:.4rem; margin-top:.4rem} .busy .steps i {width:1.6rem; height:.35rem;
  border-radius:999px; background:#C7D2FE} .busy .steps i.on {background:#4F46E5}
@keyframes spin {to {transform:rotate(360deg)}}
@media (prefers-reduced-motion: reduce) {.busy .spin {animation-duration:3s}}
"""

BUSY_STEPS = ("위기 신호 다시 확인", "대화 정리 (사실·감정·쟁점·목표)", "추천 항목 만들고 순위 매기기")


# 소절이 반응 상태 (F11 M4, FR-CMP-06): 눈·눈썹·입만 바꾸는 단순한 얼굴
MOOD_LABEL = {"listen": "듣는 중", "curious": "궁금해요", "think": "정리 중", "worry": "걱정돼요", "glad": "반가워요"}
_FACE = {
    "listen": '<circle cx="14" cy="17" r="2"/><circle cx="26" cy="17" r="2"/><path d="M14 26q6 3 12 0" fill="none"/>',
    "curious": '<circle cx="14" cy="18" r="2"/><circle cx="26" cy="18" r="2.6"/><path d="M22 11l7-2" fill="none"/>'
               '<circle cx="20" cy="27" r="2.2" fill="none"/>',
    "think": '<circle cx="12.5" cy="15.5" r="2"/><circle cx="24.5" cy="15.5" r="2"/><path d="M15 27h9" fill="none"/>',
    "worry": '<circle cx="14" cy="18" r="2"/><circle cx="26" cy="18" r="2"/><path d="M10 12l6 2M30 12l-6 2M14 28q6-3 12 0" fill="none"/>',
    "glad": '<path d="M11 18q3-4 6 0M23 18q3-4 6 0M12 24q8 7 16 0" fill="none"/>',
}


def _face_svg(mood: str, name: str) -> str:
    return (f'<svg viewBox="0 0 40 40" role="img" aria-label="{e(name)} 표정: {MOOD_LABEL[mood]}">'
            '<circle cx="20" cy="20" r="18" fill="#EEF2FF" stroke="#4F46E5" stroke-width="2"/>'
            f'<g fill="#312E81" stroke="#312E81" stroke-width="2" stroke-linecap="round">{_FACE[mood]}</g></svg>')


def face_html(mood: str | None, name: str) -> str:
    """대화 화면 반응 상태. None(위기 이력 대화)이면 표정을 그리지 않음 (Model Spec §9-2)."""
    if mood not in _FACE:
        return ""
    return f'<div class="face">{_face_svg(mood, name)}<span>{e(name)} · {MOOD_LABEL[mood]}</span></div>'


def greet_html(g: dict | None, name: str) -> str:
    """홈 먼저 말 걸기 말풍선 (FR-CMP-07)."""
    if not g:
        return ""
    return f'<div class="greet">{_face_svg(g["mood"], name)}<div class="bub"><b>{e(name)}</b><br>{e(g["text"])}</div></div>'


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
.smenu {border:1px solid #C7D2FE !important; border-radius:10px !important; padding:.5rem !important;
  box-shadow:0 6px 18px rgba(0,0,0,.25); margin:2px 0 6px 0 !important}
.ver {margin-top:1rem; opacity:.75}
"""

# MVP v0.4.0: 로고, 페이지 제목, 토글형 전환, 후회 게이지
CSS += """
.logo {background:none !important; border:none !important; box-shadow:none !important; font-size:1.35rem !important;
  font-weight:900 !important; justify-content:flex-start !important; padding:.2rem 0 !important; letter-spacing:-.02em}
.ptitle {text-align:center} .ptitle h2 {margin:.4rem 0 .2rem}
.r02 h3.sub {opacity:.8; margin:.2rem 0 .4rem}
.r02 .regret {flex-wrap:nowrap} .r02 .gauge {flex:1; max-width:220px; height:.6rem; background:#e5e7eb;
  border-radius:999px; overflow:hidden} .r02 .gauge span {display:block; height:100%}
.r02 .gv {font-weight:700; font-size:.9rem} .r02 .gv small {opacity:.6}
.r02 .sit {border-top:1px dashed #9ca3af; margin-top:1rem; padding-top:.6rem}
.seg {display:flex; justify-content:center} .seg .wrap {display:inline-flex !important; gap:0 !important;
  background:#e5e7eb; border-radius:999px; padding:3px !important; flex-wrap:nowrap !important}
.seg label {border-radius:999px !important; border:none !important; background:transparent !important;
  padding:.35rem 1rem !important; cursor:pointer; color:#374151 !important}
.seg label.selected {background:#4F46E5 !important; color:#fff !important; box-shadow:0 1px 4px rgba(0,0,0,.2)}
.seg label.selected * {color:#fff !important}
.seg input[type=radio] {position:absolute; opacity:0; pointer-events:none}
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
  opacity:.6; text-decoration:underline; justify-content:flex-start !important; padding:0 !important; min-height:0 !important}
"""

# MVP v0.7.0: 대화 주제 해석, 점수 옆 표기, 왜 이 순위, 피드백 버튼, 주간 요약, 연락처 버튼, 하단 탭
CSS += """
.r02 .topic {border-left:4px solid #4F46E5; padding:.4rem .8rem; margin:.2rem 0 .8rem; background:var(--block-background-fill);
  border-radius:0 10px 10px 0} .r02 .topic-h {font-size:.78rem; opacity:.7; font-weight:700}
.r02 .topic b {display:block; font-size:1.05rem; margin:.15rem 0} .r02 .topic p {margin:0; line-height:1.6}
.bar .bl {width:11rem} .bar .pt {color:#4F46E5; margin-left:.2rem; white-space:nowrap}
.bar .bdt {display:flex; flex-direction:column; gap:.1rem} .bar .bdt .talk {font-size:.85rem; opacity:1; color:var(--body-text-color)}
.r02 .demoted {margin:.3rem 0 0; font-size:.8rem; opacity:.75}
.why-rank {margin:.4rem 0 .2rem; font-size:.85rem} .why-rank summary {cursor:pointer; color:#4F46E5; font-weight:700}
.why-rank .ax {display:flex; align-items:center; gap:.5rem; margin:.2rem 0} .why-rank .ax span:first-child {width:9rem}
.why-rank .axb {display:inline-flex; gap:3px} .why-rank .axb i {width:1.1rem; height:.5rem; border-radius:3px; background:#e5e7eb}
.why-rank .axb i.on {background:#4F46E5}
.fb {display:flex; gap:.4rem; flex-wrap:wrap; margin-top:.5rem} .fb button {font:inherit; font-size:.8rem; cursor:pointer;
  border-radius:999px; padding:.2rem .7rem; border:1px solid var(--border-color-primary); background:transparent;
  color:var(--body-text-color)} .fb button.on {background:#4F46E5; color:#fff; border-color:#4F46E5}
.fb .fb-done.on {background:#14B8A6; border-color:#14B8A6}
.week {border:1px solid #C7D2FE; border-radius:14px; padding:.7rem 1rem; margin:.3rem 0 .6rem}
.week .wk {display:flex; flex-wrap:wrap; gap:.4rem 1.2rem; margin-top:.3rem; font-size:.9rem}
.t01 ul.done {padding-left:1rem} .t01 ul.done small {opacity:.6}
.tel {display:flex; flex-direction:column; gap:.5rem; margin:.6rem 0}
.tel a {display:flex; align-items:center; gap:.8rem; padding:.8rem 1rem; border-radius:14px; text-decoration:none !important;
  background:#4F46E5; color:#fff !important; font-size:1.05rem} .tel a b {font-size:1.6rem; min-width:5.5rem}
.eg section {border:1px solid var(--border-color-primary); border-radius:14px; padding:.8rem 1rem; margin:.6rem 0}
.eg h3 {margin:0 0 .3rem; color:#B91C1C} .eg h4 {margin:.6rem 0 .2rem} .eg ul {margin:.2rem 0; padding-left:1.2rem}
.eg li {margin:.2rem 0; line-height:1.55} .eg .src {font-size:.8rem; opacity:.8}
.tel a.red {background:#B91C1C} .tel a span {text-align:left} .tel small {opacity:.85}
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
  .cw .cs {height:calc(100dvh - 320px); min-height:300px; padding:.6rem}
  .cw .m {max-width:92%}
  .seg label {padding:.4rem .7rem !important; font-size:.85rem !important; white-space:nowrap}
}
.cw .m .bub {word-break:keep-all; overflow-wrap:anywhere}
.offline {position:fixed; top:0; left:0; right:0; z-index:100; background:#F59E0B; color:#111; text-align:center;
  padding:.4rem; font-size:.9rem}
.face {display:flex; align-items:center; gap:.5rem; font-size:.85rem; opacity:.85}
.face svg {width:36px; height:36px; flex:none}
.greet {display:flex; align-items:flex-start; gap:.6rem; margin:.6rem auto; max-width:520px}
.greet svg {width:48px; height:48px; flex:none}
.greet .bub {background:var(--background-fill-secondary); border:1px solid var(--border-color-primary);
  border-radius:0 1rem 1rem 1rem; padding:.7rem .9rem; word-break:keep-all}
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
