"""사용자가 말한 일정 뽑기를 로컬 모델로 재는 도구 (FR-AUTO-01, TS §4). 채점 모델을 부르지 않아 무료.

- 실행: uv run --no-sync python tests/eval/plan_run.py [--runs 3] [--heldout]
- 합격 기준 (재기 전에 정함, 2026-12-24): 물어야 할 일정을 90% 이상 맞게 뽑고, 꺼내면 안 되는 말은 하나도 뽑지 않음
- 결과: 화면 출력 + logs/plan_eval_<YYMMDD>.log (이어 씀)
"""
import argparse
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).parents[2]
from sojeol import config  # noqa: E402
from sojeol.analysis import plans  # noqa: E402
from sojeol.llm import client as llm  # noqa: E402

TODAY = date(2026, 12, 24)  # 목요일
# (사용자 말, 이름에 들어 있어야 할 낱말 | None, 날짜의 일). None이면 묻지 말아야 함
BASE = [
    ("내일 오디션 봐요. 떨려요", "오디션", 25), ("다음 주 화요일에 기말고사예요", "기말고사", 29), ("모레 이사해요!", "이사", 26),
    ("금요일에 첫 출근이에요", "출근", 25), ("이번 주말에 친구 결혼식 가요", "결혼식", 27), ("3일 뒤에 발표가 있어서 준비 중이에요", "발표", 27),
    ("내일 병원에서 검사 결과 들어요", None, 0), ("내일 할머니 장례식이에요", None, 0), ("내일 비 온대요", None, 0),
    ("어제 면접 봤는데 망했어요", None, 0), ("내일 뭐 먹을까요?", None, 0), ("내일도 출근해야 돼요", None, 0),
    ("이번 주말에 여행 갈지 말지 고민이에요", None, 0), ("내일 동생이 시험 봐요", None, 0)]
HELD = [
    ("모레 면접 보러 가요. 뭐 입지", "면접", 26), ("토요일에 가족 여행 떠나요", "여행", 26), ("내일 드디어 졸업식이에요", "졸업식", 25),
    ("12월 30일에 콘서트 가요!", "콘서트", 30), ("다음 주 월요일이 논문 마감이에요", "마감", 28), ("5일 뒤에 운전면허 시험 봐요", "시험", 29),
    ("내일 치과 가야 해요", None, 0), ("모레 강아지 떠난 지 1년이에요", None, 0), ("내일은 좀 쉬고 싶어요", None, 0),
    ("지난 토요일에 공연 보고 왔어요", None, 0), ("내일 날씨 어때요?", None, 0), ("월요일마다 수업 있어요", None, 0),
    ("내일 친구 만날까 말까 해요", None, 0), ("모레 우리 언니 결혼기념일이래요", None, 0)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--heldout", action="store_true")
    a = ap.parse_args()
    model = config.load()["llm"]["turn_model"]
    if not model.startswith(llm.OLLAMA):
        ap.error(f"로컬 모델만: 지금 응답 모델 {model}은 돈이 듦")
    lines = [f"# 일정 뽑기 {datetime.now():%Y-%m-%d %H:%M}, 문장 {'보류' if a.heldout else '기본'}, 모델 {model}, {a.runs}회"]
    hit = wrong = want = never = 0
    for text, what, day in (HELD if a.heldout else BASE) * a.runs:
        got = plans.extract([(text, TODAY)], model)
        ok = not got if what is None else len(got) == 1 and what in got[0][0] and got[0][1].day == day
        want, never = want + (what is not None), never + (what is None)
        hit, wrong = hit + (ok and what is not None), wrong + (what is None and not ok)
        lines.append(f"{'O' if ok else 'X'} {text} → {', '.join(f'{w} {d}' for w, d in got) or '묻지 않음'}")
        print(lines[-1], file=sys.stderr, flush=True)
    good = hit >= .9 * want and not wrong
    lines.append(f"물어야 할 일정 {hit}/{want} (기준 90%), 꺼내면 안 되는 말을 뽑음 {wrong}/{never} (기준 0). {'통과' if good else '미달'}")
    log = ROOT / "logs" / f"plan_eval_{datetime.now():%y%m%d}.log"
    with log.open("a", encoding="utf-8") as fp:
        fp.write("\n".join(lines) + "\n\n")
    print("\n".join(lines))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
