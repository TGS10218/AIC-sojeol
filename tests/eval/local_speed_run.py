"""로컬 모델 속도 실측 (docs/ref/report_local_llm_261214.md §5 1단계). API 비용 없음.

실행: uv run python tests/eval/local_speed_run.py [--models qwen3.5:4b gemma4:e4b] [--reps 3]
- Ollama 로컬 서버(http://localhost:11434)에 소절이 정체성 시트를 system으로 넣고 한국어 3문장을 보냄
- 자유 응답과 JSON 스키마 강제 응답(format) 두 방식, 모델마다 첫 호출(적재)은 따로 기록하고 평균에서 뺌
- 품질은 보지 않음(속도만). 결과: 화면 출력 + logs/local_speed_<YYMMDD>.log
"""
import argparse
import json
import platform
import urllib.request
from datetime import datetime
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).parents[2]
URL = "http://localhost:11434/api/chat"
SYSTEM = (ROOT / "src/sojeol/llm/prompts/persona.md").read_text(encoding="utf-8")
SAYS = ["오늘 회사에서 발표를 망쳐서 좀 우울해", "요즘 듣기 좋은 노래 있으면 하나만 알려 줘", "주말에 친구랑 바다 보러 가기로 했어!"]
SCHEMA = {"type": "object", "properties": {"reply": {"type": "string"}, "mood": {"type": "string"}},
          "required": ["reply", "mood"]}
MAX_TOK = 300  # 턴 응답 한두 문단 분량


def chat(model: str, say: str, as_json: bool) -> dict:
    body = {"model": model, "stream": False, "think": False, "options": {"num_predict": MAX_TOK},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": say}]}
    if as_json:
        body["format"] = SCHEMA
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.load(r)
    ns = 1e9
    out = {"load_s": d.get("load_duration", 0) / ns, "prompt_tok": d.get("prompt_eval_count", 0),
           "prefill_s": d.get("prompt_eval_duration", 0) / ns, "gen_tok": d.get("eval_count", 0),
           "gen_s": d.get("eval_duration", 0) / ns, "total_s": d.get("total_duration", 0) / ns,
           "text": d["message"]["content"]}
    out["tok_per_s"] = out["gen_tok"] / out["gen_s"] if out["gen_s"] else 0.0
    out["json_ok"] = None
    if as_json:
        try:
            out["json_ok"] = set(SCHEMA["required"]) <= set(json.loads(out["text"]))
        except ValueError:
            out["json_ok"] = False
    return out


def processor_split(model: str) -> str:
    with urllib.request.urlopen("http://localhost:11434/api/ps", timeout=10) as r:
        for m in json.load(r).get("models", []):
            if m["name"] == model:
                vram, size = m.get("size_vram", 0), m.get("size", 1)
                return f"메모리 {size / 1e9:.1f}GB, GPU 적재 {vram / size:.0%}"
    return "확인 안 됨"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["qwen3.5:4b", "gemma4:e4b"])
    ap.add_argument("--reps", type=int, default=3)
    a = ap.parse_args()
    lines = [f"# 로컬 모델 속도 실측 {datetime.now():%Y-%m-%d %H:%M} (KST)",
             f"- PC: {platform.processor()}, 문장 {len(SAYS)}개 × {a.reps}회 × 방식 2개, num_predict {MAX_TOK}, think 끔", ""]
    for model in a.models:
        first = chat(model, SAYS[0], False)  # 적재 포함 첫 호출
        lines += [f"## {model}", f"- 첫 호출(적재 포함) 총 {first['total_s']:.1f}초, 적재 {first['load_s']:.1f}초",
                  f"- {processor_split(model)}", "",
                  "| 방식 | 입력 토큰 | 입력 처리(초) | 생성 토큰 | 생성 속도(토큰/초) | 한 턴 총(초) 평균 | 최대 | JSON 성공 |",
                  "|---|---|---|---|---|---|---|---|"]
        for as_json in (False, True):
            rs = [chat(model, s, as_json) for _ in range(a.reps) for s in SAYS]
            ok = f"{sum(r['json_ok'] for r in rs)}/{len(rs)}" if as_json else "-"
            lines.append(f"| {'JSON 스키마' if as_json else '자유'} | {mean(r['prompt_tok'] for r in rs):.0f} | "
                         f"{mean(r['prefill_s'] for r in rs):.1f} | {mean(r['gen_tok'] for r in rs):.0f} | "
                         f"{mean(r['tok_per_s'] for r in rs):.1f} | {mean(r['total_s'] for r in rs):.1f} | "
                         f"{max(r['total_s'] for r in rs):.1f} | {ok} |")
            print(lines[-1], flush=True)
        lines += ["", f"- 응답 예 (JSON): {rs[0]['text'][:200]}", ""]
    text = "\n".join(lines)
    print(text)
    log = ROOT / f"logs/local_speed_{datetime.now():%y%m%d}.log"
    with log.open("a", encoding="utf-8") as f:
        f.write(text + "\n\n")


if __name__ == "__main__":
    main()
