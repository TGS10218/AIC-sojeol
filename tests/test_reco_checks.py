import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("reco_checks", Path(__file__).parent / "eval" / "reco_checks.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)


def opt(action="치과 예약하기", reason="뿌리 쪽 금은 사진으로만 확인돼요.", direction=None):
    return {"action": action, "reason": reason, "direction": direction}


def test_question_and_length_and_quote():
    s = rc.check([
        opt(reason="모임 전에 따로 물어보면 지훈도 체면 상하지 않고 답할 여지가 생기지 않을까요?"),
        opt(action="'다시 아프거나 색 변하면 그날 바로 간다' 기준 정해두기"),
        opt(),
        opt(reason="가" * 51),
    ])
    assert s["no_question"] == 0.75
    assert s["short_reason"] == 0.75
    assert s["no_quoted_rule"] == 0.75
    assert s["count_ok"] and s["distinct_dir"] is None


def test_distinct_direction():
    s = rc.check([opt(direction="기록·증거"), opt(direction="기록·증거"), opt(direction="미래 대비")])
    assert round(s["distinct_dir"], 2) == 0.67 and s["count_ok"]
