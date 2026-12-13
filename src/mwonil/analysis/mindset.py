"""추천 항목 생성, 후회 계산, 순위 (SDD §3-4, §4)."""
from mwonil.core.models import AXES, Axes, OptionItem, OptionsOut, RankedOption, StructureOut
from mwonil.llm import client as llm

# 중시 가치 → 가중치를 올릴 축 (SDD §4). 사용자가 직접 추가한 태그는 축 없이 LLM의 value_fit 판단에만 쓰임
VALUE_AXIS = {"관계": "relationship", "안정": "reversibility", "성장": "long_term",
              "가족": "relationship", "건강": "long_term", "현실성": "feasibility", "마음 편함": "reversibility"}


def score(axes: Axes, values: list[str], value_weight: float = 1.5,
          buckets: tuple[float, float] = (0.33, 0.66), long_term_weight: float = 1.0,
          axis_mult: dict[str, float] | None = None) -> tuple[float, str]:
    boosted = {VALUE_AXIS[v] for v in values if v in VALUE_AXIS}
    w = {k: value_weight if k in boosted else 1.0 for k in AXES}
    w["long_term"] *= long_term_weight  # 당장 편한 것보다 1년 뒤 이득을 더 쳐줌 (MVP v0.6.0)
    for k, m in (axis_mult or {}).items():  # 사후 점검으로 배운 사용자별 축 가중치 (MVP v0.7.0)
        w[k] *= m
    n = {k: (getattr(axes, k) - 1) / 4 for k in AXES}
    fit = sum(w[k] * n[k] for k in AXES) / sum(w.values())
    regret = round(1 - fit, 4)
    return regret, bucket(regret, buckets)


def bucket(regret: float, buckets: tuple[float, float] = (0.33, 0.66)) -> str:
    return "low" if regret < buckets[0] else "mid" if regret < buckets[1] else "high"


def rank(options: list[OptionItem], values: list[str], obvious_penalty: float = 0.2, min_items: int = 3,
         **kw) -> list[RankedOption]:
    scored = [(score(o.axes, values, **kw), -o.axes.value_fit, i, o) for i, o in enumerate(options)]
    # 순위용 점수 = regret + 뻔한 조언 벌점 (표시하는 후회 점수는 그대로) → value_fit 높은 쪽 → LLM 출력 순서
    scored.sort(key=lambda t: (t[0][0] + (obvious_penalty if t[3].obvious else 0), t[1], t[2]))
    # 같은 방향(direction)은 사용자에게 한 조언으로 묶여 보임 → 방향마다 가장 좋은 항목만 두고,
    # 그래도 min_items개가 안 되면 겹친 항목을 맨 뒤에 채움 (MVP v0.7.0)
    seen: set[str] = set()
    uniq, dup = [], []
    for t in scored:
        (dup if t[3].direction in seen else uniq).append(t)
        seen.add(t[3].direction)
    scored = uniq + dup[:max(0, min_items - len(uniq))]
    return [RankedOption(rank=r, action=o.action, mindset=o.mindset, timing=o.timing, direction=o.direction,
                         regret_score=s[0], regret_risk=s[1], reason=o.reason, axes=o.axes)
            for r, (s, _, _, o) in enumerate(scored, 1)]


def personal_mult(records: list[tuple[dict, int]], step: float = 0.1, lo: float = 0.7,
                  hi: float = 1.5) -> dict[str, float]:
    """사후 점검 기록 → 축별 가중치 배수. records: (실행한 항목의 축 점수 1~5, 후회 정도 1~5).
    후회가 적었던 항목이 높게 받은 축은 더 무겁게, 후회가 컸던 항목의 축은 가볍게 (MVP v0.7.0)."""
    mult = dict.fromkeys(AXES, 1.0)
    for axes, regret in records:
        good = (3 - regret) / 2  # 후회 1 → +1, 5 → -1
        for k in AXES:
            mult[k] += step * good * (axes[k] - 3) / 2
    return {k: round(min(hi, max(lo, v)), 3) for k, v in mult.items()}


def generate(structure: StructureOut, values: list[str], past_followups: list[str],
             similar_cases: list[str], assistant_name: str, model: str, user_title: str = "사용자님",
             extra: str = "") -> OptionsOut:
    lines = [
        f"사실: {', '.join(structure.facts)}",
        f"감정: {', '.join(structure.emotions)}",
        f"쟁점: {structure.issue}",
        f"목표: {structure.goal}",
        f"중시 가치: {', '.join(values) or '선택 없음'}",
    ]
    if past_followups:  # FR-MND-08(점검 기록 반영)
        lines.append("지난 추천을 실행해 본 기록:\n- " + "\n- ".join(past_followups))
    if similar_cases:
        lines.append("유사 사례 패턴:\n- " + "\n- ".join(similar_cases))
    system = (llm.persona_prompt("mindset.md") + extra).replace("{assistant_name}", assistant_name).replace("사용자님", user_title)
    return llm.complete_json(system=system, messages=[{"role": "user", "content": "\n".join(lines)}],
                             schema=OptionsOut, model=model, effort="medium")
