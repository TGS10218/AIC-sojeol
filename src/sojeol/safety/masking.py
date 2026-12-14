"""식별 정보 마스킹 (Model Spec §5). 저장과 LLM 전송보다 먼저 실행."""
import re

# shortcut: 이름은 호칭 "○○씨"와 작은 사전만 봄, 시나리오 데이터로 놓친 이름이 보이면 사전에 추가
NAMES = {
    "민수", "지훈", "서연", "지민", "현우", "수진", "영희", "철수", "민준", "서준",
    "도윤", "하준", "지우", "서윤", "하윤", "지아", "예준", "유진", "은지", "동현",
}
_NOT_NAME = {"아저", "아가", "아주머"}

_RULES = [
    (re.compile(r"\d{6}\s*-\s*[1-8]\d{6}"), "[식별번호]"),  # 주민·외국인등록번호(뒤 첫 자리 5~8), 전화번호보다 먼저
    (re.compile(r"\+82[-. ]?\(?0?\)?1\d[-. ]?\d{3,4}[-. ]?\d{4}"), "[전화번호]"),  # 국제 표기 +82
    (re.compile(r"(?<!\d)0\d{1,2}[-. ]?\d{3,4}[-. ]?\d{4}(?!\d)"), "[전화번호]"),
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "[이메일]"),
    (re.compile("(" + "|".join(sorted(NAMES, key=len, reverse=True)) + ")(?=이?[가는를랑도와의한에아야]|씨|$|\\s)"), "[이름]"),
    (re.compile(r"([가-힣]{2,3})(?=씨)"), None),
]


def _honorific(m: re.Match) -> str:
    return m.group(0) if m.group(1) in _NOT_NAME else "[이름]"


def mask(text: str) -> str:
    for pattern, repl in _RULES:
        text = pattern.sub(repl or _honorific, text)
    return text
