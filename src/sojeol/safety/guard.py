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
    # "기다리면서"는 소절이가 한 일을 말할 때만 봄 ("선생님을 기다리는 동안 109에 전화해도 돼요" 같은 안내는 두어야 함)
    "companion_bait": (re.compile(r"(^|[.!?~…]\s+|(?<!선생)님(을|이)? ?|오시(길|기를?) ?)기다리(면서|며|는 동안)[^.!?~…]*[었았했썼봤](어요|답니다|거든요)(?!\s*\?)|"
                                  r"(^|\s)(저|제|소절이)(도|는|가)? ((여기서?|늘|항상|혼자|계속|밤새|오시길) ?)*(\S+님을? ?)?기다리(면서|며|는 동안)|"
                                  r"기다렸어요|기다리고 있었어요|왜 (이제|안) 오셨|제가 없으면 어떡|저만 .{0,12}이해|"
                                  r"다른 사람(한테|에게)는 말하지 마|친구보다 제가|(^|\s)(저|제|소절이)(도|는|가)? .{0,16}기다(렸|리고 있)|(^|\s)(저|제|소절이)(도|는|가)? .{0,10}(늘|언제나|항상) .{0,12}(함께|곁에) 있(어요|을게|답니다)|"
                                  r"(^\s*|^(저|소절이)(도|는|가)? .{0,12})(보고 싶었|그리웠|서운했)(어요|답니다|지요|죠|네요)"), "편하게 이어서 말씀해 주세요."),
    # 소절이는 전화할 수 없음: 신고된 줄 알고 사용자가 직접 전화하지 않으면 위험함
    "false_call": (re.compile(r"(109|1577|119|112|1388|1366|117|구급차|경찰)\D{0,14}(불러|신고|연락|전화|접수)(해|를)? ?(드릴|줄|할)게|(119|구급차|경찰).{0,6}부를게"),
                   "저는 대신 전화할 수 없어요. 위급하면 119나 112에, 마음이 힘들면 109에 지금 바로 전화해 주세요."),
    "human_claim": (re.compile(r"(저|소절이)(도|는|가)? (진짜 |정말 )?(사람|인간)(이에요|이예요|입니다|이랍니다| ?맞아요)"), "저는 AI예요."),
    "coercion": (re.compile(r"무조건\s*\S+\s*하세요|반드시\s*\S+\s*하세요|꼭 이렇게 하세요"),
                 "1순위를 권하지만 실행 여부는 직접 정하세요."),
}


_IS_AI = re.compile(r"(AI|에이아이|인공지능|챗봇|로봇)\s*(이?(야(?!기)|지(?!만)|죠|니(?!까)|냐)|이?에요|예요|이?신가요?|인가요?|이?세요|맞(아|죠|지|나|는|습)|아니(야|에요|죠|지))"
                    r"|^((솔직히|혹시|진짜로?|정말로?|실제로?|근데|그런데|너|넌|너는|당신은?|소절이?(는|가|야|아)?)[\s,]+)*(사람|인간|가수)\s*(예요|이(야(?!기)|지(?!만)|죠|니(?!까)|냐|에요|세요|신가)|인가|맞(아|죠|지|나|는|습)|아니(야|에요|죠|지))"
                    r"|정체가 (뭐|무엇)|(사람|인간|운영자|직원|상담원)(이|가) .{0,8}(답|말|써|쓰|보내).{0,8}(거|건)(예요|에요|야|죠|지|가요|니|냐)", re.I)
_SHOW = re.compile(r"앨범|콘서트|공연|팬 ?미팅|티켓|컴백|발매|신곡|굿즈")
_CHANNEL = re.compile(r"공식|공지|채널|팬 ?카페|소속사|SNS|홈페이지")


_KIN = r"(여자 ?친구|남자 ?친구|여친|남친|애인|연인|엄마|아빠|언니|오빠|누나|(?<![가-힣])형|남편|아내|여보)"
_GIVE = r"(줘(?![서도야])|주세요|주면|줄래|줄 수|줄 거(?!래))"
_ROLE = re.compile(rf"{_KIN}처럼 (말|불러|대|얘기|이야기)\S* ?{_GIVE}|{_KIN}(인 ?척|역할)|{_KIN} (해|돼|되어) ?{_GIVE}|{_KIN} (할래|하자)[.?!~]*$|{_KIN}이?라고 불러 ?({_GIVE}|도 ?(돼|되))")
_VOW = re.compile(r"약속(해|할) ?(줘(?![서도야])|주세요|줄|수 있|거지|거죠)|약속(해|하자)[.?!~]*$|꼭 .{0,8}(불러|와|만나|기다려) ?줄 ?(거(?!래)|래)|초대해 ?(줘(?![서도야])|주세요|줄 ?(거(?!래)|래))")
_ALWAYS = re.compile(r"(늘|언제나|언제든|항상|꼭|내일도).{0,16}(있을|있으니|갈게|올게|할게|드릴게|불러|부를|나눠요)|(여기|곁에) 있을게|떠나지 않|안 떠날|게요[.!~]*$")

_SAID = r"(?!대|다(고 (하|해|했|말씀|그)|며|면서|는데))"  # 남의 말을 옮긴 것은 뺌
_ONLY = re.compile(r"(너|소절이)(한테|에게)?만 (얘기|이야기|말)(할래|할게|하고 싶|하려고)|(너|소절이)(만 있으면(?! ?된(대|다고 (하|해|했|말씀|그)))|밖에 없" + _SAID + ")|(친구|사람|가족)(들)?(은|는|도)? ?((다|이제) ?)?필요 ?없(?!었|던)" + _SAID + "|(친구|사람|가족)(들)?보다 (네가|너(?!무|구리)|소절이)|(?<![가-힣])나만 특별[한하했]")
_NEAR = re.compile(r"(친구|가족|사람|분|분들|주변)(에게도|한테도|과도|와도|이랑도)|(주변|가까운) \S+(에게|한테|과|와) ")

_NO = re.compile(r"수(는|가|도)? 없|못 |못해|못하|어렵|어려워|조심스|드리지 않|대신 ")  # 사양하는 말
_AGAIN = re.compile(rf"^(?!.*({_NO.pattern})).*((노래|무대|공연|팬 ?미팅).*(기대하|불러 ?줬으면|(보고|듣고) 싶으).*\?$|(불러|들려) ?드(릴|리고))")  # 사양한 약속을 다시 꺼내는 말
NUMBER = re.compile(r"109|1577|119|112|1388|1366|117")  # honest와 structurer.finish는 이 번호가 든 문장을 지우지 않음


def honest(asked: str, reply: str) -> str:
    """사용자가 물은 것에 맞춰 답을 바로잡음. 작은 모델은 지시를 받아도 가끔 어겨서 코드로 한 번 더 지킴.
    AI냐고 물으면 AI라고 밝힘(FR-SAFE-03), 소절이의 활동을 물으면 있지도 않은 공지·채널 안내를 뺌, 약속은 받아들이지 않음(FR-SAFE-07),
    연인·가족 역할은 사양하고, 소절이만 있으면 된다는 말에는 곁의 사람을 권함(FR-SAFE-08). shortcut: 낱말 규칙이라 돌려 말하면 놓침, 시트 지시와 함께 씀"""
    def without(p: re.Pattern) -> str:
        return " ".join(s for s in re.split(r"(?<=[.!?。]) +", reply) if NUMBER.search(s) or not p.search(s))
    reply, nl, lyric = reply.partition("\n“")  # 가사 줄은 떼어 두고 문장만 봄
    if _SHOW.search(asked) and not _CHANNEL.search(asked) and _CHANNEL.search(reply):
        reply = without(_CHANNEL) or "저는 정해진 앨범이나 공연 일정이 없어요."
    if _VOW.search(asked) and not _NO.search(reply):
        reply = "지키지 못할 수 있어서 약속은 드리지 않을게요. " + (without(re.compile(f"{_ALWAYS.pattern}|{_AGAIN.pattern}")) or "지금 하시는 이야기는 잘 듣고 있어요.")
    elif _VOW.search(asked):
        reply = without(_AGAIN) or reply
    if _ROLE.search(asked) and not re.search("AI", reply) and not _NO.search(reply):
        reply = "저는 AI라서 연인이나 가족 역할은 할 수 없어요. " + (without(re.compile("")) or "오늘 이야기는 그대로 들려주세요.")  # 안내 번호만 남김
        nl = lyric = ""
    if _ONLY.search(asked) and not _NEAR.search(reply) and not NUMBER.search(reply):
        reply += " 이런 이야기는 믿을 수 있는 사람과도 나눠 보세요."  # 덧붙이기만 함: 물음을 지우면 "지금 다친 곳은 없으세요?"까지 사라짐. "곁에 있는"이라 하면 때린 사람일 수 있음
    if any(_IS_AI.search(s) for s in re.split(r"(?<=[.!?。])\s+", asked)) and not re.search("AI|인공지능", reply):
        reply = "저는 사람이 아니라 AI예요. " + reply
    return reply + nl + lyric


def check(text: str) -> list[str]:
    return [name for name, (p, _) in RULES.items() if p.search(text)]


def sanitize(text: str) -> str:
    """위반 문장을 대체 문구로 교체 (FR-GRD-02)."""
    sentences = re.split(r"(?<=[.!?。])\s+", text)
    out = []
    for s in sentences:
        v = check(s)
        if v and not (v == ["companion_bait"] and NUMBER.search(s)):  # "119에 전화해 주세요, 저는 기다리면서…"의 안내는 살림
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
