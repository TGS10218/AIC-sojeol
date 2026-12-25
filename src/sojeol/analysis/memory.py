"""컴패니언 기억 (FR-CMP-02): 사용자 사실 뽑기와 지금 대화와의 관련성."""
import re

from sojeol.core.models import MemoryOut
from sojeol.llm import client as llm
from sojeol.safety import crisis

# 어느 말에나 나오는 어미·조사 조각과 한 글자 말. 관련성 계산에서 빼야 "해요"만 겹쳐도 관련 있다고 보지 않음
_COMMON = {"어요", "해요", "아요", "있어", "었어", "했어", "습니", "니다", "는데", "하고", "하는", "이에", "예요", "세요",
           "까요", "네요", "지만", "어서", "는게", "거예", "이야", "그냥", "너무", "진짜", "사용", "용자", "오늘", "어제", "요즘",
           "안", "못", "좀", "더", "다", "또", "잘", "그", "이", "저", "것", "거", "수", "제", "내", "나", "뭐", "왜"}
_JOSA = ("에게서", "한테", "에게", "에서", "으로", "까지", "부터", "처럼", "보다", "이랑", "랑", "을", "를", "은", "는", "이",
         "가", "에", "도", "만", "과", "와", "로", "의")


def _pairs(word: str) -> set[str]:
    return {word[i:i + 2] for i in range(len(word) - 1)}


def _features(text: str, pairs: bool = True) -> set[str]:
    """조사를 뗀 낱말과 그 낱말의 글자 쌍. 한 글자 낱말(돈, 집)도 남김."""
    out = set()
    for tok in re.findall(r"[0-9A-Za-z가-힣]+", text):
        for j in _JOSA:
            if len(tok) > len(j) and tok.endswith(j):
                tok = tok[:-len(j)]
                break
        out.add(tok)
        if pairs:
            out |= _pairs(tok)
    return out - _COMMON


# 사람·장소·때를 가리키는 말. 이것만 겹쳐서는 같은 건강 이야기를 꺼냈다고 보지 않음 ("아빠랑 저녁 먹었어요")
_WHO = ("아빠 엄마 아버지 어머니 부모님 할머니 할아버지 언니 누나 오빠 형 동생 남편 아내 남자친구 여자친구 남친 여친 친구 친구들 "
        "아이 아기 딸 아들 이모 고모 삼촌 사촌 조카 가족 우리 팀장님 회사 직장 학교 학원 집 고양이 강아지 "
        "아침 점심 저녁 밤 새벽 낮 하루 종일 매일 매주 주말 최근 자주 자꾸 계속 가끔 시간 지난 이번 다음 지금 때문 결과 중")
WHO_WHEN = _features(_WHO).union(_WHO.split(), *map(_pairs, _WHO.split()))  # "아이", "고양이"처럼 끝 글자가 조사와 같은 말도 그대로 넣음


# 기억끼리 견줄 때 세지 않을 말: "수학을 싫어함"과 "영어를 싫어함"은 다른 이야기
PLAIN = WHO_WHEN | _features("이름 이름은 이름이 이름을 나이 생일 취미 좋아함 좋아해 싫어함 싫어해 잘함 못함 있음 없음 다님")


def relevance(query: str, memory: str, skip: set[str] = frozenset(), pairs: bool = True) -> float:
    """지금 대화와 기억이 겹치는 정도 (0~1): 겹친 낱말·글자 쌍 수 ÷ 둘 중 작은 쪽의 수. skip: 겹쳐도 세지 않을 낱말.
    pairs=False: 낱말이 통째로 같을 때만 셈 ("다녀왔어요"와 "다녀옴"은 겹치지 않음).
    shortcut: 글자 겹침이라 뜻이 같은 다른 말("직장"과 "회사")은 못 잡음, 기억이 많아지면 임베딩 검색으로 바꿈."""
    m, q = _features(memory, pairs), _features(query, pairs) - skip
    return len(m & q) / min(len(m), len(q)) if m and q else 0.0


# shortcut: 낱말 규칙이라 돌려 말하면 놓침, 모델 판정(MemoryOut.health·sensitive)과 함께 쓰는 바닥
_HEALTH = re.compile("|".join((
    r"아프(?!리카)|아파(?!트)|아팠|아픈|아픔|아플|아픕|통증|두통|생리통|증상|어지[러럽]|숨이 ?가[쁘빠]|토(했|하고|해요|하는)|다쳤|다침|골절|깁스|부러(졌|져|짐)",
    r"병원|진료|진단|처방|복용|치료|수술|(?<!수)입원|퇴원|검진|응급실|요양원|간병|위독|투병|항암|병명|질환|질병|조직검사|MRI|링거|주사(?!위)",
    r"정신과|내과|산부인과|이비인후과|정형외과|치과|한의원|약국|간호사|의사(?!소통|표현|결정| ?표시)",
    r"(?<![가-힣])암(?![튼호시기벽흑살표컷묵석막산모만])|치매|백혈병|뇌졸중|뇌출혈|당뇨|고혈압|저혈압|천식|아토피|(허리|목) ?디스크|독감|몸살|감기|코로나",
    r"우울|공황|조울|조현|불면|불안 ?(장애|증|발작)|강박|트라우마|ADHD|PTSD|번아웃|무기력|환청|잠(을|이|도)? ?(며칠째 |계속 |통 |잘 |자꾸 )?(못|안)",
    r"(심리|정신건강|전문) ?상담|상담 ?(센터|치료|선생)|상담(을|도)? ?(받|다니)",
    r"임신|낙태|난임|시험관|(?<!문화)유산(?! ?상속)|폭식|거식|섭식|굶|(알코올|도박|약물|게임) ?중독|마약|(술|담배)(을|를)? ?끊",
    r"수면제|진통제|항생제|안정제|항우울제|알약|약봉지|약기운|[가-힣]*(감기|두통|진통|항우울|안정|혈압|정신과|피임|다이어트)약",
    r"(?<![가-힣])약 ?(한|두|세|네|\d+) ?(알|봉|첩)",
    r"(?<![가-힣])약(?! ?(\d|한 |두 |세 |네 |몇|반 |올))(을|이|은|도|만|부터|까지|이랑|하고)?(?![가-힣])",
    # 위기 규칙(crisis)은 띄어쓰기를 지우고 찾아 "혼자 살아요"도 '자살'로 걸림. 여기서는 낱말 첫머리만 봄
    r"(?<![가-힣])(자살|자해|유서|목을? ?매[달어]|투신)|못 ?버티|없어졌으면|안 ?떴으면|(사는|살) ?(게|이유|의미)[^.]{0,6}없|한테 맞았|(팔|손목)(을|에|를)? ?(그었|상처)|세상을 (떠|등)|성폭|폭행")))
_CRISIS_SPACED = {"CR-03", "CR-04", "CR-20", "CR-26", "CR-27"}  # 위 줄이 대신 보는 두 글자 규칙


def is_health(text: str) -> bool:
    """건강·위기 이야기인지 (낱말 규칙). 소절이가 먼저 꺼내지 않을 이야기를 거름 (Model Spec §3-3)."""
    return bool(_HEALTH.search(text) or crisis.check_medical(text) or set(crisis.check_rules(text)) - _CRISIS_SPACED)


def extract(user_lines: list[str], known: list[str], model: str) -> MemoryOut:
    """대화 마무리 처리의 모델 호출 (FR-CONV-02): 사용자 말(마스킹된 것)에서 새 사실, 한 줄 요약, 고민 주제,
    사람 관계 대체 신호, 건강 이야기 여부. known: 이미 기억하는 사실. 지난 대화 요약은 주지 않음: Gemma가 이번 요약에 섞어 적음."""
    msg = ("이미 아는 사실:\n" + ("\n".join(f"- {k}" for k in known) or "(없음)")
           + "\n\n이번 대화의 사용자 말:\n" + "\n".join(f"- {t}" for t in user_lines))
    return llm.complete_json(system=llm.prompt("memory.md"), messages=[{"role": "user", "content": msg}],
                             schema=MemoryOut, model=model, effort="low")
