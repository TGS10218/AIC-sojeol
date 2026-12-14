"""브라우저에서 바로 반응하는 HTML 부품 (MVP v0.5.0). gr.HTML의 js_on_load + trigger로 파이썬 이벤트를 부름.
- 사이드 메뉴 대화 주제 목록: 개수 제한 없이 10개씩 더 보기, ⋮ 메뉴는 브라우저 안에서만 열고 닫음
- 대화 창: 말풍선마다 시각, 날짜가 바뀌면 가운데 날짜 구분선, 분석 리포트 북마크 레이어
- 뒤로 가기: 화면이 바뀔 때마다 브라우저 기록을 남기고, 뒤로 가기를 누르면 그 화면으로 되돌림
"""
import re
from datetime import datetime, timedelta, timezone
from html import escape as e

KST = timezone(timedelta(hours=9))
WEEK = "월화수목금토일"
PAGE = 10  # 대화 주제 목록을 한 번에 더 보여 주는 개수


# --- 사이드 메뉴: 대화 주제 목록 ---
def topics_html(rows: list[tuple], cur: str | None, shown: int) -> str:
    """rows: (id, 제목, 날짜, status). 앞에서 shown개만 그리고 남은 게 있으면 '더 보기' 버튼."""
    if not rows:
        return "<p class='tl-empty'>아직 대화가 없어요. 무슨 일 있으셨는지 들려주실래요?</p>"
    out = ["<div class='tl'>"]
    for s_id, title, at, st in rows[:shown]:
        name = title or "새 대화"
        label = f"{'⚠ ' if st == 'CRISIS' else ''}{name}"
        out.append(
            f"<div class='ti{' cur' if s_id == cur else ''}' data-sid='{e(s_id)}'>"
            f"<div class='trow'><button class='topen' title='{e(name)}'><span class='tt'>{e(label)}</span>"
            f"<small>{_kst(at):%Y-%m-%d}</small></button>"  # DB는 UTC, 화면은 KST 날짜
            "<button class='tdots' aria-label='주제 메뉴'>⋮</button></div>"
            "<div class='tmenu' hidden>"
            "<div class='tacts'><button class='tedit'>주제 명 수정</button><button class='trm'>이 주제 제거</button></div>"
            f"<div class='tren' hidden><input maxlength='100' placeholder='새 이름 (1~100자)' value='{e(name)}'>"
            "<button class='tsave' hidden>변경 완료!</button></div>"
            "<div class='tdq' hidden><p>이 대화 주제와 분석·점검 기록을 지울까요? 되돌릴 수 없어요.</p>"
            "<div class='tbtns'><button class='tyes'>지우기</button><button class='tno'>취소</button></div></div>"
            "</div></div>")
    left = len(rows) - shown
    if left > 0:
        out.append(f"<button class='tmore'>대화주제 {min(PAGE, left)}개 더보기 (남은 {left}개)</button>")
    return "".join(out) + "</div>"


TOPICS_JS = """
const reset = (m) => {
  m.querySelector('.tacts').hidden = false; m.querySelector('.tren').hidden = true;
  m.querySelector('.tdq').hidden = true; m.querySelector('.tsave').hidden = true;
};
const rename = (it) => {
  const v = it.querySelector('.tren input').value.trim();
  if (v) trigger('t_rename', {sid: it.dataset.sid, title: v});
};
element.addEventListener('click', (ev) => {
  const b = ev.target.closest('button'); if (!b) return;
  if (b.classList.contains('tmore')) { trigger('t_more'); return; }
  const it = b.closest('.ti'); if (!it) return;
  const m = it.querySelector('.tmenu');
  if (b.classList.contains('topen')) trigger('t_pick', {sid: it.dataset.sid});
  else if (b.classList.contains('tdots')) {
    const open = m.hidden;
    element.querySelectorAll('.tmenu').forEach((x) => { x.hidden = true; });
    if (open) { reset(m); m.hidden = false; }
  } else if (b.classList.contains('tedit')) {
    m.querySelector('.tacts').hidden = true; m.querySelector('.tren').hidden = false;
    const i = m.querySelector('.tren input'); i.focus(); i.select();
  } else if (b.classList.contains('trm')) { m.querySelector('.tacts').hidden = true; m.querySelector('.tdq').hidden = false; }
  else if (b.classList.contains('tno')) reset(m);
  else if (b.classList.contains('tyes')) trigger('t_remove', {sid: it.dataset.sid});
  else if (b.classList.contains('tsave')) rename(it);
});
// 'input'은 한글 조합 중(ㄱ 한 글자)에도 발생하므로 글자를 하나라도 고치면 바로 버튼이 보임
element.addEventListener('input', (ev) => {
  const r = ev.target.closest('.tren'); if (r) r.querySelector('.tsave').hidden = false;
});
element.addEventListener('keydown', (ev) => {
  if (ev.key === 'Enter' && !ev.isComposing && ev.target.closest('.tren')) rename(ev.target.closest('.ti'));
});
"""


# --- 대화 창 ---
def _kst(at: str | None) -> datetime:
    t = datetime.fromisoformat(at) if at else datetime.now(timezone.utc)
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(KST)


def _md(text: str) -> str:
    """메시지 글: HTML 이스케이프 후 **굵게**와 줄바꿈만 살림."""
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e(text)).replace("\n", "<br>")


def chat_html(items: list[dict]) -> str:
    """items: speaker(user|ai), kind, text, at(UTC ISO, 없으면 지금)."""
    msgs, day = [], None
    for i, m in enumerate(items):
        t = _kst(m.get("at"))
        if t.date() != day:
            day = t.date()
            msgs.append(f"<div class='dsep'><span>{t.year}년 {t.month}월 {t.day}일 ({WEEK[t.weekday()]})</span></div>")
        who = "me" if m["speaker"] == "user" else "ai"
        kind = m.get("kind") or ""
        body = "<span class='dots'><i></i><i></i><i></i></span>" if kind == "typing" else _md(m["text"])
        msgs.append(f"<div class='m {who} {e(kind)}' id='m{i}'><div class='bub'>{body}</div>"
                    f"<div class='tm'>{'' if kind == 'typing' else f'{t:%H:%M}'}</div></div>")
    return f"<div class='cw'><div class='cs'>{''.join(msgs)}</div></div>"


CHAT_JS = """
const bottom = () => { const s = element.querySelector('.cs'); if (s) s.scrollTop = s.scrollHeight; };
watch('value', () => { bottom(); });
setTimeout(bottom, 50);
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
  if (popping || !st || !st.mw) { popping = false; history.replaceState({...c, mw: 1}, ''); return; }
  if (st.p === c.p && (!c.s || st.s === c.s)) return;
  history.pushState({...c, mw: 1}, '');
};
// 사후 점검 알림: 앱이 열려 있을 때 브라우저 알림 (설정에서 허용한 경우, 하루 한 번)
const notify = () => {
  const i = element.querySelector('i'); const due = i && i.dataset.due;
  if (!due || !('Notification' in window) || Notification.permission !== 'granted') return;
  const key = 'mw-notified-' + new Date().toDateString();
  if (localStorage.getItem(key)) return;
  localStorage.setItem(key, '1'); new Notification('소절이', {body: due});
};
// 화면이 바뀐 직후 그린 그래프가 예전 폭으로 잘리는 일이 있어, 바뀐 뒤 한 번 다시 맞춤
const refit = () => setTimeout(() => window.dispatchEvent(new Event('resize')), 400);
// 휴대폰(폭 768px 이하): 메뉴 서랍이 화면을 덮으므로 처음 열 때와 화면이 바뀔 때 닫음 (아래 탭 바로 이동)
const closeDrawer = () => { if (innerWidth > 768) return;
  const sb = document.querySelector('.sidebar.open'); const b = sb && sb.querySelector('.toggle-button'); if (b) b.click(); };
watch('value', () => { sync(); notify(); refit(); closeDrawer(); });
sync(); notify(); setTimeout(closeDrawer, 300);
window.addEventListener('popstate', (ev) => {
  if (ev.state && ev.state.mw) { popping = true; trigger('nav_back', {p: ev.state.p, s: ev.state.s}); }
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
"""

CSS = """
.navh {display:none !important}
.tl {display:flex; flex-direction:column; gap:4px}
.tl-empty {opacity:.7; font-size:.85rem}
.tl button {font:inherit; cursor:pointer; border-radius:8px; border:1px solid var(--border-color-primary);
  background:var(--button-secondary-background-fill); color:var(--body-text-color); padding:.35rem .6rem}
.tl button:hover {filter:brightness(1.15)}
.trow {display:flex; gap:4px}
.topen {flex:1; min-width:0; display:flex; flex-direction:column; align-items:flex-start; text-align:left}
.topen .tt {width:100%; overflow:hidden; white-space:nowrap; text-overflow:ellipsis}
.topen small {opacity:.6; font-size:.72rem}
.ti.cur .topen {background:#4F46E5; color:#fff; border-color:#4F46E5}
.tdots {width:34px; font-weight:800; padding:0 !important}
.tmenu {border:1px solid #C7D2FE; border-radius:10px; padding:.5rem; margin:2px 0 6px;
  box-shadow:0 6px 18px rgba(0,0,0,.25); display:flex; flex-direction:column; gap:.4rem}
.tmenu[hidden], .tmenu [hidden] {display:none !important}
.tacts, .tbtns {display:flex; gap:4px} .tacts button, .tbtns button {flex:1; font-size:.85rem}
.trm, .tyes {background:#B91C1C !important; color:#fff !important; border-color:#B91C1C !important}
.tren {display:flex; flex-direction:column; gap:4px}
.tren input {width:100%; box-sizing:border-box; padding:.4rem .5rem; border-radius:8px;
  border:1px solid var(--border-color-primary); background:var(--input-background-fill); color:var(--body-text-color)}
.tsave {background:#4F46E5 !important; color:#fff !important; border-color:#4F46E5 !important; font-weight:700}
.tdq p {margin:0; font-size:.85rem}
.tmore {margin-top:4px; font-size:.85rem; opacity:.9}

.cw {position:relative; border:1px solid var(--border-color-primary); border-radius:12px; overflow:hidden}
.cs {height:440px; overflow-y:auto; padding:.8rem 1rem; display:flex; flex-direction:column; gap:.2rem}
.dsep {display:flex; align-items:center; gap:.6rem; margin:.8rem 0 .4rem; font-size:.78rem; opacity:.75}
.dsep::before, .dsep::after {content:''; flex:1; border-top:1px solid var(--border-color-primary)}
.dsep span {padding:.15rem .7rem; border-radius:999px; background:var(--block-background-fill)}
.m {display:flex; align-items:flex-end; gap:.35rem; max-width:82%; margin:.15rem 0}
.m.me {align-self:flex-end; flex-direction:row-reverse}
.m .bub {padding:.55rem .8rem; border-radius:14px; line-height:1.55; word-break:break-word;
  background:var(--block-background-fill); border:1px solid var(--border-color-primary)}
.m.me .bub {background:#4F46E5; color:#fff; border-color:#4F46E5}
.m.report .bub {border:2px solid #14B8A6; font-weight:600}
.m .tm {font-size:.7rem; opacity:.6; white-space:nowrap; padding-bottom:.15rem}
.dots i {display:inline-block; width:.4rem; height:.4rem; margin:0 .1rem; border-radius:50%; background:currentColor;
  opacity:.4; animation:blink 1.2s infinite} .dots i:nth-child(2) {animation-delay:.2s} .dots i:nth-child(3) {animation-delay:.4s}
@keyframes blink {50% {opacity:1}}
@media (prefers-reduced-motion: reduce) {.dots i {animation:none}}
"""
