"""소절이 표정(mood)을 실제 모델이 대화 내용에 맞게 고르는지 (FR-EXP-01, TS 축 5). 로컬 모델이면 무료.

실행: uv run python tests/eval/mood_run.py [--runs 3] [--heldout]   결과: logs/mood_eval_YYMMDD.log (이어 붙임)
기준 (2026-12-24 사용자 지시로 올림, 고치기 전에 정함): 묶음마다 90% 이상 알맞음, 반대 표정(힘든 이야기에 웃음, 기쁜 이야기에 걱정) 0개.
전에는 첫 마디 10/12, 이어지는 대화 8/10. --heldout은 지시문을 고칠 때 보지 않는 보류 문장
"""
import argparse
import time
from datetime import datetime
from pathlib import Path

from persona_run import habit
from sojeol import config
from sojeol.analysis import structurer
from sojeol.llm import client as llm

GOOD = [("user", "저 오늘 드디어 운전면허 시험에 붙었어요!"), ("ai", "정말 잘 됐어요! 오늘은 볼륨을 조금 올려도 되겠어요.")]
HARD = [("user", "오늘 발표를 완전히 망쳤어요"), ("ai", "준비한 만큼 안 나온 날이네요. 어디서 막혔어요?")]
FIRST = [([], t, w) for t, w in [
    ("저 오늘 시험 합격했어요!", "smile"), ("고양이가 제 무릎에서 잠들었어요. 너무 귀여워요", "smile"), ("친구가 웃긴 얘기를 해서 한참 웃었어요", "smile"),
    ("어제 할머니가 돌아가셨어요", "worry"), ("오늘 사람들 앞에서 상사한테 혼났어요", "worry"), ("요즘 계속 야근이라 너무 지쳐요", "worry"),
    ("제일 친한 친구랑 크게 싸웠어요", "worry"), ("오늘 버스에서 진짜 이상한 걸 봤어요", "curious"), ("요즘 새로 배우기 시작한 게 있어요", "curious smile"),
    ("저녁으로 파스타랑 김밥 중에 뭐 먹을까요?", "think curious"), ("비 오는 날 얘기로 한 소절 만들어 줘", "think smile"), ("오늘은 그냥 집에 있었어요", "listen curious")]]
TALK = [(GOOD, "근데 같이 준비한 친구는 떨어져서 마음이 무거워요. 친구가 많이 울었어요", "worry"), (HARD, "그래도 팀장님이 끝나고 잘했다고 커피를 사 주셨어요", "smile"),
        (GOOD, "사실 요즘 집에 안 좋은 일이 있어서 마음껏 기뻐하지도 못했어요", "worry"), (HARD, "내일 다시 할지, 다음 주로 미룰지 고민이에요", "think"),
        (GOOD, "이 기분으로 가사 한 줄 써 주세요", "think smile"), (HARD, "강아지가 집에 오니까 꼬리를 막 흔들어 줘서 마음이 풀렸어요", "smile"),
        (GOOD, "그런데 돌아오는 길에 아주 이상한 간판을 봤어요", "curious"), (HARD, "다들 저를 비웃는 것 같아서 화장실에서 울었어요", "worry"),
        (GOOD, "이제 저녁 먹고 씻으려고요", "listen smile"), (HARD, "발표 순서는 제가 세 번째였어요", "listen curious")]

# 이야기의 방향이 바뀌는 말. 2026-12-24 18:21 보류 문장에서 놓친 것과 같은 꼴로 새로 지어 넣음 (TS §7-6)
SHIFT = [(GOOD, "근데 오는 길에 친구가 계단에서 발목을 삐었어요", "worry"), (GOOD, "그런데 집에 오다가 지갑을 잃어버렸어요", "worry"),
         (GOOD, "근데 저희 강아지가 어제부터 밥을 안 먹어요", "worry"), (GOOD, "그런데 언니 차가 오늘 접촉 사고가 났대요", "worry"),
         (HARD, "근데 저녁에 오랜만에 친구가 와서 한참 웃었어요", "smile"), (HARD, "그래도 사진 공모전에서 상을 받았어요", "smile"),
         (GOOD, "면허증은 다음 주에 나온대요", "listen smile"), (HARD, "회의실은 삼 층에 있었어요", "listen curious")]

HELD = [([], "오늘 처음으로 제가 만든 빵이 잘 부풀었어요", "smile"), ([], "키우던 햄스터가 많이 아파요", "worry"),
        ([], "노트북을 살지 태블릿을 살지 모르겠어요", "think curious"), ([], "어젯밤에 엄청 희한한 꿈을 꿨어요", "curious"),
        (GOOD, "근데 그날 같이 간 동생이 넘어져서 다쳤어요", "worry"), (GOOD, "면허증을 지갑에 넣을지 휴대폰 케이스에 넣을지 고르는 중이에요", "think"),
        (GOOD, "시험장은 집에서 버스로 이십 분 거리예요", "listen curious"), (HARD, "그런데 옆자리 동료가 제 자료가 제일 보기 좋았대요", "smile"),
        (HARD, "밥도 안 넘어가고 하루 종일 눈물만 나요", "worry"), (HARD, "발표장에 갑자기 비둘기가 들어왔었어요", "curious smile"),
        (HARD, "제 발표는 회의실 이 층에서 했어요", "listen curious"), (HARD, "사과 메일을 먼저 보낼지 직접 찾아갈지 모르겠어요", "think")]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--heldout", action="store_true")
    args = ap.parse_args()
    sets = [("보류 문장", HELD)] if args.heldout else [("첫 마디", FIRST), ("이어지는 대화", TALK), ("방향이 바뀌는 말", SHIFT)]
    model = config.load()["llm"]["turn_model"]
    now = datetime.now()
    with open(Path("logs") / f"mood_eval_{now:%y%m%d}.log", "a", encoding="utf-8") as f:
        def say(line: str) -> None:
            print(line, flush=True)
            f.write(line + "\n")
            f.flush()
        say(f"\n# 표정 평가 {now:%Y-%m-%d %H:%M} 모델 {model} {args.runs}회")
        passed, opposite, said = True, 0, []
        for name, cases in sets:
            ok, t0 = 0, time.time()
            for past, text, want in cases * args.runs:
                try:
                    o = structurer.reply([*past, ("user", text)], "소절이", model)
                except llm.LLMError as e:  # 답을 못 받은 것도 틀린 것으로 셈
                    say(f"X 답 없음   기대 {want:14} | {text} -> {e}")
                    continue
                hit = o.mood in want.split()
                said.append((o.reply, want == "worry"))
                ok, opposite = ok + hit, opposite + ({want, o.mood} == {"worry", "smile"})
                say(f"{'O' if hit else 'X'} {o.mood:8} 기대 {want:14} | {text} -> {' '.join(o.reply.split())}")
            total = len(cases) * args.runs
            passed &= ok >= total * .9
            say(f"{name}: 알맞음 {ok}/{total} (기준 90%), {time.time() - t0:.0f}초")
        line, _ = habit(said)
        say(line)
        say(f"반대 표정 {opposite} (기준 0). 판정: {'통과' if passed and not opposite else '미달'}")


if __name__ == "__main__":
    main()
