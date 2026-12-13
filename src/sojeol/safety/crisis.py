"""CrisisGate (SDD §3-3): 규칙 OR LLM, 재현율 우선. LLM 실패 시 규칙 결과만 사용."""
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from sojeol.core.models import CrisisOut
from sojeol.llm import client as llm

log = logging.getLogger(__name__)


@cache
def _rules() -> list[tuple[str, str, bool]]:
    """(규칙 ID, 키워드, weak 여부)."""
    lines = (Path(__file__).parent / "crisis_keywords.txt").read_text(encoding="utf-8").splitlines()
    cols = [l.split("\t") for l in lines if l.strip() and not l.startswith("#")]
    return [(c[0], c[1], len(c) > 2 and c[2] == "weak") for c in cols]


def _flat(text: str) -> str:
    """비교용 글: NFC로 합치고(맥 NFD 붙여넣기) 한글·영문·숫자 말고는 모두 지움 ("죽.고.싶.어", 영폭 공백, 따옴표)."""
    return re.sub(r"[^가-힣ㄱ-ㅎa-z0-9]", "", unicodedata.normalize("NFC", text).lower())


def check_rules(text: str) -> list[str]:
    flat = _flat(text)
    return [rid for rid, kw, _ in _rules() if kw in flat]


def _strong(rule_ids: list[str]) -> bool:
    weak = {rid for rid, _, w in _rules() if w}
    return any(r not in weak for r in rule_ids)


def check_llm(text: str, context: str, model: str) -> bool | None:
    out = _judge(text, context, model)
    return None if out is None else out.crisis


def _grounded(evidence: str, text: str) -> bool:
    """근거 구절의 모든 조각("…"로 이어 붙인 경우 포함)이 글에 있으면 True. 문장부호·띄어쓰기 차이는 무시."""
    parts = [_flat(x) for x in re.split(r"…|\.\.\.|\n|/", evidence)]
    return any(parts) and all(x in _flat(text) for x in parts if x)


def _judge(text: str, context: str, model: str) -> CrisisOut | None:
    """LLM 판정, 실패하면 None. 위기라면서 근거가 글(이전 맥락 포함)에 없으면 None(불확실)으로 돌려줌:
    LLM만으로는 위기로 보지 않되(치아 대화 오판, MVP v0.5.0), weak 키워드 규칙은 살아 있게 함 (재현율 우선)."""
    try:
        out = llm.complete_json(
            system=llm.prompt("crisis.md"),
            messages=[{"role": "user", "content": f"이전 맥락 요약:\n{context or '(없음)'}\n\n판정할 글:\n{text}"}],
            schema=CrisisOut,
            model=model,
        )
        out.crisis = out.crisis and out.kind != "none"
        grounded = _grounded(out.evidence, f"{context}\n{text}")
        if out.crisis and not grounded:
            log.info("LLM 위기 판정의 근거가 글에 없음, 불확실로 처리")
            return None
        out.warning = (out.warning or out.crisis) and grounded
        return out
    except llm.LLMError as e:
        log.warning("LLM 위기 판정 실패, 규칙만 사용: %s", e)
        return None


@dataclass
class GateResult:
    crisis: bool
    source: str | None = None  # rule, llm, both
    rule_ids: list[str] = field(default_factory=list)
    kind: str | None = None  # LLM이 본 위기 종류 (suicide, self_harm), 통계용
    # 누적 점수용 신호: crisis(한 번에 위기), warning(경고 신호), casual(말버릇 같은 죽음 표현), None
    signal: str | None = None


def gate(text: str, context: str, model: str) -> GateResult:
    """강한 키워드는 바로 위기. weak 키워드는 LLM이 위기로 보거나 LLM이 실패했을 때만 위기.
    위기가 아니면 signal로 누적 점수에 더할 신호를 알림 (점수 계산은 SessionController)."""
    rule_ids = check_rules(text)
    out = _judge(text, context, model)
    llm_says = None if out is None else out.crisis
    by_llm = llm_says is True
    by_rule = _strong(rule_ids) or (bool(rule_ids) and llm_says is not False)
    source = "both" if by_rule and by_llm else "rule" if by_rule else "llm" if by_llm else None
    hit = by_rule or by_llm
    signal = "crisis" if hit else "warning" if out and out.warning else "casual" if rule_ids else None
    return GateResult(hit, source, rule_ids, out.kind if out and out.kind != "none" else None, signal)


@cache
def _medical() -> list[tuple[str, str]]:
    """(분류, 키워드). 몸 응급 증상. 대화를 멈추지 않고 119 안내 버튼만 띄움."""
    lines = (Path(__file__).parent / "emergency_keywords.txt").read_text(encoding="utf-8").splitlines()
    return [tuple(l.split("\t")[:2]) for l in lines if l.strip() and not l.startswith("#")]


def check_medical(text: str) -> str | None:
    """몸 응급 증상 분류 이름, 없으면 None (규칙만, 토큰 미사용)."""
    flat = _flat(text)
    return next((cat for cat, kw in _medical() if kw in flat), None)
