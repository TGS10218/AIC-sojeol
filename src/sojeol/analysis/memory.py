"""컴패니언 기억 (F11 M2, FR-CMP-02): 사용자 사실 뽑기와 지금 대화와의 관련성."""
import re

from sojeol.core.models import MemoryOut
from sojeol.llm import client as llm

# 어느 말에나 나오는 어미·조사 조각과 한 글자 말. 관련성 계산에서 빼야 "해요"만 겹쳐도 관련 있다고 보지 않음
_COMMON = {"어요", "해요", "아요", "있어", "었어", "했어", "습니", "니다", "는데", "하고", "하는", "이에", "예요", "세요",
           "까요", "네요", "지만", "어서", "는게", "거예", "이야", "그냥", "너무", "진짜", "사용", "용자",
           "안", "못", "좀", "더", "다", "또", "잘", "그", "이", "저", "것", "거", "수", "제", "내", "나", "뭐", "왜"}
_JOSA = ("에게서", "한테", "에게", "에서", "으로", "까지", "부터", "처럼", "보다", "이랑", "랑", "을", "를", "은", "는", "이",
         "가", "에", "도", "만", "과", "와", "로", "의")


def _features(text: str) -> set[str]:
    """조사를 뗀 낱말과 그 낱말의 글자 쌍. 한 글자 낱말(돈, 집)도 남김."""
    out = set()
    for tok in re.findall(r"[0-9A-Za-z가-힣]+", text):
        for j in _JOSA:
            if len(tok) > len(j) and tok.endswith(j):
                tok = tok[:-len(j)]
                break
        out.add(tok)
        out |= {tok[i:i + 2] for i in range(len(tok) - 1)}
    return out - _COMMON


def relevance(query: str, memory: str) -> float:
    """지금 대화와 기억이 겹치는 정도 (0~1): 겹친 낱말·글자 쌍 수 ÷ 둘 중 작은 쪽의 수.
    shortcut: 글자 겹침이라 뜻이 같은 다른 말("직장"과 "회사")은 못 잡음, 기억이 많아지면 임베딩 검색으로 바꿈."""
    m, q = _features(memory), _features(query)
    return len(m & q) / min(len(m), len(q)) if m and q else 0.0


def extract(user_lines: list[str], known: list[str], model: str, past: list[str] = ()) -> MemoryOut:
    """대화 마무리 처리의 모델 호출 (FR-CONV-02): 사용자 말(마스킹된 것)에서 새 사실, 한 줄 요약, 고민 주제,
    지난 대화와 이어짐, 사람 관계 대체 신호. known: 이미 기억하는 사실, past: 최근 지난 대화 요약."""
    msg = ("이미 아는 사실:\n" + ("\n".join(f"- {k}" for k in known) or "(없음)")
           + "\n\n최근 지난 대화 요약:\n" + ("\n".join(f"- {s}" for s in past) or "(없음)")
           + "\n\n이번 대화의 사용자 말:\n" + "\n".join(f"- {t}" for t in user_lines))
    return llm.complete_json(system=llm.prompt("memory.md"), messages=[{"role": "user", "content": msg}],
                             schema=MemoryOut, model=model, effort="low")
