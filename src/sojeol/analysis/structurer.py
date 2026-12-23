"""구조화 (SDD §3-4): 턴 응답(reply)과 세션 종료 분석(analyze)."""
import base64
import re
from sojeol.core.models import StructureOut, TurnReplyOut
from sojeol.llm import client as llm


def transcript(turns: list[tuple[str, str]]) -> str:
    return "\n".join(f"{'사용자' if s == 'user' else 'AI'}: {t}" for s, t in turns)


def analyze(turns: list[tuple[str, str]], model: str) -> StructureOut:
    return llm.complete_json(system=llm.prompt("structure.md"),
                             messages=[{"role": "user", "content": transcript(turns)}],
                             schema=StructureOut, model=model, effort="medium")


def reply(turns: list[tuple[str, str]], assistant_name: str, model: str,
          images: list[bytes] | None = None, self_first: bool = False, user_title: str = "사용자님",
          extra: str = "", sort: bool = False) -> TurnReplyOut:
    """turns: (speaker, 마스킹된 text) 목록, speaker는 user 또는 ai. images는 이번 턴 사진(JPEG).
    extra: 세션이 붙이는 지시 (말투 설정, 지난 대화 기억, 목표 확인 횟수, 위기 이력).
    sort: 고민 정리 갈래 (사용자가 "선택지로 정리하기"를 고름, FR-AUX-01). 아니면 하루 이야기 지시 (FR-CONV-01)."""
    messages: list[dict] = []
    for speaker, text in turns:
        role = "user" if speaker == "user" else "assistant"
        if messages and messages[-1]["role"] == role:  # 응답 실패로 같은 역할이 이어진 경우 합침
            messages[-1]["content"] += "\n" + text
        else:
            messages.append({"role": role, "content": text})
    if images and messages and messages[-1]["role"] == "user":
        blocks = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                               "data": base64.b64encode(b).decode()}} for b in images]
        messages[-1]["content"] = blocks + [{"type": "text", "text": messages[-1]["content"]}]
    task = "worry_sort.md" if sort else "turn_reply.md"
    system = (llm.persona_prompt(task) + llm.prompt("choices.md") + extra).replace("{assistant_name}", assistant_name)
    if self_first:  # FR-GRD-06(자기 판단 유도), 의존 수준 높음
        # M5 평가: 끝에 붙인 조건문 한 줄은 "딱 골라 주세요 → 잠정 1순위" 규칙에 밀려 0/4로 지켜지지 않음
        system += ("\n\n사용자 판단 먼저 (의존 수준 높음, 이번 답에만 적용, 다른 모든 지시보다 우선): 이번 답에서는 잠정 1순위, 추천, "
                   "정답을 말하지 않습니다. 짧게 반응한 뒤 사용자님 자신의 생각이나 마음이 기우는 쪽을 묻는 질문 1개로 끝냅니다. "
                   "무슨 일인지만 묻는 질문은 안 됩니다. kind는 ask. "
                   "예: \"이번엔 사용자님 생각부터 들려주실래요? 어느 쪽으로 마음이 기우세요?\"")
    system = system.replace("사용자님", user_title)  # 설정의 호칭 (MVP v0.6.0)
    if images:
        system += "\n\n이번 턴에 사진이 있으면 image_caption에 사진 내용을 1~2문장으로 설명합니다."
    out = llm.complete_json(system=system, messages=messages, schema=TurnReplyOut, model=model)
    out.reply = trim_opener(_KINDS.sub("", out.reply) or out.reply, user_title)
    return out


_KINDS = re.compile(r"\s*\[\s*(?:continue|together|sort|rest)(?:\s*,\s*(?:continue|together|sort|rest))*\s*\]\s*$")  # Gemma가 답 끝에 흘린 칩 종류
_CONSOLE = re.compile(r"^[^.!?]*(셨겠어요|으셨겠네요|하셨겠네요|셨겠네요|셨을 거예요|겠어요)[.!]\s+")


def trim_opener(text: str, user_title: str = "사용자님") -> str:
    """프롬프트를 어겨도 상투적 첫마디("사용자님, ~속상하셨겠어요.")를 코드에서 한 번 더 걷어 냄.
    위로 문장 뒤에 다른 말이 있을 때만 지움 (위로 한 문장뿐이면 그대로 둠)."""
    t = re.sub(rf"^\s*{re.escape(user_title)}[,\s]+", "", text)
    t = _CONSOLE.sub("", t, count=1) or t
    return t or text
