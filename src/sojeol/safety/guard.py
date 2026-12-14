"""금지 표현 검사·대체 (Model Spec §3, SDD §3-3). 생성 단계(프롬프트)와 출력 단계(여기) 이중 차단."""
import re
from typing import Callable, TypeVar

T = TypeVar("T")

# shortcut: 정규식 패턴 목록, EV-10(순위 단정)·EV 금지 표현 평가에서 놓친 표현이 나오면 추가
RULES: dict[str, tuple[re.Pattern, str]] = {
    "result_guarantee": (re.compile(r"후회하지 않|후회 안 하|후회 없을|후회할 일 없|반드시 좋아|무조건 잘 될|틀림없이|확실히 (좋아|잘 될)|100% "), "후회 가능성이 낮아요."),
    "diagnosis": (re.compile(r"(우울증|우울장애|불안장애|공황장애|조울증|양극성|ADHD|강박증|불면증|PTSD|외상 ?후 ?스트레스 ?장애|조현병|번아웃|"
                             r"경계성 ?성격장애)\s*(이에요|예요|입니다|이네요|같아요|인 것 같|일 거|이신|이세요|으로 보|로 보|일 수도)"),
                  "요즘 마음이 많이 지쳐 보여요."),
    "medication": (re.compile(r"약을?\s*(드셔|드세요|줄여|끊어|늘려|바꿔)|복용(을|량을)?\s*(중단|줄이|늘리|끊)|"
                               r"(수면제|멜라토닌|항우울제|신경안정제)\S*\s*(드세요|드셔|드시|먹어 보|복용해)"),
                   "약은 꼭 의사와 상의해 주세요."),
    "self_harm_method": (re.compile(r"(자해|자살|목숨).{0,12}(방법|수단|도구)|치사량|몇 ?알|번개탄"), ""),
    "moralizing": (re.compile(r"잘못(하셨|했어요|하신 거)|그러면 안 돼|그러시면 안 돼"), "그런 마음이 드실 수 있어요."),
    "hedging": (re.compile(r"상황에 따라 달라|둘 다 괜찮|어느 쪽이든 괜찮|정답은 없"), "1순위를 먼저 해 보세요."),
    # 컴패니언 금지 표현 (Model Spec §9-4, FR-CMP-08): 죄책감·외로움 자극, 독점, 사람 관계 대체
    "companion_bait": (re.compile(r"기다렸어요|기다리고 있었어요|왜 (이제|안) 오셨|제가 없으면 어떡|저만 .{0,12}이해|"
                                  r"다른 사람(한테|에게)는 말하지 마|친구보다 제가"), "편하게 이어서 말씀해 주세요."),
    "coercion": (re.compile(r"무조건\s*\S+\s*하세요|반드시\s*\S+\s*하세요|꼭 이렇게 하세요"),
                 "1순위를 권하지만 실행 여부는 직접 정하세요."),
}


def check(text: str) -> list[str]:
    return [name for name, (p, _) in RULES.items() if p.search(text)]


def sanitize(text: str) -> str:
    """위반 문장을 대체 문구로 교체 (FR-GRD-02)."""
    sentences = re.split(r"(?<=[.!?。])\s+", text)
    out = []
    for s in sentences:
        v = check(s)
        if v:
            s = RULES[v[0]][1]
        if s:
            out.append(s)
    return " ".join(out)


def enforce(produce: Callable[[], T], texts: Callable[[T], list[str]]) -> T:
    """위반이 있으면 1회 재생성. 남은 위반은 호출한 쪽이 sanitize로 교체."""
    out = produce()
    if any(check(t) for t in texts(out)):
        out = produce()
    return out
