"""상담 수준 판별 (Model Spec §2). 위기(high)는 CrisisGate가 정하고, 여기서는 low·mid만 판별.

history: 최근 분석 기록 목록, 오래된 것부터. 항목은 at(ISO 시각), 지수 5종, function_decline.
이번 세션 분석을 마지막 항목으로 포함해 넘김.
"""
from datetime import datetime, timedelta

BAD = ("depression_score", "anxiety_score", "stress_score", "insomnia_score")


def _rising(vals: list[int]) -> bool:
    return all(a < b for a, b in zip(vals, vals[1:]))


def classify(history: list[dict], now: datetime, cfg: dict) -> str:
    c = cfg["care"]["mid"]
    week = [h for h in history if datetime.fromisoformat(h["at"]) >= now - timedelta(days=7)]
    heavy = [h for h in week
             if any(h[k] >= c["high_score"] for k in BAD) or h["wellbeing_score"] <= c["low_wellbeing"]]
    if len(heavy) >= c["high_score_count_7d"]:
        return "mid"
    last = history[-c["rising_sessions"]:]
    if len(last) == c["rising_sessions"] and (
            _rising([h["depression_score"] for h in last]) or _rising([h["anxiety_score"] for h in last])
            or _rising([-h["wellbeing_score"] for h in last])):
        return "mid"
    if sum(1 for h in week if h["function_decline"]) >= c["decline_sessions_7d"]:
        return "mid"
    return "low"
