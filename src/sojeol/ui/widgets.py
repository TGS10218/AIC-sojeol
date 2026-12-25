"""브라우저에서 바로 반응하는 HTML 부품. gr.HTML의 js_on_load + trigger로 파이썬 이벤트를 부름.
- 지난 이야기: 노래책 차례처럼 제목과 날짜 한 줄씩, 10개씩 더 펼침. 제목 고치는 줄은 브라우저 안에서만 열고 닫음
- 대화: 대본처럼 왼쪽에 이름과 시각, 오른쪽에 말. 지금 소절이의 말만 크게
- 뒤로 가기: 화면이 바뀔 때마다 브라우저 기록을 남기고, 뒤로 가기를 누르면 그 화면으로 되돌림
"""
import re
from datetime import datetime, timedelta, timezone
from html import escape as e

from sojeol.analysis.structurer import LYRIC

KST = timezone(timedelta(hours=9))
WEEK = "월화수목금토일"
PAGE = 10  # 대화 주제 목록을 한 번에 더 보여 주는 개수


# --- 지난 이야기 ---
def topics_html(rows: list[tuple], cur: str | None, shown: int) -> str:
    """rows: (id, 제목, 날짜, status). 앞에서 shown개만 그리고 남은 게 있으면 '더 펼치기' 버튼."""
    if not rows:
        return "<p class='tl-empty'>아직 적은 이야기가 없어요. 첫 장에 적으면 여기에 차례가 생겨요.</p>"
    out = ["<div class='tl'>"]
    for s_id, title, at, st in rows[:shown]:
        name = e(title or "제목 없는 이야기")
        out.append(
            f"<div class='ti{' cur' if s_id == cur else ''}' data-sid='{e(s_id)}'>"
            f"<div class='trow'><button class='topen'{' aria-current=true' if s_id == cur else ''}><span class='tt'>{name}</span>{'<em>도움 안내</em>' if st == 'CRISIS' else ''}"
            f"<i></i><small>{_kst(at):%Y.%m.%d}</small></button>"  # DB는 UTC, 화면은 KST 날짜
            f"<button class='tedit' aria-expanded='false' aria-label='{name} 고치기·지우기'>고치기·지우기</button></div>"
            f"<div class='tmenu' hidden><div class='tren'><input maxlength='100' aria-label='새 제목 (1~100자)' value='{name}'>"
            "<button class='tsave'>제목 바꾸기</button><button class='trm'>이야기 지우기</button></div>"
            "<div class='tdq' hidden><p>이 이야기와 여기서 나온 요약·점수를 지울까요? 되돌릴 수 없어요.</p>"
            "<button class='tyes'>지우기</button><button class='tno'>그대로 두기</button></div></div></div>")
    left = len(rows) - shown
    if left > 0:
        out.append(f"<button class='tmore'>{min(PAGE, left)}개 더 펼치기 (남은 이야기 {left}개)</button>")
    return "".join(out) + "</div>"


TOPICS_JS = """
const ask = (it, on) => { it.querySelector('.tren').hidden = on; it.querySelector('.tdq').hidden = !on; };
const fold = (it, open) => { it.querySelector('.tmenu').hidden = !open; it.querySelector('.tedit').setAttribute('aria-expanded', open); ask(it, false); };
const rename = (it) => {
  const v = it.querySelector('.tren input').value.trim();
  if (v) trigger('t_rename', {sid: it.dataset.sid, title: v});
};
element.addEventListener('click', (ev) => {
  const b = ev.target.closest('button'); if (!b) return;
  if (b.classList.contains('tmore')) { trigger('t_more'); return; }
  const it = b.closest('.ti'); if (!it) return;
  if (b.classList.contains('topen')) trigger('t_pick', {sid: it.dataset.sid});
  else if (b.classList.contains('tedit')) {
    const open = it.querySelector('.tmenu').hidden;
    element.querySelectorAll('.ti').forEach((x) => fold(x, x === it && open));
    if (open) it.querySelector('.tren input').select();
  } else if (b.classList.contains('trm')) { ask(it, true); it.querySelector('.tno').focus(); }
  else if (b.classList.contains('tno')) ask(it, false);
  else if (b.classList.contains('tyes')) trigger('t_remove', {sid: it.dataset.sid});
  else if (b.classList.contains('tsave')) rename(it);
});
element.addEventListener('keydown', (ev) => {
  if (ev.key === 'Enter' && !ev.isComposing && ev.target.closest('.tren input')) rename(ev.target.closest('.ti'));
});
"""


# --- 대화 ---
def _kst(at: str | None) -> datetime:
    t = datetime.fromisoformat(at) if at else datetime.now(timezone.utc)
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(KST)


def _md(text: str) -> str:
    """메시지 글: HTML 이스케이프 후 **굵게**와 줄바꿈만 살림."""
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e(text)).replace("\n", "<br>")


_TEL = re.compile(r"(?<![\d-])(?<!\d[,.])(109|119|112|1388|1577-0199)(?![,.]?\d|-)")  # 대화 속 도움 번호: 누르면 전화
_CALL = re.compile(r"전화|상담|신고|병원|위급|구급")  # 이 말이 함께 있을 때만 전화 번호로 봄 ("버스 109번")
_SHOWN = re.compile(r"\s*\[사진\]\s*(.*)$", re.S)


def _mine(text: str, kind: str) -> str:
    """사용자의 말. 사진·영상에 붙은 설명은 AI가 쓴 것임을 밝힘 (사용자가 하지 않은 말로 보이지 않게)."""
    m = _SHOWN.search(text) if kind in ("image", "video") else None
    if not m:
        return _md(text)
    what = "영상을" if kind == "video" else "사진을"
    return ((f"{_md(text[:m.start()])}<br>" if m.start() else "") + f"{what} 보여 줬어요"
            + (f"<small class='seen'>AI가 읽은 내용: {_md(m[1])}</small>" if m[1] else ""))


def _said(text: str, lyric: bool) -> str:
    """코드가 소절이의 답 끝에 붙인 가사 한 줄을 오선 아래에 떼어 보여 줌. 저장된 글은 그대로."""
    m = LYRIC.search(text) if lyric else None
    tel = lambda s: _TEL.sub(lambda n: f"<a href='tel:{n[1]}'>{n[1]}</a>", _md(s)) if _CALL.search(text) else _md(s)
    return f"{tel(text[:m.start()])}<div class='lyric'>{_md(m[1])}</div>" if m else tel(text)


WRITING = "<span class='wave' aria-hidden='true'><i></i><i></i><i></i><i></i><i></i></span> 답을 쓰는 중이에요"


UNANSWERED = "이 말에는 아직 답하지 못했어요. 다시 건네 주세요."
WAITING = "답이 오래 보이지 않으면 위의 '지금 이야기'를 눌러 주세요."  # 새로고침한 화면에는 답이 저절로 나타나지 않음


def chat_html(items: list[dict], plain: bool = False, name: str = "소절이", note: str = "") -> str:
    """items: speaker(user|ai), kind, text, at(UTC ISO, 없으면 지금). plain: 위기 이력·의존 높음이면 가사 장식을 뺌. name: 소절이를 부르는 이름. note: 맨 끝에 붙이는 안내."""
    msgs, day = [], None
    now = max((i for i, m in enumerate(items) if m["speaker"] == "ai"), default=None)  # 지금 소절이의 말
    for i, m in enumerate(items):
        kind, t = m.get("kind") or "", _kst(m.get("at"))
        if t.date() != day:
            day = t.date()
            msgs.append(f"<div class='dsep'>{t.year}년 {t.month}월 {t.day}일 ({WEEK[t.weekday()]})</div>")
        ai = m["speaker"] != "user"
        body = WRITING if kind == "typing" else _said(m["text"], not plain) if ai else _mine(m["text"], kind)
        msgs.append(f"<div class='m {'ai' if ai else 'me'} {e(kind)}{' now' if i == now else ''}'><div class='who'><b>{e(name) if ai else '나'}</b>"
                    f"{'' if kind == 'typing' else f'<small>{t:%H:%M}</small>'}</div><div class='say'>{body}</div></div>")
    if day is None:
        msgs.append("<p class='intro'>아직 적은 말이 없어요.</p>")
    if note:
        msgs.append(f"<p class='intro'>{e(note)}</p>")
    return f"<div class='cs' role='log' aria-label='대화 내용' tabindex='0'>{''.join(msgs)}</div>"


CHAT_JS = """
const bottom = () => { const s = element.querySelector('.cs'); if (!s) return; s.scrollTop = s.scrollHeight;
  const n = s.querySelector('.m.now:last-child');  // 창보다 긴 답은 끝이 아니라 첫 줄부터 보이게
  const over = n ? s.getBoundingClientRect().top + 12 - n.getBoundingClientRect().top : 0; if (over > 0) s.scrollTop -= over; };
watch('value', () => { bottom(); });
setTimeout(bottom, 50);
new ResizeObserver(bottom).observe(element);  // 말투 카드나 휴대폰 자판이 자리를 차지해도 마지막 말이 보이게
"""


# --- 브라우저 뒤로 가기 ---
def nav_html(page: str, sid: str | None, nonce: int, due: str = "") -> str:
    """due: 사후 점검 알림 문구 (있으면 알림을 허용한 브라우저에 한 번 띄움)."""
    return f"<i data-p='{e(page)}' data-s='{e(sid or '')}' data-n='{nonce}' data-due='{e(due)}'></i>"


NAV_JS = """
let popping = false;
const cur = () => { const i = element.querySelector('i'); return i ? {p: i.dataset.p, s: i.dataset.s} : null; };
const sync = () => {
  const c = cur(); if (!c) return;
  const st = history.state;
  if (popping || !st || !st.sj) { popping = false; history.replaceState({...c, sj: 1}, ''); return; }
  if (st.p === c.p && (!c.s || st.s === c.s)) return;
  history.pushState({...c, sj: 1}, '');
};
// 사후 점검 알림: 앱이 열려 있을 때 브라우저 알림 (설정에서 허용한 경우, 하루 한 번)
const notify = () => {
  const i = element.querySelector('i'); const due = i && i.dataset.due;
  if (!due || !('Notification' in window) || Notification.permission !== 'granted') return;
  const key = 'sj-notified-' + new Date().toDateString();
  if (localStorage.getItem(key)) return;
  localStorage.setItem(key, '1'); new Notification('소절이', {body: due});
};
// 화면이 바뀐 직후 그린 그래프가 예전 폭으로 잘리는 일이 있어, 바뀐 뒤 한 번 다시 맞춤
const refit = () => setTimeout(() => window.dispatchEvent(new Event('resize')), 400);
// 지금 있는 색인표 표시 (화면 읽기 프로그램에도 알림)
const TAB = {log: 'tab-log', settings: 'tab-us', dev: 'tab-us', trend: 'tab-us'};
const mark = () => { const c = cur(); if (!c) return; const on = TAB[c.p] || 'tab-now';
  if (!document.getElementById('tab-us')) { setTimeout(mark, 100); return; }  // 색인표가 아직 안 그려짐
  ['tab-now', 'tab-log', 'tab-us'].forEach((id) => { const b = document.getElementById(id); if (!b) return;
    if (id === on) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current'); }); };
// 누른 버튼이 사라지거나 화면이 바뀌어 초점이 갈 곳을 잃으면, 새 화면의 제목이나 적는 자리로 옮김. 휴대폰은 자판이 튀어나오지 않게 대화 기록으로
const refocus = () => setTimeout(() => {
  const at = document.activeElement; if (at && at !== document.body) return;
  const c = cur(); if (!c) return;
  const seen = (q) => [...document.querySelectorAll(q)].find((x) => x.offsetParent !== null);
  const to = c.p === 'chat' ? seen(matchMedia('(pointer:fine)').matches ? '.composer textarea, .composer input' : '.cs') : seen('.page h2, h1.says');
  if (!to) return;
  if (!to.matches('textarea, input, .cs')) to.setAttribute('tabindex', '-1');
  to.focus({preventScroll: true});
}, 350);
// Gradio가 빠뜨린 화면 읽기 정보를 채움: 접힘 단추의 열림 상태, 고르는 묶음의 이름, 알림 쪽지의 닫기 단추
const set = (x, k, v) => { if (x.getAttribute(k) !== v) x.setAttribute(k, v); };
const tidy = () => {
  document.querySelectorAll('button.label-wrap').forEach((b) => set(b, 'aria-expanded', String(b.classList.contains('open'))));
  document.querySelectorAll('.sheet fieldset').forEach((f) => {
    const t = f.querySelector('[data-testid="block-info"]'); set(f, 'aria-label', (t && t.textContent.trim()) || (f.closest('.order') || f.classList.contains('order') ? '차례 순서' : '고르기'));
    if (f.querySelector('input[type=radio]')) set(f, 'role', 'radiogroup'); });
  document.querySelectorAll('.toast-header').forEach((h) => { h.removeAttribute('role'); h.removeAttribute('tabindex'); });
  document.querySelectorAll('.toast-close').forEach((b) => set(b, 'aria-label', '알림 닫기'));
  document.querySelectorAll('.tell').forEach((d) => set(d, 'role', 'status'));
};
let due = 0;
new MutationObserver(() => { if (!due) due = requestAnimationFrame(() => { due = 0; tidy(); }); })
  .observe(document.body, {childList: true, subtree: true, attributes: true, attributeFilter: ['class']});
tidy();
watch('value', () => { sync(); notify(); refit(); mark(); refocus(); });
sync(); notify(); mark();
window.addEventListener('popstate', (ev) => {
  if (ev.state && ev.state.sj) { popping = true; trigger('nav_back', {p: ev.state.p, s: ev.state.s}); }
});
// 오프라인 대기 문구: 인터넷이 끊기면 맨 위에 띠를 띄우고, 다시 연결되면 없앰
const bar = () => document.querySelector('.offline');
const offline = () => { if (bar()) return; const d = document.createElement('div'); d.className = 'offline';
  d.setAttribute('role', 'status');
  d.textContent = '인터넷 연결이 끊겼어요. 다시 연결되면 이어서 할 수 있어요. 적던 글은 지우지 마세요.';
  document.body.appendChild(d); };
window.addEventListener('offline', offline);
window.addEventListener('online', () => { const b = bar(); if (b) b.remove(); });
if (!navigator.onLine) offline();
// Gradio 실행 기록: 예전 버전에서 브라우저에 쌓인 대화 화면을 지움 (앱의 삭제·보관 기간이 닿지 않던 곳)
Object.keys(localStorage).filter((k) => k.startsWith('gradio:run-history')).forEach((k) => localStorage.removeItem(k));
"""

CSS = """
.navh {display:none !important}
.tell {position:absolute !important; width:1px !important; min-width:0 !important; height:1px; overflow:hidden !important; clip-path:inset(50%)}
[tabindex="-1"]:focus-visible {outline:none !important}  /* 화면이 바뀔 때 코드가 옮긴 초점: 누를 것이 아니라 테두리를 그리지 않음 */
/* 지난 이야기: 노래책 차례 */
.tl button {font:inherit; cursor:pointer; min-height:44px; border:0; background:none; color:var(--ink); padding:0}
.ti {border-bottom:1px solid var(--rule)} .trow {display:flex; align-items:center; gap:1rem}
.topen {flex:1; min-width:0; display:flex; align-items:baseline; gap:.6rem; padding:.75rem 0 !important; text-align:left}
.topen .tt {flex:0 1 auto; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; font-size:1.05rem; font-weight:600}
.topen i {flex:1; min-width:1rem; border-bottom:2px dotted var(--edge); opacity:.6} .topen small {font-size:.88rem; color:var(--soft); font-variant-numeric:tabular-nums}
.topen em {flex:none; font-style:normal; font-size:.78rem; font-weight:700; color:var(--danger)}
.topen:hover .tt, .ti.cur .tt {color:var(--jade); text-decoration:underline; text-underline-offset:5px; text-decoration-thickness:2px}
.tedit {font-size:.85rem !important; color:var(--soft) !important; flex:none} .tedit:hover {color:var(--ink) !important; text-decoration:underline}
.tmenu {padding:0 0 1rem} .tmenu[hidden], .tmenu [hidden] {display:none !important}
.tren, .tdq {display:flex; flex-wrap:wrap; align-items:center; gap:.4rem 1.1rem} .tdq p {flex:1 1 100%; margin:0; font-size:.92rem}
.tren input {flex:1 1 100%; min-height:44px; box-sizing:border-box; padding:.4rem .7rem; border-radius:4px; border:1px solid var(--edge); background:var(--field); color:var(--ink); font:inherit}
.tsave, .tno {font-weight:700 !important; color:var(--jade) !important} .trm, .tyes {font-weight:700 !important; color:var(--danger) !important}
.tmore {margin-top:.6rem; font-weight:700 !important; color:var(--jade) !important} .tl-empty {margin:0; color:var(--soft)}

/* 대화: 대본. 왼쪽 여백에 이름, 여백 줄 오른쪽에 말 */
.talk {flex:1 1 auto !important; min-height:0; flex-wrap:nowrap !important; gap:.6rem !important} .talk > * {flex-shrink:0}
.script {flex:1 1 0 !important; min-height:0; overflow:hidden !important} .script :has(> .cs), .script :has(.cs) {height:100%; min-height:0}
.cs {height:100%; box-sizing:border-box; overflow-y:auto; padding:30px 40px 14px 0; display:flex; flex-direction:column; gap:1.15rem;
  background:linear-gradient(var(--clay), var(--clay)) 104px 0/1px 100% no-repeat}
.cs:focus-visible {outline-offset:-4px !important}
.m {display:grid; grid-template-columns:84px minmax(0, 1fr); column-gap:40px} .m > * {min-width:0}
.who {text-align:right; line-height:1.35; padding-top:.2rem} .who b {display:block; font-size:.85rem; font-weight:800; overflow-wrap:anywhere} .who small {font-size:.75rem; color:var(--soft)}
.say {font-size:1.02rem; line-height:1.7; word-break:keep-all; overflow-wrap:anywhere; color:var(--soft)}
.m.me .say, .m.me .who b {color:var(--jade)} .m.me .say {font-weight:600}
.say .seen {display:block; font-size:.85rem; font-weight:400; color:var(--soft)} .say a {padding:0 !important; white-space:nowrap; color:inherit; text-decoration:underline; text-underline-offset:4px}
.m.now .say {font-size:1.32rem; line-height:1.6; font-weight:700; letter-spacing:-.012em; color:var(--ink)}
.m.now.report .say, .m.now.typing .say {font-size:1.05rem; font-weight:600; color:var(--soft)}
.dsep {margin:.3rem 0 0 124px; font-size:.88rem; font-weight:700; color:var(--jade)}
.intro {margin:0 0 0 124px !important; font-size:.8rem; line-height:1.55; color:var(--soft)}
.lyric {margin-top:.9rem; padding-top:44px; font-family:var(--serif); font-size:1.02em; font-weight:700; line-height:1.55; color:var(--ink);
  background:repeating-linear-gradient(to bottom, var(--edge) 0 1px, transparent 1px 8px) 0 4px/100% 33px no-repeat}
.wave {display:inline-flex; align-items:center; gap:3px; height:1rem; margin-right:.45rem; vertical-align:-.15rem}
.wave i {width:3px; height:100%; border-radius:2px; background:var(--jade); transform:scaleY(.3); animation:wave 1.1s ease-in-out infinite}
.wave i:nth-child(2) {animation-delay:.12s} .wave i:nth-child(3) {animation-delay:.24s} .wave i:nth-child(4) {animation-delay:.36s} .wave i:nth-child(5) {animation-delay:.48s}
@keyframes wave {50% {transform:scaleY(1)}}
@media (prefers-reduced-motion: reduce) {.wave i {animation:none; transform:scaleY(.6)}}
@media (max-width:900px), (max-aspect-ratio:11/10) {
  .cs {padding:18px 18px 10px 0; background-position:70px 0} .m {grid-template-columns:60px minmax(0, 1fr); column-gap:22px} .dsep, .intro {margin-left:82px !important}
  .m.now .say {font-size:1.18rem} .who b {font-size:.8rem}
}
"""
