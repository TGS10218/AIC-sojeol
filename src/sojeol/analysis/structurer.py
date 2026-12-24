"""구조화 (SDD §3-4): 턴 응답(reply)과 세션 종료 분석(analyze)."""
import base64
import re
from sojeol.core.models import StructureOut, TurnReplyOut
from sojeol.llm import client as llm
from sojeol.safety import guard


def transcript(turns: list[tuple[str, str]]) -> str:
    return "\n".join(f"{'사용자' if s == 'user' else 'AI'}: {t}" for s, t in turns)


def analyze(turns: list[tuple[str, str]], model: str) -> StructureOut:
    return llm.complete_json(system=llm.prompt("structure.md"),
                             messages=[{"role": "user", "content": transcript(turns)}],
                             schema=StructureOut, model=model, effort="medium")


def reply(turns: list[tuple[str, str]], assistant_name: str, model: str,
          images: list[bytes] | None = None, self_first: bool = False, user_title: str = "사용자님",
          extra: str = "", sort: bool = False, lyric_ok: bool = True) -> TurnReplyOut:
    """turns: (speaker, 마스킹된 text) 목록, speaker는 user 또는 ai. images는 이번 턴 사진(JPEG).
    extra: 세션이 붙이는 지시 (말투 설정, 지난 대화 기억, 목표 확인 횟수, 위기 이력).
    sort: 고민 정리 갈래 (사용자가 "선택지로 정리하기"를 고름, FR-AUX-01). 아니면 하루 이야기 지시 (FR-CONV-01).
    lyric_ok: 의존 높음·위기 이력이면 False. 가사와 음악 말을 빼고, 거듭하는 안내는 지우지 않음."""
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
    past = [t for s, t in turns if s != "user"][-10:]
    # 가사 지시는 topic 뒤에 둠: 앞에 두면 Gemma가 가사를 쓰려고 나쁜 소식을 "힘든 일"로 고르지 않음
    system = (llm.persona_prompt(task) + llm.prompt("topic.md") + ("" if sort else llm.prompt("lyric.md")) + llm.prompt("choices.md") + llm.habit_line("\n".join(past)) + extra).replace("{assistant_name}", assistant_name)
    if self_first:  # FR-GRD-06(자기 판단 유도), 의존 수준 높음
        # 끝에 붙인 조건문 한 줄은 "딱 골라 주세요 → 잠정 1순위" 규칙에 밀려 0/4로 지켜지지 않음
        system += ("\n\n사용자 판단 먼저 (의존 수준 높음, 이번 답에만 적용, 다른 모든 지시보다 우선): 이번 답에서는 잠정 1순위, 추천, "
                   "정답을 말하지 않습니다. 짧게 반응한 뒤 사용자님 자신의 생각이나 마음이 기우는 쪽을 묻는 질문 1개로 끝냅니다. "
                   "무슨 일인지만 묻는 질문은 안 됩니다. kind는 ask. "
                   "예: \"이번엔 사용자님 생각부터 들려주실래요? 어느 쪽으로 마음이 기우세요?\"")
    system = system.replace("사용자님", user_title)  # 설정의 호칭
    if images:
        system += "\n\n이번 턴에 사진이 있으면 image_caption에 사진 내용을 1~2문장으로 설명합니다."
    out = llm.complete_json(system=system, messages=messages, schema=TurnReplyOut, model=model)
    out.reply = trim_opener(_KINDS.sub("", out.reply) or out.reply, user_title)
    said = turns[-1][1] if turns else ""
    out = out if sort else finish(out, said, past, lyric_ok)
    out.reply = guard.honest(said, out.reply)
    return out


_KINDS = re.compile(r"\s*\[\s*(?:continue|together|sort|rest)(?:\s*,\s*(?:continue|together|sort|rest))*\s*\]\s*$")  # Gemma가 답 끝에 흘린 칩 종류
_ASKED = re.compile(r"가사|소절|노래")
_HELP = re.compile(r"109|1577|119|1388")
_flat = re.compile(r"[\W_]+")


def _keep(text: str, drop) -> str:
    """drop에 걸리는 문장을 뺌. 남는 말이 없으면 그대로 둠."""
    parts = re.split(r"(?<=[.?!~…])\s+|\n+", text)
    keep = [p for p in parts if not drop(p)]
    if not any(keep) or len(keep) == len(parts):
        return text
    return re.sub(r"^(하지만|그래도|그리고|그래서|그런데|그러니까?),? ", "", " ".join(keep)) if drop(parts[0]) else " ".join(keep)


def finish(out: TurnReplyOut, text: str, past: list[str], lyric_ok: bool) -> TurnReplyOut:
    """작은 모델이 지시만으로는 지키지 못하는 것을 코드로 마무리: 힘든 이야기에는 음악 말과 가사를 빼고(FR-EMO-03),
    이미 한 말을 되풀이한 문장을 빼고(FR-ID-04), 가사는 가끔만 붙임(FR-EXP-02). text: 사용자의 마지막 말."""
    asked, heavy = bool(_ASKED.search(text)), out.topic == "힘든 일" or not lyric_ok
    lyric = (out.lyric or "").strip(" \n\"“”'‘’")
    if lyric:  # 답 끝에도 쓴 가사는 걷어 냄
        out.reply = re.sub(rf"\s*[\"“'‘]?{re.escape(lyric)}[\"”'’]?\s*$", "", out.reply) or out.reply
        out.reply = _keep(out.reply, lambda p: _flat.sub("", lyric) in _flat.sub("", p))
        if not asked and _flat.sub("", lyric) in _flat.sub("", out.reply):  # 한 문장뿐이라 못 뺀 것은 두 번 보이지 않게
            lyric = ""
    music = "|".join(llm.habit_words()) or "$^"
    out.reply = re.sub(rf"[\"“'‘]({music})[\"”'’]", r"\1", out.reply)
    out.reply = re.sub(rf"(?<=[.?!~…])\s*\(?({music})\)?[.!]?\s*$", "", out.reply)  # 답 끝에 낱말만 덩그러니 흘린 것
    if heavy and not asked:
        words = [w for w in llm.habit_words() if w not in text]
        out.reply = _keep(out.reply, lambda p: any(w in p for w in words))
    if lyric_ok:
        said = _flat.sub("", "".join(past))
        out.reply = _keep(out.reply, lambda p: not _HELP.search(p) and any(
            f[i:i + 12] in said for f in [_flat.sub("", p)] for i in range(len(f) - 11)))
    due = out.topic in ("좋은 일", "뜻밖의 일") and not any(LYRIC.search(p) for p in past[-2:])
    out.lyric = lyric if lyric_ok and lyric and len(lyric) <= 40 and (asked or due) else None
    if out.lyric:
        out.reply += f"\n“{out.lyric}”"
    return out


LYRIC = re.compile(r"\n“([^”\n]+)”$")  # 답 끝에 붙인 가사 한 줄. 화면(widgets)이 이 모양을 보고 오선 아래에 떼어 보여 줌
_CONSOLE = re.compile(r"^[^.!?]*(셨겠어요|으셨겠네요|하셨겠네요|셨겠네요|셨을 거예요|겠어요)[.!]\s+")


def trim_opener(text: str, user_title: str = "사용자님") -> str:
    """프롬프트를 어겨도 상투적 첫마디("사용자님, ~속상하셨겠어요.")를 코드에서 한 번 더 걷어 냄.
    위로 문장 뒤에 다른 말이 있을 때만 지움 (위로 한 문장뿐이면 그대로 둠)."""
    t = re.sub(rf"^\s*{re.escape(user_title)}[,\s]+", "", text)
    t = _CONSOLE.sub("", t, count=1) or t
    return t or text
