"""의존 수준 (Model Spec §4-1)."""


def level(sessions_7d: int, same_issue_7d: int, executed: int, done: int, cfg: dict) -> str:
    d = cfg["dependency"]
    if sessions_7d >= d["high"]["sessions_7d"] or same_issue_7d >= d["high"]["same_issue_7d"]:
        return "high"
    accept = executed / done if done >= d["mid"]["accept_min"] else 0
    if (sessions_7d >= d["mid"]["sessions_7d"] or same_issue_7d >= d["mid"]["same_issue_7d"]
            or accept >= d["mid"]["accept_ratio"]):
        return "mid"
    return "low"
