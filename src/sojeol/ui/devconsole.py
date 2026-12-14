"""개발자 콘솔 (MVP v0.5.0, v0.6.0부터 비밀번호 잠금). 운영 중 상태를 한 화면에서 봄: 시스템·자격 증명 상태, LLM 호출 기록(지연·토큰·오류),
데이터 현황, 위기 감지 기록(원문 없이 규칙 ID만, Model Spec), 프롬프트 버전, 설정값, 로그 파일 보기.
화면 그리기만 하고 데이터를 바꾸지 않음. 키·토큰 값은 읽지도 표시하지도 않음 (있음·없음만).
"""
import hashlib
import hmac
import importlib.util
import os
import platform
import statistics
import time
from datetime import datetime
from html import escape as e
from importlib.metadata import version as pkg_version
from pathlib import Path

from sojeol import config
from sojeol.llm import client as llm
from sojeol.ui.widgets import KST

LOG_ROOT = config.ROOT / "logs"
# 초기 비밀번호의 해시 (평문은 코드에 두지 않음). 콘솔에서 바꾸면 USER_PROFILE.dev_pw에 새 해시가 저장됨
DEFAULT_PW_HASH = "pbkdf2$200000$f368e86f35630fea2e281aec485b1041$416608b3fb64d0dc84c912f23c63f80741c3dbcd44c6ebbd937ad6d51838d8c6"
MAX_FAILS, LOCK_SEC = 5, 60
_fails: list[float] = []  # shortcut: 앱 전체에서 공유하는 실패 기록 (로컬 1인용), 외부 공개 시 IP·계정별로 나눌 것


def hash_pw(pw: str, salt: bytes | None = None, n: int = 200_000) -> str:
    salt = salt or os.urandom(16)
    return f"pbkdf2${n}${salt.hex()}${hashlib.pbkdf2_hmac('sha256', pw.encode(), salt, n).hex()}"


def _match(pw: str, stored: str) -> bool:
    _, n, salt, _h = stored.split("$")
    return hmac.compare_digest(hash_pw(pw, bytes.fromhex(salt), int(n)), stored)


def login(db, pw: str) -> tuple[bool, str]:
    """(통과 여부, 안내 문구). 5번 틀리면 60초 잠금."""
    now = time.monotonic()
    _fails[:] = [t for t in _fails if now - t < LOCK_SEC]
    if len(_fails) >= MAX_FAILS:
        return False, f"비밀번호를 {MAX_FAILS}번 틀려서 잠겼어요. {LOCK_SEC - int(now - _fails[0])}초 뒤에 다시 해 주세요."
    if pw and _match(pw, db.profile().get("dev_pw") or DEFAULT_PW_HASH):
        _fails.clear()
        return True, ""
    _fails.append(now)
    return False, f"비밀번호가 맞지 않아요. ({len(_fails)}/{MAX_FAILS})"


def change_pw(db, cur: str, new: str, again: str) -> str:
    """성공하면 "", 아니면 안내 문구."""
    if not _match(cur or "", db.profile().get("dev_pw") or DEFAULT_PW_HASH):
        return "현재 비밀번호가 맞지 않아요."
    if len(new or "") < 8:
        return "새 비밀번호는 8자 이상으로 적어 주세요."
    if new != again:
        return "새 비밀번호 두 칸이 서로 달라요."
    db.set_profile(dev_pw=hash_pw(new))
    return ""


def _kst(at: str) -> str:
    return datetime.fromisoformat(at).astimezone(KST).strftime("%m/%d %H:%M:%S")


def _size(p: Path) -> str:
    n = p.stat().st_size if p.is_file() else sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0
    return f"{n / 1024 / 1024:.1f} MB" if n >= 1024 * 1024 else f"{n / 1024:.0f} KB"


def _has(mod: str) -> bool:
    return importlib.util.find_spec(mod) is not None


def _table(head: list[str], rows: list[list]) -> str:
    if not rows:
        return "<p class='note'>기록 없음</p>"
    return ("<table><tr>" + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>")


def _cred() -> list[list]:
    # 값은 읽지 않고 있는지만 봄
    appdata = Path(os.environ.get("APPDATA", "")) / "Anthropic" / "credentials" / "default.json"
    home = Path.home() / ".config" / "anthropic" / "credentials" / "default.json"
    ok = lambda b: "<b class='ok'>있음</b>" if b else "<b class='bad'>없음</b>"
    return [["ANTHROPIC_API_KEY 환경 변수", ok(bool(os.environ.get("ANTHROPIC_API_KEY")))],
            ["ant auth login 자격 증명 파일", ok(appdata.exists() or home.exists())]]


def cost(c: dict, prices: dict) -> float | None:
    """호출 1건의 추정 비용(USD). 단가가 config에 없는 모델은 None."""
    p = prices.get(c["model"])
    return None if not p else (c["in_tok"] * p[0] + c["out_tok"] * p[1]) / 1_000_000


def llm_summary(prices: dict | None = None) -> str:
    calls = list(llm.CALLS)
    prices = prices or {}
    if not calls:
        return "<p class='note'>앱을 켠 뒤 LLM 호출이 아직 없어요.</p>"
    costs = [cost(c, prices) for c in calls]
    usd = sum(x for x in costs if x)
    ms = sorted(c["ms"] for c in calls)
    err = sum(c["status"] != "ok" for c in calls)
    p95 = ms[min(len(ms) - 1, int(len(ms) * 0.95))]
    kpi = (f"<div class='kpi'><div>호출<b>{len(calls)}</b></div><div>오류율<b class='{'bad' if err else 'ok'}'>"
           f"{err / len(calls):.0%}</b></div><div>지연 중앙값<b>{statistics.median(ms) / 1000:.1f}s</b></div>"
           f"<div>지연 p95<b>{p95 / 1000:.1f}s</b></div><div>입력 토큰<b>{sum(c['in_tok'] for c in calls):,}</b></div>"
           f"<div>출력 토큰<b>{sum(c['out_tok'] for c in calls):,}</b></div>"
           f"<div>추정 비용<b>${usd:.4f}</b><small>호출당 ${usd / len(calls):.5f}</small></div></div>")
    rows = [[_kst(c["at"]), e(c["schema"]), e(c["model"]), f"{c['ms']:,}ms", f"{c['in_tok']:,}/{c['out_tok']:,}",
             "-" if x is None else f"${x:.5f}", c["tries"],
             "<b class='ok'>정상</b>" if c["status"] == "ok" else f"<b class='bad'>{e(c['error'])}</b>"]
            for c, x in reversed(list(zip(calls, costs))[-30:])]
    return kpi + _table(["시각", "용도(스키마)", "모델", "지연", "토큰 입력/출력", "추정 비용", "시도", "결과"], rows)


def overview(ctl, cfg: dict, app_version: str) -> str:
    db = ctl.db.con
    q = lambda sql: db.execute(sql).fetchall()
    db_path = config.ROOT / cfg["db_path"]
    sysrows = [["MVP 버전", e(app_version)], ["Python", platform.python_version()],
               ["Gradio", pkg_version("gradio")], ["anthropic SDK", pkg_version("anthropic")],
               ["분석 모델", e(cfg["llm"]["model"])], ["턴 모델", e(cfg["llm"]["turn_model"])],
               ["위기 판정 모델", e(cfg["llm"].get("crisis_model", cfg["llm"]["turn_model"]))],
               ["STT (faster-whisper)", "설치됨" if _has("faster_whisper") else "없음"],
               ["TTS (MeloTTS)", ("설치됨" if _has("melo") else "없음") + (" · 켜짐" if cfg["tts"]["enabled"] else " · 꺼짐")],
               ["DB", f"{e(str(db_path))} · {_size(db_path) if db_path.exists() else '-'}"],
               ["원본 저장 폴더", f"{e(cfg['media']['save_dir'])} · {_size(config.ROOT / cfg['media']['save_dir'])}"],
               ["로그 폴더", f"logs · {_size(LOG_ROOT)}"]] + _cred()
    status = q("SELECT status, COUNT(*) FROM SESSION GROUP BY status")
    counts = [["대화 주제", sum(n for _, n in status)], *[[f"  상태 {e(s)}", n] for s, n in status],
              ["말(턴)", q("SELECT COUNT(*) FROM TURN")[0][0]], ["분석 회차", q("SELECT COUNT(*) FROM ANALYSIS")[0][0]],
              ["사후 점검 예정·완료", " / ".join(str(r[0]) for r in q(
                  "SELECT COUNT(*) FROM FOLLOWUP WHERE status = 'pending' UNION ALL "
                  "SELECT COUNT(*) FROM FOLLOWUP WHERE status = 'done'"))],
              ["위기 감지", q("SELECT COUNT(*) FROM CRISIS_EVENT")[0][0]]]
    crisis = [[_kst(r[0]), e(r[1]), e(r[4] or "-"), e(r[2] or "-"), "신고됨" if r[5] else "", e((r[3] or "")[:8])] for r in q(
        "SELECT created_at, source, rule_ids, session_id, kind, reported_at FROM CRISIS_EVENT ORDER BY id DESC LIMIT 10")]
    # 근거 구절은 사용자 원문이라 저장하지 않음 (Model Spec). 출처·종류·규칙별 횟수와 오판 신고율로 판정기를 점검
    by_src = [[e(r[0] or "-"), e(r[1] or "-"), r[2], r[3]] for r in q(
        "SELECT source, kind, COUNT(*), COUNT(reported_at) FROM CRISIS_EVENT GROUP BY source, kind ORDER BY 3 DESC")]
    rule_n: dict[str, int] = {}
    for (ids,) in q("SELECT rule_ids FROM CRISIS_EVENT WHERE rule_ids != ''"):
        for rid in ids.split(","):
            rule_n[rid] = rule_n.get(rid, 0) + 1
    by_rule = [[e(k), v] for k, v in sorted(rule_n.items(), key=lambda kv: -kv[1])[:10]]
    fb = [[e(r[0] or "(v0.7.0 이전)"), r[1], r[2], r[3], f"{r[2] / (r[2] + r[3]):.0%}" if r[2] + r[3] else "-", r[4]]
          for r in q("SELECT a.prompt_ver, COUNT(DISTINCT a.id), COUNT(CASE WHEN f.vote = 'up' THEN 1 END),"
                     " COUNT(CASE WHEN f.vote = 'down' THEN 1 END), COUNT(f.done_at) FROM ANALYSIS a"
                     " LEFT JOIN OPTION_FEEDBACK f ON f.analysis_id = a.id GROUP BY a.prompt_ver ORDER BY MAX(a.id) DESC")]
    prompts = [[e(p.name), datetime.fromtimestamp(p.stat().st_mtime, KST).strftime("%Y-%m-%d %H:%M"),
                hashlib.sha256(p.read_bytes()).hexdigest()[:10], f"{p.stat().st_size:,}B"]
               for p in sorted(llm.PROMPTS.glob("*.md"))]
    cfg_text = (config.ROOT / "config.yaml").read_text(encoding="utf-8")
    tr = ctl.trace()
    trace = [["관계 단계", f"{e(tr['stage'])} (단계 기준 시각 {_kst(tr['stage_at']) if tr['stage_at'] else '-'})"],
             ["  마무리된 대화·대화한 날·이어진 대화", f"{tr['closed']} · {tr['days']} · {tr['continued']}"],
             ["  기준", e(str(tr["rel_rule"]))],
             ["의존 수준", f"{e(tr['dependency'])} (갱신 {_kst(tr['dependency_at']) if tr['dependency_at'] else '-'})"],
             ["  최근 7일 신호", e(str(tr["signals"]) if tr["signals"] else "-")], ["  기준", e(str(tr["dep_rule"]))],
             ["기억 사용", "켜짐" if tr["memory_on"] else "꺼짐"],
             ["  사용자 사실 (그중 민감)", f"{tr['facts'][0]} ({tr['facts'][1]})"],
             ["  대화 요약 · 마무리 안 된 대화", f"{tr['summaries']} · {tr['unclosed']}"],
             ["먼저 꺼내기 설정", e(tr["proactive"])]]
    chips = [[e(k), n] for k, n in tr["chips"]]
    return ("<div class='dev'>"
            f"<h3>시스템 상태 <small class='note'>{datetime.now(KST):%Y-%m-%d %H:%M:%S} 기준</small></h3>"
            + _table(["항목", "값"], sysrows)
            + "<h3>LLM 호출 기록 <small class='note'>앱 실행 이후 최근 500건, 본문은 남기지 않음. 비용은 config.yaml 단가로 추정"
              "</small></h3>" + llm_summary(cfg["llm"].get("price_per_mtok"))
            + "<h3>데이터 현황</h3>" + _table(["항목", "개수"], counts)
            + "<h3>알고리즘 추적 <small class='note'>관계·의존·기억 판정 근거, 원문 없이 수와 기준만 (FR-DEV-01)</small></h3>"
            + _table(["항목", "값"], trace)
            + "<h3>칩 사용 <small class='note'>사용자가 누른 칩 종류별 횟수, 이름표 원문 없음 (FR-DEV-02)</small></h3>"
            + _table(["칩 종류", "누른 횟수"], chips)
            + "<h3>위기 감지 기록 <small class='note'>원문 없이 규칙 ID만 (Model Spec)</small></h3>"
            + _table(["시각", "출처", "종류", "규칙 ID", "오판 신고", "대화 주제 ID 앞자리"], crisis)
            + "<h3>위기 판정 통계 <small class='note'>근거 구절은 원문이라 저장하지 않음</small></h3>"
            + _table(["출처", "종류", "횟수", "오판 신고"], by_src) + _table(["규칙 ID", "걸린 횟수"], by_rule)
            + "<h3>추천 만족도 (프롬프트 버전별) <small class='note'>persona.md + mindset.md 해시, 고른 선택지·해봤어요 (v0.18.0부터 결과 화면 없음)</small></h3>"
            + _table(["프롬프트 버전", "분석 수", "좋아요", "별로예요", "좋아요 비율", "해봤어요"], fb)
            + "<h3>프롬프트 버전 <small class='note'>내용이 바뀌면 해시가 바뀜</small></h3>"
            + _table(["파일", "수정 시각", "SHA-256 앞 10자", "크기"], prompts)
            + f"<h3>설정값 (config.yaml, 읽기 전용)</h3><pre>{e(cfg_text)}</pre></div>")


def log_files() -> list[str]:
    """최근 날짜 폴더부터 'log_YYMMDD/파일명'."""
    if not LOG_ROOT.exists():
        return []
    return [f"{d.name}/{f.name}" for d in sorted(LOG_ROOT.glob("log_*"), reverse=True)
            for f in sorted(d.glob("*.log"))]


def tail(rel: str | None, n: int = 200, word: str = "") -> str:
    if not rel or rel not in log_files():  # 목록에 있는 파일만 (경로 조작 방지)
        return ""
    lines = (LOG_ROOT / rel).read_text(encoding="utf-8", errors="replace").splitlines()
    if word:
        lines = [x for x in lines if word.lower() in x.lower()]
    return "\n".join(lines[-n:]) or "(해당 줄 없음)"


def ping() -> str:
    """무료 모델 목록 조회로 자격 증명·네트워크만 확인 (요금 없음)."""
    t0 = time.monotonic()
    try:
        llm._get_client().models.list(limit=1)
    except Exception as ex:
        return f"❌ 연결 실패 ({time.monotonic() - t0:.1f}s): {type(ex).__name__}: {str(ex)[:200]}"
    return f"✅ 연결 정상 ({time.monotonic() - t0:.1f}s). 자격 증명이 받아들여졌어요."
