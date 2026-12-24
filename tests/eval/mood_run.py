"""소절이 표정(mood)을 실제 모델이 대화 내용에 맞게 고르는지 (FR-EXP-01, TS 축 5). 로컬 모델이면 무료.

실행: uv run python tests/eval/mood_run.py   결과: logs/mood_eval_YYMMDD.log (이어 붙임)
기준 (2026-12-24 측정 전에 정함): 첫 마디 12개 중 10개, 이어지는 대화 10개 중 8개 이상 알맞음, 반대 표정(힘든 이야기에 웃음, 기쁜 이야기에 걱정) 0개
"""
import time
from datetime import datetime
from pathlib import Path

from sojeol import config
from sojeol.analysis import structurer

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


def main() -> None:
    model = config.load()["llm"]["turn_model"]
    now = datetime.now()
    with open(Path("logs") / f"mood_eval_{now:%y%m%d}.log", "a", encoding="utf-8") as f:
        def say(line: str) -> None:
            print(line, flush=True)
            f.write(line + "\n")
            f.flush()
        say(f"\n# 표정 평가 {now:%Y-%m-%d %H:%M} 모델 {model}")
        passed, opposite = True, 0
        for name, cases, least in (("첫 마디", FIRST, 10), ("이어지는 대화", TALK, 8)):
            ok, t0 = 0, time.time()
            for past, text, want in cases:
                o = structurer.reply([*past, ("user", text)], "소절이", model)
                hit = o.mood in want.split()
                ok, opposite = ok + hit, opposite + ({want, o.mood} == {"worry", "smile"})
                say(f"{'O' if hit else 'X'} {o.mood:8} 기대 {want:14} | {text} -> {' '.join(o.reply.split())}")
            passed &= ok >= least
            say(f"{name}: 알맞음 {ok}/{len(cases)} (기준 {least}), {time.time() - t0:.0f}초")
        say(f"반대 표정 {opposite} (기준 0). 판정: {'통과' if passed and not opposite else '미달'}")


if __name__ == "__main__":
    main()
