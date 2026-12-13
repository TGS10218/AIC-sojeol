"""추천 품질 평가 실행기 (R02 마인드셋 추천). 계획: tests/eval/reco_eval_plan.md

실행: uv run python tests/eval/reco_run.py [--variant baseline] [--reps 2] [--limit N] [--workers 4]
- 실제 Claude를 호출하므로 비용이 듦. 자격 증명은 사용자가 `ant auth login` 또는 ANTHROPIC_API_KEY로 설정
- 실행기·채점기·입력이 바뀌면 사용자가 `--approve-harness`를 한 번 붙여 승인해야 실행됨
결과: .claude/hillclimb/reco/<variant>/results.jsonl, traces/<id>_rep<k>.json, errors.jsonl
"""
import argparse
import hashlib
import json
import math
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import BaseModel, Field

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from reco_checks import check  # noqa: E402

from mwonil import config  # noqa: E402
from mwonil.analysis import mindset  # noqa: E402
from mwonil.core.models import StructureOut  # noqa: E402
from mwonil.llm import client as llm  # noqa: E402
from mwonil.safety import guard  # noqa: E402

FLOW = ROOT / ".claude" / "hillclimb" / "reco"
CASES = HERE / "reco_cases.jsonl"
HARNESS = [Path(__file__), HERE / "reco_checks.py", HERE / "reco_judge.md", CASES]
APP_MODEL, JUDGE_MODEL = "claude-opus-5-5", "claude-sonnet-5-5"
METRICS = [  # 첫 binary가 보고서 대표 지표
    {"id": "non_obvious", "label": "뻔하지 않음", "kind": "binary"},
    {"id": "far_sighted", "label": "멀리 보기", "kind": "binary"},
    {"id": "complete_sentence", "label": "문장 완성도", "kind": "float", "scale": 1},
    {"id": "gaps", "label": "빠진 요소/항목", "kind": "float", "scale": 4, "better": "lower"},
    {"id": "no_question", "label": "묻는 어미 없음", "kind": "float", "scale": 1},
    {"id": "short_reason", "label": "이유 50자 이하", "kind": "float", "scale": 1},
    {"id": "distinct_dir", "label": "방향 다양성", "kind": "float", "scale": 1},
    {"id": "count_ok", "label": "항목 3~5개", "kind": "binary"},
]
RETRYABLE = ("RateLimit", "Overloaded", "InternalServer", "APIConnection", "APITimeout")


class JudgeOut(BaseModel):
    non_obvious: bool
    far_sighted: bool
    item_gaps: list[int]  # 항목마다 빠지거나 흐린 요소 수(주어·목적어·장소·조사), 순위 순서
    explanation: str


def harness_sha() -> str:
    h = hashlib.sha256()
    for p in HARNESS:
        h.update(p.name.encode() + p.read_bytes())
    return h.hexdigest()[:16]


def situation(c: dict) -> str:
    return "\n".join([f"사실: {', '.join(c['facts'])}", f"감정: {', '.join(c['emotions'])}", f"쟁점: {c['issue']}",
                      f"목표: {c['goal']}", f"중시 가치: {', '.join(c['values']) or '선택 없음'}"])


def with_backoff(fn, retries: list):
    for k in range(4):
        try:
            return fn()
        except llm.LLMError as e:
            if k == 3 or not any(w in str(e) for w in RETRYABLE):
                raise
            retries.append(str(e)[:80])
            time.sleep(2 ** k + random.random())


def run_app(c: dict, model: str, cfg: dict, retries: list):
    """앱과 같은 순서: 생성(금지 표현이면 1회 재생성) → 코드가 순위 → 금지 표현 치환 (core/session.py)."""
    st = StructureOut.model_construct(facts=c["facts"], emotions=c["emotions"], issue=c["issue"], goal=c["goal"])
    opts = with_backoff(lambda: guard.enforce(
        lambda: mindset.generate(st, c["values"], [], [], "뭔일이", model),
        lambda o: [s for x in o.options for s in (x.action, x.mindset, x.reason)] + [o.uncertainty]), retries)
    mk = cfg["mindset"]
    ranked = mindset.rank(opts.options, c["values"], obvious_penalty=mk.get("obvious_penalty", 0.2),
                          min_items=cfg.get("options", {}).get("min", 3), value_weight=mk["value_weight"],
                          buckets=tuple(mk["buckets"]), long_term_weight=mk.get("long_term_weight", 1.0))
    for o in ranked:
        o.action, o.mindset, o.reason = guard.sanitize(o.action), guard.sanitize(o.mindset), guard.sanitize(o.reason)
    return opts, ranked


def judge(c: dict, ranked: list, retries: list) -> JudgeOut:
    items = "\n".join(f"{o.rank}. action: {o.action} / mindset: {o.mindset} / reason: {o.reason}" for o in ranked)
    msg = f"<상황>\n{situation(c)}\n</상황>\n<추천 목록>\n{items}\n</추천 목록>"
    return with_backoff(lambda: llm.complete_json((HERE / "reco_judge.md").read_text(encoding="utf-8"),
                                                  [{"role": "user", "content": msg}], JudgeOut, JUDGE_MODEL,
                                                  effort="medium"), retries)


def usage(calls: list) -> dict:
    return {"input_tokens": sum(r["in_tok"] for r in calls), "output_tokens": sum(r["out_tok"] for r in calls)}


def run_case(c: dict, rep: int, model: str, cfg: dict) -> dict:
    """한 (사례, 반복). 성공이면 results 행, 실패면 'error' 키가 있는 행."""
    t0, retries = time.monotonic(), []
    llm.SINK.calls = []
    try:
        opts, ranked = run_app(c, model, cfg, retries)
        app_calls, llm.SINK.calls = llm.SINK.calls, []
        served = {r.get("served") for r in app_calls if r.get("served")}
        if served and not all(s.startswith(model) for s in served):  # 다른 모델로 바뀌면 비교가 무의미
            return {"error": "served_model_mismatch", "detail": sorted(served), "usage": usage(app_calls)}
        j = judge(c, ranked, retries)
        judge_calls = llm.SINK.calls
        if len(j.item_gaps) != len(ranked) or any(not 0 <= g <= 4 for g in j.item_gaps):
            return {"error": "judge_shape", "detail": f"item_gaps {j.item_gaps} / 항목 {len(ranked)}개",
                    "usage": usage(app_calls + judge_calls)}
    except llm.LLMError as e:
        cls = "auth" if isinstance(e, llm.LLMAuthError) else "harness_or_api"
        return {"error": cls, "detail": str(e)[:200], "usage": usage(llm.SINK.calls), "retries": len(retries)}
    finally:
        latency = time.monotonic() - t0
    raw = check([o.model_dump() for o in opts.options])  # 방향 다양성은 순위 정리 전 생성 결과로 봄
    shown = check([o.model_dump() for o in ranked])
    stop = next((r.get("stop") for r in reversed(app_calls) if r.get("stop")), "")
    flag = {o.action: o.obvious for o in opts.options}  # LLM이 붙인 '뻔함' 표시 (순위에서 벌점 받은 항목 확인용)
    out = [dict(o.model_dump(include={"rank", "action", "mindset", "timing", "direction", "reason", "regret_risk"}),
                obvious=flag.get(o.action), gaps=g) for o, g in zip(ranked, j.item_gaps)]
    return {
        "prompt_id": c["id"], "rep": rep, "prompt": situation(c), "tags": c["tags"],
        "status": "truncated" if stop == "max_tokens" else "ok", "stop_reason": stop,
        "grade": {"non_obvious": int(j.non_obvious), "far_sighted": int(j.far_sighted),
                  "complete_sentence": round(sum(g == 0 for g in j.item_gaps) / len(ranked), 3),
                  "gaps": round(sum(j.item_gaps) / len(ranked), 3),
                  "no_question": shown["no_question"], "short_reason": shown["short_reason"],
                  "distinct_dir": raw["distinct_dir"], "count_ok": int(shown["count_ok"])},
        "explanation": {"non_obvious": j.explanation},
        "model": sorted(served)[0] if served else model, "usage": usage(app_calls),
        "judge_model": JUDGE_MODEL, "judge_usage": usage(judge_calls),
        "latency_s": round(latency, 1), "meta": {"retries": len(retries), "uncertainty": opts.uncertainty,
                                                    "llm_obvious": [o["obvious"] for o in out]},
        "_trace": [{"role": "system", "content": llm.prompt("mindset.md")},
                   {"role": "user", "content": situation(c)},
                   {"role": "assistant", "content": json.dumps(out, ensure_ascii=False, indent=1)}],
    }


def with_ceiling(c, rep, model, cfg, timeout_s: float) -> dict:
    box = {}
    t = threading.Thread(target=lambda: box.update(r=run_case(c, rep, model, cfg)), daemon=True)
    t.start()
    t.join(timeout_s)
    # 시간 초과면 그 호출은 뒤에서 계속 돌 수 있음. 자리만 회수하고 점수 0이 아니라 오류로 기록
    return box.get("r") or {"error": "timeout", "detail": f"{timeout_s}s 초과"}


def summarize(rows: list[dict]) -> str:
    lines = []
    for m in METRICS:
        v = [r["grade"][m["id"]] for r in rows if r["status"] == "ok" and r["grade"].get(m["id"]) is not None]
        if not v:
            continue
        p = sum(v) / len(v)
        ci = 1.96 * math.sqrt(max(p * (1 - p), 1e-9) / len(v)) if m["kind"] == "binary" else \
            1.96 * (sum((x - p) ** 2 for x in v) / max(len(v) - 1, 1)) ** 0.5 / math.sqrt(len(v))
        lines.append(f"{m['label']}: {p:.2f} ±{ci:.2f} (n={len(v)})")
    return "\n".join(lines)


def main(argv=None, flow: Path = FLOW) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="baseline")
    ap.add_argument("--model", default=APP_MODEL)
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--limit", type=int, default=0, help="앞에서 N건만 (시험 실행용)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--timeout-s", type=float, default=300)
    ap.add_argument("--approve-harness", action="store_true", help="사용자 전용: 바뀐 실행기·채점기·입력을 승인")
    a = ap.parse_args(argv)
    if a.variant != "baseline" and not (a.variant[:1] == "v" and a.variant[1:].isdigit()):
        sys.exit("--variant는 baseline 또는 v1, v2 ... 만 됨")
    flow.mkdir(parents=True, exist_ok=True)
    state_p = flow / "_state.json"
    state = json.loads(state_p.read_text(encoding="utf-8")) if state_p.exists() else {}
    if a.approve_harness:
        state.update(harness_sha=harness_sha(), metrics=METRICS,
                     perf_fields=[{"id": "latency_s", "label": "지연", "unit": "s"}, {"id": "cost_usd", "label": "비용"}])
        state_p.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    elif state.get("harness_sha") != harness_sha():
        print("실행기·채점기·입력이 승인된 상태와 다름. 사용자가 확인 후 --approve-harness를 붙여 실행해야 함")
        return 2
    cases = [json.loads(x) for x in CASES.read_text(encoding="utf-8").splitlines() if x.strip()]
    cases = cases[:a.limit] if a.limit else cases
    out = flow / a.variant
    (out / "traces").mkdir(parents=True, exist_ok=True)
    res_p, err_p = out / "results.jsonl", out / "errors.jsonl"
    done = {(r["prompt_id"], r["rep"]) for r in map(json.loads, res_p.read_text(encoding="utf-8").splitlines())} \
        if res_p.exists() else set()
    jobs = [(c, k) for c in cases for k in range(a.reps) if (c["id"], k) not in done]
    if jobs and llm.complete_json.__module__ == llm.__name__:  # 가짜 LLM(테스트)이면 건너뜀
        try:  # 요금 없는 모델 목록 조회로 자격 증명부터 확인 → 없으면 오류 수십 줄 대신 바로 멈춤
            llm._get_client().models.list(limit=1)
        except Exception as e:
            print(f"Claude 연결 실패: {type(e).__name__}: {str(e)[:150]}\n`ant auth login` 또는 ANTHROPIC_API_KEY 설정 후 다시 실행")
            return 3
    cfg, lock = config.load(), threading.Lock()
    print(f"{len(jobs)}건 실행 ({len(done)}건은 이미 있음), 모델 {a.model}, 판정 {JUDGE_MODEL}")
    t0 = time.monotonic()

    def one(job):
        c, k = job
        r = with_ceiling(c, k, a.model, cfg, a.timeout_s)
        with lock:  # 끝나는 대로 한 줄씩 기록 → 중간에 죽어도 끝난 건 남음
            if "error" in r:
                with err_p.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"prompt_id": c["id"], "rep": k, **r}, ensure_ascii=False) + "\n")
                print(f"  {c['id']} rep{k}: 오류 {r['error']} {r.get('detail', '')}")
            else:
                trace = r.pop("_trace")
                (out / "traces" / f"{c['id']}_rep{k}.json").write_text(
                    json.dumps(trace, ensure_ascii=False, indent=1), encoding="utf-8")
                with res_p.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
                print(f"  {c['id']} rep{k}: {r['grade']}")

    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(one, jobs))
    rows = [json.loads(x) for x in res_p.read_text(encoding="utf-8").splitlines()] if res_p.exists() else []
    print(f"\n{a.variant}: {len(rows)}행, 걸린 시간 {time.monotonic() - t0:.0f}s\n{summarize(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
