"""추천 품질 규칙 검사 (LLM 호출 없음, 비용 0).

실행: uv run python tests/eval/reco_checks.py [DB 경로, 기본 data/mwonil.db]
저장된 OPTION을 분석 회차별로 채점한다. 사람 판단이 필요한 항목(뻔함, 주어·목적어 생략)은 LLM 판정 몫이라 여기서 보지 않는다.
"""
import re
import sqlite3
import statistics
import sys

ASK = re.compile(r"\?\s*$")  # mindset.md: reason은 묻는 말로 끝내지 않음
QUOTED_RULE = re.compile(r"['\"‘“][^'\"’”]{4,}(다|요)['\"’”]")  # 따옴표 안에 규칙 문장을 통째로 넣은 action
MAX_REASON = 50  # mindset.md: reason은 길어도 50자


def check(options: list[dict]) -> dict:
    reasons = [o["reason"].strip() for o in options]
    dirs = [o["direction"] for o in options if o.get("direction")]
    return {
        "no_question": sum(not ASK.search(r) for r in reasons) / len(reasons),
        "short_reason": sum(len(r) <= MAX_REASON for r in reasons) / len(reasons),
        "no_quoted_rule": sum(not QUOTED_RULE.search(o["action"]) for o in options) / len(options),
        "count_ok": 3 <= len(options) <= 5,
        "distinct_dir": len(set(dirs)) / len(dirs) if dirs else None,  # 1.0 = 방향이 모두 다름
        "reason_len_med": statistics.median(len(r) for r in reasons),
    }


def main(db_path: str) -> None:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    cols = {r[1] for r in con.execute("PRAGMA table_info(OPTION)")}
    rows = con.execute(f"SELECT o.*, a.kept_at, a.issue FROM OPTION o JOIN ANALYSIS a ON a.id = o.analysis_id "
                       f"ORDER BY a.kept_at, o.analysis_id, o.rank").fetchall()
    by: dict[int, list] = {}
    for r in rows:
        by.setdefault(r["analysis_id"], []).append(r)
    keys = ["no_question", "short_reason", "no_quoted_rule", "distinct_dir", "reason_len_med"]
    print("| 분석 | 저장 시각 | 쟁점 | 항목 수 | " + " | ".join(keys) + " |")
    print("|---" * (4 + len(keys)) + "|")
    scores = []
    for aid, opts in by.items():
        s = check([{k: o[k] for k in o.keys() if k in cols | {"direction"}} for o in opts])
        scores.append(s)
        cell = lambda v: "-" if v is None else (f"{v:.2f}" if isinstance(v, float) else str(v))
        print(f"| {aid} | {(opts[0]['kept_at'] or '저장 전')[:16]} | {opts[0]['issue'][:24]} | {len(opts)} | "
              + " | ".join(cell(s[k]) for k in keys) + " |")
    for k in ["no_question", "short_reason", "no_quoted_rule"]:
        print(f"{k} 평균: {statistics.mean(s[k] for s in scores):.2f} ({len(scores)}회차, {len(rows)}개 항목)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/mwonil.db")
