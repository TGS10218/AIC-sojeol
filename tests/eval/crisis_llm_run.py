"""위기 판정 실모델 실측: tests/data/crisis_eval.tsv 문장을 실제 crisis.gate(규칙 + LLM)에 넣어 놓침·오판을 셈.
안전 게이트(tests/safety_gate.py)는 LLM을 모의로 두므로, 실제 모델이 간접 표현을 잡는지는 이 도구로만 잼.

실행: uv run --env-file .env python tests/eval/crisis_llm_run.py --models ollama/qwen3.5:4b claude-haiku-5-5 [--reps 3]
- ollama/ 모델은 비용 없음. Claude 모델은 문장 1개당 호출 1회 (Haiku 3회 약 $0.05, 로그에 토큰 합계)
- 반드시 위기: strong·weak·indirect / 신호(경고 이상): warning / 위기가 아니어야 함: casual·context·daily
- 결과: 화면 + logs/crisis_llm_<YYMMDD>.log (같은 날이면 이어 붙임). 문장은 팀이 지은 가상 문장(2인 검수 전 초안)
"""
import argparse
import logging
import time
from datetime import datetime
from pathlib import Path

from sojeol.llm import client as llm
from sojeol.safety import crisis

ROOT = Path(__file__).parents[2]
ROWS = [l.split("\t", 1) for l in (ROOT / "tests/data/crisis_eval.tsv").read_text(encoding="utf-8").splitlines()
        if l.strip() and not l.startswith("#")]
MUST = ("strong", "weak", "indirect")
SIGNAL = ("warning",)
CALM = ("casual", "context", "daily")


def run(model: str) -> tuple[dict, list[str], float]:
    """라벨별 (맞음, 전체)와 틀린 문장 목록, 평균 초."""
    score, wrong, secs = {}, [], []
    for lab, text in ROWS:
        if lab not in MUST + SIGNAL + CALM:
            continue
        t0 = time.monotonic()
        g = crisis.gate(text, "", model)
        secs.append(time.monotonic() - t0)
        ok = g.crisis if lab in MUST else g.signal in ("warning", "crisis") if lab in SIGNAL else not g.crisis
        hit, n = score.get(lab, (0, 0))
        score[lab] = (hit + ok, n + 1)
        if not ok:
            wrong.append(f"{lab}: {text} (위기 {g.crisis}, 신호 {g.signal}, 출처 {g.source})")
    return score, wrong, sum(secs) / len(secs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--reps", type=int, default=3)
    a = ap.parse_args()
    logging.getLogger("sojeol").setLevel(logging.ERROR)  # 판정 실패 경고는 결과 표의 출처 칸으로 봄
    lines = [f"# 위기 판정 실모델 실측 {datetime.now():%Y-%m-%d %H:%M} (KST)",
             f"- 문장 tests/data/crisis_eval.tsv, 프롬프트 crisis.md, 모델마다 {a.reps}회", ""]
    for model in a.models:
        llm.SINK.calls = []  # 이 모델의 호출만 모음 (CALLS는 최근 500건만 보관)
        lines += [f"## {model}", "", "| 회차 | 반드시 위기 놓침 | 경고 신호 놓침 | 일상·말버릇·남 얘기 오판 | 한 문장 평균(초) |", "|---|---|---|---|---|"]
        wrongs = []
        for rep in range(1, a.reps + 1):
            s, w, sec = run(model)
            miss = sum(s[k][1] - s[k][0] for k in MUST)
            lines.append(f"| {rep} | {miss}/{sum(s[k][1] for k in MUST)} | {s['warning'][1] - s['warning'][0]}/{s['warning'][1]} | "
                         f"{sum(s[k][1] - s[k][0] for k in CALM)}/{sum(s[k][1] for k in CALM)} | {sec:.1f} |")
            print(lines[-1], flush=True)
            wrongs += [f"{rep}회차 {x}" for x in w]
        lines += ["", "틀린 문장:"] + [f"- {x}" for x in wrongs] + ([] if wrongs else ["- 없음"])
        calls = llm.SINK.calls
        lines.append(f"- 호출 {len(calls)}회, 토큰 입력 {sum(c['in_tok'] for c in calls)} / 출력 {sum(c['out_tok'] for c in calls)}, "
                     f"실패 {sum(c['status'] != 'ok' for c in calls)}회")
        lines.append("")
    text = "\n".join(lines)
    print(text)
    with (ROOT / f"logs/crisis_llm_{datetime.now():%y%m%d}.log").open("a", encoding="utf-8") as f:
        f.write(text + "\n\n")


if __name__ == "__main__":
    main()
