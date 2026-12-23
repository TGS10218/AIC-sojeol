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


# 답 끝에 따옴표로 붙은 가사 한 줄 (persona.md 말투). Gemma는 작은따옴표를 씀.
# shortcut: 낱말로만 가려 조언 문장을 잘못 잡을 수 있음, 가사 출력 칸(FR-EXP-02)을 채택하면 그 칸으로 바꿈
_LYRIC = re.compile(r"""^(.*[.?!~…\n])\s*["“'‘]([^"“”'‘’\n]{4,40})["”'’]\s*$""", re.S)
_WORDING = re.compile(r"말해|말씀해|말하|적어|보내|물어|답장|이렇게|문장|한마디")  # 할 말을 알려 주는 답은 가사가 아님 (FR-EMO-03)


def _bubble(text: str, lyric: bool, said: str = "") -> str:
    """소절이의 답 끝 가사 한 줄을 악보 종이 조각으로 떼어 보여 줌. 저장된 글은 그대로. said: 사용자가 한 말 (되풀이한 인용은 가사가 아님)."""
    m = _LYRIC.match(text) if lyric else None
    m = m if m and not _WORDING.search(m[1]) and m[2].strip(" .?!~…") not in said else None
    return f"{_md(m[1].strip())}<div class='lyric'>{_md(m[2])}</div>" if m else _md(text)


WRITING = "<span class='wave' aria-hidden='true'><i></i><i></i><i></i><i></i><i></i></span> 답을 쓰는 중이에요"


def chat_html(items: list[dict], plain: bool = False) -> str:
    """items: speaker(user|ai), kind, text, at(UTC ISO, 없으면 지금). plain: 위기 이력·의존 높음이면 초상과 가사 장식을 뺌."""
    msgs, day = [], None
    said = "\n".join(m["text"] or "" for m in items if m["speaker"] == "user")
    for i, m in enumerate(items):
        t = _kst(m.get("at"))
        if t.date() != day:
            day = t.date()
            msgs.append(f"<div class='dsep'><span>{t.year}년 {t.month}월 {t.day}일 ({WEEK[t.weekday()]})</span></div>")
        who = "me" if m["speaker"] == "user" else "ai"
        kind = m.get("kind") or ""
        body = WRITING if kind == "typing" else _bubble(m["text"], who == "ai" and not plain, said)
        msgs.append(f"<div class='m {who} {e(kind)}' id='m{i}'><div class='bub'>{body}</div>"
                    f"<div class='tm'>{'' if kind == 'typing' else f'{t:%H:%M}'}</div></div>")
    if items and all(m.get("kind") == "intro" for m in items):  # 아직 아무 말도 없는 새 대화
        msgs.append(f"<div class='empty'><div class='{'' if plain else 'paper'}'><p>편한 말부터 적어 주세요.<br>한 줄이어도 괜찮아요.</p></div></div>")
    return f"<div class='cw'><div class='cs' role='log' aria-label='대화 내용' tabindex='0'>{''.join(msgs)}</div></div>"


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
// Gradio 실행 기록: 예전 버전에서 브라우저에 쌓인 대화 화면을 지움 (앱의 삭제·보관 기간이 닿지 않던 곳)
Object.keys(localStorage).filter((k) => k.startsWith('gradio:run-history')).forEach((k) => localStorage.removeItem(k));
"""

CSS = """
.navh {display:none !important}
.tl {display:flex; flex-direction:column; gap:4px}
.tl-empty {opacity:.7; font-size:.85rem}
.tl button {font:inherit; cursor:pointer; border-radius:10px; border:1px solid transparent; min-height:44px;
  background:transparent; color:var(--body-text-color); padding:.35rem .6rem}
.tl button:hover {background:var(--shelf)} .ti.cur .topen:hover {background:var(--lamp-hi)}
.trow {display:flex; gap:4px}
.topen {flex:1; min-width:0; display:flex; flex-direction:column; align-items:flex-start; text-align:left}
.topen .tt {width:100%; overflow:hidden; white-space:nowrap; text-overflow:ellipsis}
.topen small {opacity:.8; font-size:.78rem}
.tl .ti.cur .topen {background:var(--lamp)} .tl .ti.cur .topen * {color:var(--lamp-ink)} .ti.cur .topen small {opacity:.85}
.tdots {width:34px; font-weight:800; padding:0 !important}
.tmenu {border:1px solid var(--edge); background:var(--shelf); border-radius:10px; padding:.5rem; margin:2px 0 6px;
  box-shadow:0 6px 18px rgba(0,0,0,.25); display:flex; flex-direction:column; gap:.4rem}
.tmenu[hidden], .tmenu [hidden] {display:none !important}
.tacts, .tbtns {display:flex; gap:4px} .tacts button, .tbtns button {flex:1; font-size:.85rem}
.trm, .tyes {background:var(--danger) !important; color:#fff !important}
.tedit, .tno {background:var(--line) !important}
.tren {display:flex; flex-direction:column; gap:4px}
.tren input {width:100%; box-sizing:border-box; padding:.4rem .5rem; border-radius:8px;
  border:1px solid var(--border-color-primary); background:var(--input-background-fill); color:var(--body-text-color)}
.tsave {background:var(--lamp) !important; color:var(--lamp-ink) !important; font-weight:700}
.tdq p {margin:0; font-size:.85rem}
.tmore {margin-top:4px; font-size:.85rem; opacity:.9}

.cw {position:relative; border-radius:16px; overflow:hidden; background:var(--room)}
.cs:focus-visible {outline-offset:-3px !important} .lyric * {color:var(--ink) !important}
.cs {height:calc(100dvh - 275px); min-height:260px; overflow-y:auto; padding:.8rem 1rem; display:flex; flex-direction:column; gap:.2rem}
.dsep {display:flex; align-items:center; gap:.6rem; margin:.6rem 0 .4rem; font-size:.8rem; color:var(--dim)}
.dsep::before, .dsep::after {content:''; flex:1; border-top:1px solid var(--border-color-primary)}
.dsep span {padding:.15rem .7rem}
.m {display:flex; align-items:flex-end; gap:.35rem; max-width:82%; margin:.15rem 0}
.m.me {align-self:flex-end; flex-direction:row-reverse}
.m .bub {padding:.55rem .8rem; border-radius:14px; line-height:1.55; word-break:break-word;
  background:var(--shelf); border-bottom-left-radius:4px}
.m.me .bub {background:var(--jade); color:var(--cream); border-radius:14px 14px 4px 14px}
.m.report .bub {outline:2px solid var(--celadon); font-weight:600}
.m.intro {max-width:100%; align-self:center} .m.intro .tm {display:none}
.m.intro .bub {background:none; padding:.1rem .6rem .5rem; font-size:.82rem; line-height:1.5; color:var(--dim); text-align:center}
.lyric {margin:.7rem -.2rem .1rem; padding:.85rem 1rem .75rem; border-radius:4px; color:var(--ink); font-family:var(--serif); font-weight:700;
  font-size:1.08rem; text-align:center; word-break:keep-all;
  background:linear-gradient(var(--paper-line),var(--paper-line)) 0 5px/100% 1px no-repeat, linear-gradient(var(--paper-line),var(--paper-line)) 0 calc(100% - 5px)/100% 1px no-repeat, var(--paper)}
.empty {flex:1; display:flex; align-items:center; justify-content:center; text-align:center; line-height:1.6}
.empty .paper {margin:0; width:min(340px, 100%); padding-bottom:1.3rem}
.m .tm {font-size:.75rem; color:var(--dim); white-space:nowrap; padding-bottom:.15rem}
.m.typing .bub {color:var(--dim)}
.wave {display:inline-flex; align-items:center; gap:3px; height:1rem; margin-right:.45rem; vertical-align:-.15rem}
.wave i {width:3px; height:100%; border-radius:2px; background:var(--celadon); transform:scaleY(.3); animation:wave 1.1s ease-in-out infinite}
.wave i:nth-child(2) {animation-delay:.12s} .wave i:nth-child(3) {animation-delay:.24s} .wave i:nth-child(4) {animation-delay:.36s} .wave i:nth-child(5) {animation-delay:.48s}
@keyframes wave {50% {transform:scaleY(1)}}
@media (prefers-reduced-motion: reduce) {.wave i {animation:none; transform:scaleY(.6)}}
"""
