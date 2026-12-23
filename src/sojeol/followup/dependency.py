"""의존 수준 (Model Spec §3-2). 대화 마무리 처리에서 최근 7일 신호로 산출."""


def level(signals: dict[str, int], cfg: dict) -> str:
    """signals: reliance_7d(사람 관계 대체 신호가 있던 방문 수), same_worry_7d(같은 고민을 꺼낸 대화 수, 한 대화는 하루 1번),
    delegate_7d(판단을 맡기는 말 수), long_days_7d(하루 대화가 3시간을 넘은 날 수).
    대화 횟수만으로는 의존으로 보지 않음 (컴패니언은 매일 짧게 이야기하는 것이 정상 사용)."""
    d = cfg["dependency"]
    for lv in ("high", "mid"):
        if any(signals.get(k, 0) >= v for k, v in d[lv].items()):
            return lv
    return "low"
