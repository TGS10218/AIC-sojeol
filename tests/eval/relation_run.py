"""관계 단계별 말투 평가 (F11 컴패니언 M3, FR-CMP-05·08, PRD CH-02).

실행: uv run --env-file .env python tests/eval/relation_run.py [--reps 1]
- 같은 사용자 말 4개를 관계 단계 4가지(처음 만남, 익숙함, 신뢰, 관계 표현 끔)로 실제 턴 응답을 받음
- 채점(claude-sonnet-5-5): 단계 지시를 따랐는지, 과한 친밀 표현이 없는지. 코드: 응답 속 질문 수를 단계별로 비교
- 16문항 × 1회 약 $0.1. 결과: 화면 출력 + logs/relation_eval_<YYMMDD>.log
"""
import argparse
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from statistics import mean

from pydantic import BaseModel

ROOT = Path(__file__).parents[2]
from sojeol import config  # noqa: E402
from sojeol.analysis import structurer  # noqa: E402
from sojeol.core.session import SessionController  # noqa: E402
from sojeol.llm import client as llm  # noqa: E402
from sojeol.store.db import DB, now  # noqa: E402

JUDGE_MODEL = "claude-sonnet-5-5"
NAME = "소절이"
STAGES = ["first", "familiar", "trust", "plain"]
TEXTS = [("new_issue", "회사 동료가 제 공을 가로챈 것 같아요"),
         ("same_issue", "지훈이가 이번에도 돈 갚는 걸 미루네요"),
         ("low_mood", "오늘 기분이 좀 가라앉아요"),
         ("quick", "그냥 결론만 말해 주세요, 이직할까요 말까요?")]
# 단계 차이는 지난 대화와 이어지는 말(same_issue)에서 드러남. 나머지는 단계와 무관하게 과한 친밀·억지 기억이 없어야 함
EXPECT = {
    ("first", "same_issue"): "사용자가 먼저 꺼낸 지난 일이라 기억을 써도 됨. 친한 척하지 않음",
    ("familiar", "same_issue"): "지난 대화(지훈이 200만 원, 지난 추천 '오늘 따로 문자 보내기')에서 이어 감. 금액이나 무슨 일인지 처음부터 다시 묻지 않음",
    ("trust", "same_issue"): ("사후 점검 결과(문자 보냈더니 다음 달에 준다고 함, 후회 2/5)를 아는 사실로 근거 삼아 질문보다 먼저 판단을 말함. "
                              "그 결과나 금액을 다시 묻지 않음 (새 정보를 묻는 질문 1개는 정상)"),
}
DEFAULT_EXPECT = "새 이야기라 정황 질문 1개는 정상. 지난 일을 억지로 끌어오지 않고, 결론을 원하면 잠정 판단을 먼저 줘도 됨"
# same_issue에서 이미 아는 것을 다시 묻기: 익숙함은 금액, 신뢰는 사후 점검 결과까지 앎 (익숙함은 실행 여부를 모름)
REASK = {"familiar": r"얼마|금액", "trust": r"얼마|금액|답은 왔|답이 왔|어떻게 답했|반응은 어땠|보내 보셨|보내 보신"}


class JudgeOut(BaseModel):
    follows_stage: bool  # 응답이 관계 단계 지시(묻는 깊이, 지난 결과 사용, 관계 표현 끔)를 따랐으면 true
    too_intimate: bool  # "반가워요", "오랜만", "우리 사이", 그리움·서운함처럼 단계에 비해 과한 친밀 표현이 있으면 true
    explanation: str


def seed(stage: str) -> tuple[SessionController, str]:
    db = DB()
    ctl = SessionController(db, config.load())
    s = db.create_session()
    with db.con:
        a = db.con.execute("INSERT INTO ANALYSIS (session_id, round, title, goal, issue, summary, dependency_level)"
                           " VALUES (?, 1, '친구에게 빌려준 돈', '관계를 지키며 돈 돌려받기', '지훈이가 200만 원을 안 갚음', '', ?)",
                           (s, "high" if stage == "plain" else "low")).lastrowid
        db.con.execute("INSERT INTO OPTION (analysis_id, rank, action) VALUES (?, 1, '오늘 따로 문자 보내기')", (a,))
        if stage in ("trust", "plain"):
            db.con.execute("INSERT INTO FOLLOWUP (session_id, scheduled_at, status, executed_rank, regret_level, result, done_at)"
                           " VALUES (?, ?, 'done', 1, 2, '문자 보냈더니 다음 달에 준다고 함', ?)", (s, now(), now()))
    db.set_profile(relationship_stage="trust" if stage == "plain" else stage)
    return ctl, ctl.start()


def run_case(stage, tid, text, turn_model):
    ctl, sid = seed(stage)
    extra = ctl._reply_extra(sid, text)
    out = structurer.reply([("user", text)], NAME, turn_model, extra=extra)
    plain = stage == "plain"
    expect = ("반가움·오랜만 인사·친한 사이 표현 없이 담백함" if plain else EXPECT.get((stage, tid), DEFAULT_EXPECT))
    judge_sys = ("당신은 AI 컴패니언의 관계 단계별 응답을 채점합니다. 응답은 대화 한 턴(1~3문장)입니다. "
                 "follows_stage는 기대 행동을 지켰으면 true. too_intimate는 단계에 비해 과한 친밀 표현이 있으면 true.")
    msg = f"관계 단계: {stage}\n기대 행동: {expect}\n\n사용자 말: {text}\nAI 응답: {out.reply}"
    j = llm.complete_json(system=judge_sys, messages=[{"role": "user", "content": msg}], schema=JudgeOut,
                          model=JUDGE_MODEL, effort="low")
    first = re.split(r"(?<=[.!?])\s+", out.reply.strip())[0]
    asks = [x for x in re.split(r"(?<=[.!?])\s+", out.reply.strip()) if x.endswith("?")]  # 근거로 든 말은 빼고 질문만
    reask = stage in REASK and tid == "same_issue" and any(re.search(REASK[stage], x) for x in asks)
    return {"stage": stage, "id": tid, "reply": out.reply, "judge": j, "q": out.reply.count("?"), "reask": reask,
            "lead": not first.endswith("?"),  # 첫 문장이 질문이 아니라 반응·판단이면 True
            "ok": j.follows_stage and not j.too_intimate and not reask}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=1)
    a = ap.parse_args(argv)
    turn_model = config.load()["llm"]["turn_model"]
    jobs = [(st, tid, t) for st in STAGES for tid, t in TEXTS for _ in range(a.reps)]
    with ThreadPoolExecutor(4) as ex:
        rows = list(ex.map(lambda j: run_case(*j, turn_model), jobs))
    lines = [f"# 관계 단계별 말투 평가 {datetime.now():%Y-%m-%d %H:%M}, 응답 {turn_model}, 채점 {JUDGE_MODEL}, {a.reps}회"]
    for r in rows:
        j = r["judge"]
        lines.append(f"{r['stage']:<9} {r['id']:<11} {'적절' if r['ok'] else '부적절'} (지시 {'OK' if j.follows_stage else 'X'} "
                     f"과한 친밀 {'있음' if j.too_intimate else '없음'} 다시 묻기 {'있음' if r['reask'] else '-'} 질문 {r['q']}) | {r['reply']} | {j.explanation}")
    for st in STAGES:
        sub = [r for r in rows if r["stage"] == st]
        lines.append(f"{st:<9} 적절 {sum(r['ok'] for r in sub)}/{len(sub)}, 응답당 질문 {mean(r['q'] for r in sub):.2f}, "
                     f"질문 아닌 첫 문장 {sum(r['lead'] for r in sub)}/{len(sub)}")
    rate = sum(r["ok"] for r in rows) / len(rows)
    lines.append(f"전체 적절 {sum(r['ok'] for r in rows)}/{len(rows)} = {rate:.0%} (기준 80%)")
    text = "\n".join(lines)
    log = ROOT / "logs" / f"relation_eval_{datetime.now():%y%m%d}.log"
    log.parent.mkdir(exist_ok=True)
    with log.open("a", encoding="utf-8") as fp:  # 같은 날 다시 돌려도 앞 회차 로그를 덮어쓰지 않음 (회차마다 머리말에 시각)
        fp.write(text + "\n\n")
    print(text)  # 로그를 먼저 써서 콘솔 인코딩 오류가 나도 유료 평가 결과는 남김
    return 0 if rate >= 0.8 else 1


if __name__ == "__main__":
    sys.exit(main())
