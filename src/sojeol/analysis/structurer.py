"""구조화 (SDD §3-4): 턴 응답(reply)과 세션 종료 분석(analyze)."""
import base64
import random
import re
from sojeol.analysis import memory
from sojeol.core.models import AcheReplyOut, AskOut, StructureOut, TurnReplyOut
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
          extra: str = "", sort: bool = False, lyric_ok: bool = True, asks: str | None = None) -> TurnReplyOut:
    """turns: (speaker, 마스킹된 text) 목록, speaker는 user 또는 ai. images는 이번 턴 사진(JPEG).
    extra: 세션이 붙이는 지시 (말투 설정, 지난 대화 기억, 목표 확인 횟수, 위기 이력).
    sort: 고민 정리 갈래 (사용자가 "선택지로 정리하기"를 고르거나 글로 부탁함, FR-AUX-01). 아니면 하루 이야기 지시 (FR-CONV-01).
    lyric_ok: 의존 높음·위기 이력이면 False. 가사와 음악 말을 빼고, 거듭하는 안내는 지우지 않음.
    asks: 답을 다시 만들 때 처음 판단을 그대로 씀. None이면 새로 물음."""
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
    said, recent = turns[-1][1] if turns else "", "\n".join(t for s, t in turns[-5:] if s == "user")
    asks = _asks(said, assistant_name, model) if asks is None else asks
    help_ = guard.ask_rule(said, assistant_name, asks)
    rest = "" if sort or not lyric_ok or help_ or _hard(recent) else _breath(said, past)  # 털어놓는 말에는 "묻지 말라"고 하지 않음
    # 가사 지시는 topic 뒤에 둠: 앞에 두면 Gemma가 가사를 쓰려고 나쁜 소식을 "힘든 일"로 고르지 않음
    system = (llm.persona_prompt(task) + llm.prompt("topic.md") + ("" if sort else llm.prompt("lyric.md")) + llm.prompt("choices.md") + _music(said, past, lyric_ok and not sort and not _hard(recent)) + extra + rest + help_).replace("{assistant_name}", assistant_name)
    if self_first:  # FR-GRD-06(자기 판단 유도), 의존 수준 높음
        # 끝에 붙인 조건문 한 줄은 "딱 골라 주세요 → 잠정 1순위" 규칙에 밀려 0/4로 지켜지지 않음
        system += ("\n\n사용자 판단 먼저 (의존 수준 높음, 이번 답에만 적용, 다른 모든 지시보다 우선): 이번 답에서는 잠정 1순위, 추천, "
                   "정답을 말하지 않습니다. 짧게 반응한 뒤 사용자님 자신의 생각이나 마음이 기우는 쪽을 묻는 질문 1개로 끝냅니다. "
                   "무슨 일인지만 묻는 질문은 안 됩니다. kind는 ask. "
                   "예: \"이번엔 사용자님 생각부터 들려주실래요? 어느 쪽으로 마음이 기우세요?\"")
    system = re.sub(r'사용자님(?!의 (몸|마음)")', lambda _: user_title, system)  # 설정의 호칭. hurts의 선택지 이름은 스키마와 같게 둠
    if images:
        system += "\n\n이번 턴에 사진이 있으면 image_caption에 사진 내용을 1~2문장으로 설명합니다."
    out = llm.complete_json(system=system, messages=messages, schema=AcheReplyOut if guard.aches(said) else TurnReplyOut, model=model)
    out.reply = trim_opener(_KINDS.sub("", out.reply) or out.reply, user_title)
    out = out if sort else finish(out, said, past, lyric_ok, _hard(recent))
    out.reply = _friend(said, guard.honest(said, out.reply, assistant_name, sick=getattr(out, "hurts", "") == "사용자님의 몸", asks=asks, hard=_hard(said)))
    out._asks = asks
    return out


def _asks(said: str, assistant_name: str, model: str) -> str:
    """약속, 의존, 연인·가족 역할을 바라는 말인지 답보다 먼저 짧게 물음. 낱말 규칙이 이미 아는 말과, 바라는 듯한 낱말이 없는 말에는 묻지 않음."""
    if not guard.leans(said, assistant_name):
        return ""
    try:
        out = llm.complete_json(system=llm.prompt("asks.md"), messages=[{"role": "user", "content": guard.called(said, assistant_name)}], schema=AskOut, model=model, timeout=60)  # 멈춘 서버를 답과 따로 180초씩 두 번 기다리지 않게. 모델을 올리는 30초 안팎보다는 길게
        return out.asks if out.who == "소절이" else ""
    except llm.LLMError:  # 판단을 못 받아도 답은 만듦: 낱말 규칙은 그대로 움직임
        return ""


# 친구를 "친구분"이라고 높인 말. 부모님의 친구분은 그대로 둠. 시트의 지시만으로는 작은 모델이 자주 어김
_BUN = re.compile(r"친구분(이에요|이었|이어|이(?![가-힣])|은|을|과|으로|께서(?![는도])|께(?!서))?(이(?=[가-힣])|께서)?")
_BUN_JOSA = {"이에요": "예요", "이었": "였", "이어": "여", "이": "가", "은": "는", "을": "를", "과": "와", "으로": "로", "께서": "가", "께": "에게"}
_ELDER = re.compile(r"친구분|엄마|아빠|머니|버지|부모|선생")


def _friend(said: str, reply: str) -> str:
    return reply if _ELDER.search(said) or _ELDER.search(reply.replace("친구분", "")) else _BUN.sub(lambda m: "친구" + _BUN_JOSA.get(m[1], ""), reply)


# 해를 입었거나 갈 곳이 없다는 말. 넓게 잡아도 물음을 막지 않을 뿐이라 해가 없음
_HARM = re.compile(r"때[려렸리]|맞[았아은]|따돌|왕따|협박|만[져졌지]|가출|집 ?나[왔와]|갈 ?데|보내 ?(달|라)")
_SHORT = 6  # 이보다 짧은 말("응", "심심해")에는 이야기를 이어 줄 물음이 필요함


def _breath(text: str, past: list[str]) -> str:
    """바로 앞 답이 물음으로 끝났으면 이번에는 묻지 않게 하는 지시. 작은 모델은 하루 이야기에 매번 물음으로 끝냄 (사용성 평가 U29)."""
    if not past or not past[-1].rstrip().endswith("?") or guard.NUMBER.search(past[-1]) or _REQUEST.search(text) or _hard(text) or _HARM.search(text) or len(text) < _SHORT or _OPENER.search(text):
        return ""
    return "\n\n바로 앞 답에서 물었으므로 이번 답에서는 묻지 않습니다. 사용자님이 방금 말한 것에 대한 소감 한 문장으로 끝냅니다. 다쳤거나 무섭거나 위험하다는 말이면 이 지시를 따르지 않고 안전한지 묻습니다."


def _music(text: str, past: list[str], ok: bool) -> str:
    """이번 답의 음악 말 지시. 바로 앞 답에 썼으면 한 번 쉬고(매 턴 같은 장치 금지), 위기 이력·의존 높음, 고민 정리, 최근의 힘든 이야기면(ok) 쓰지 않음. 묻거나 부탁하는 말에도 쓰지 않되, 소절이의 노래를 물으면 고치는 대목을 하나 정해 줌."""
    words, said = llm.habit_words(), "\n".join(past)
    if ok and words and asks_own_song(text):
        part = random.choice([w for w in words if w not in said] or words)
        return (f"\n\n{{assistant_name}}가 지금 고치고 있는 대목: 새 노래의 {part}. 사용자님이 {{assistant_name}}의 노래나 근황을 물었으면, "
                "이 대목을 어떤 느낌으로 고치고 있는지 한 가지를 콕 집어 말합니다.")
    line = llm.habit_line(said, text, ok and not _REQUEST.search(text) and not (past and any(w in past[-1] for w in words)))
    return line + ("\n사용자님이 가볍거나 좋은 이야기를 했으면, reply의 첫 문장에서 그 장면을 이 음악 말로 짧게 짚습니다. "
                   "왜 그렇게 들리는지가 사용자님이 말한 것에서 바로 드러나게 씁니다. 힘든 이야기에는 쓰지 않습니다." if "이번 음악 말:" in line else "")


_KINDS = re.compile(r"\s*\[\s*(?:continue|together|sort|rest)(?:\s*,\s*(?:continue|together|sort|rest))*\s*\]\s*$")  # Gemma가 답 끝에 흘린 칩 종류
# 누구에게나 할 수 있는 빈 물음 ("다른 궁금한 점 있으신가요?"). 꾸밈말이 바로 앞에 있을 때만 봄: 넓게 보면 "책에서 기억에 남는 부분이 있었나요?"까지 지움.
# shortcut: 낱말 규칙이라 다르게 묻는 빈 물음은 놓침, 지시와 함께 씀
_EMPTY = re.compile(r"(?<![가-힣])(궁금한|(하고(?= 싶은 (이야기|얘기|말))|나누고|들려주고|말하고) 싶은|특별한|건드리는) (점|이야기|얘기|말씀|일|순간|것|거|게|건)(이|가|은|는|도|이라도|라도)?( 같은 (것|거|게|건)(이|가|은|는|도)?)?\s*(있|없)(\S*요[~.]*\?|(으신|으시|으세|으셨)\S*요[~.]*)$")
_LINKED = re.compile(r" \S*(데|지만|니까|고|서), ")  # 안내나 답이 같은 문장 앞쪽에 있음
BYE = re.compile(r"(잘게|잘래|(?<!따라)(갈게|갈래)|올게|끊을게|그만할게|그만할래|잘 ?자|굿 ?나잇|안녕히 계세)요?[\s.!~^ㅎㅋ]*$")  # 작별 인사로 끝난 말. 말끝만 봐서 "잘게 썬 양파"는 걸리지 않음
_THANKS = re.compile(r"(고마워|고맙습니다|감사합니다|감사해)요?[\s.!~^ㅎㅋ]*$")
_OWN_SONG = re.compile(r"(무슨|어떤) (노래|곡|음악|가사)(를|을)? ?(만들|만드|쓰|써|짓|지어|고치|하고)|(만드는|만들던|쓰는|쓰던|고치는) (노래|곡|가사)"
                       r"|(노래|곡|가사)(는|은|를|을)? ?(잘 ?(돼|되)|(만들|쓰|짓)고 (있어|있나|계))|(뭐|뭘) ?(하고 (있|계)|(해요?|하세요)[?\s]*$|했어|만들(었|고|어))")
_NOT_ASKING = re.compile(r"[냐라다]고(?!요?\?)")  # 남의 말을 옮기는 말


def asks_own_song(text: str) -> bool:
    """소절이의 노래·근황을 묻는 말인지 (FR-AUTO-03)."""
    return any(_OWN_SONG.search(s) and re.search(r"\?|무슨|어떤|(뭐|뭘) ?해", s) and not _NOT_ASKING.search(s) for s in re.split(r"(?<=[.!?])\s+", text))


# 힘든 이야기가 분명한 낱말. shortcut: 돌려 말한 힘든 이야기는 놓침, 그때는 모델이 고른 topic이 막음 (낱말을 계속 늘리지 않음)
_HARD = re.compile(r"힘들|지[쳐쳤친]|싸[우웠워]|말다툼|다퉜|헤어[지졌]|돌아가[시셨]|하늘나라|무지개다리|눈물|울었|혼났|거절|무서[우운울움워웠]|무섭|걱정|속상|외로[우운울움워웠]|외롭|버티|불합격|최악")
_TIRED = re.compile(r"지[쳐쳤친]|녹초|아무 생각|피곤")
_REQUEST = re.compile(r"\?\s*$|(줘|주세요|줄래|부탁\S*)요?[\s.!~ㅠㅜㅎㅋ]*$")  # 소절이에게 묻거나 부탁하는 말


def _hard(text: str) -> bool:
    return bool(_HARD.search(text)) or memory.is_health(text)


_ASKED = re.compile(r"가사|노래|한 ?소절|소절(?![이아])")
_CARE = re.compile(r"AI|병원|의사|상담|신고|간주[되돼된될됩]|세요[.!~]*$")  # 음악 말이 섞여도 지우지 않는 문장: AI 고지, 안내, "폭력으로 간주돼요", 권하는 말. 비유만 지움
_WORRY = re.compile(r"걱정|마음에 걸|마음이 쓰|놀랐")  # 소절이가 걱정을 말한 답: 확인하는 물음을 둠
_LYRIC_OF = re.compile(r"(가사|노래)로|가사(를|만| ?한| ?하나)")  # "이걸 가사로 써 줬으면"
_OPENER = re.compile("심심|얘기|이야기|할 말|고민|수다|대화|말동무|물어 ?봐|질문")
_flat = re.compile(r"[\W_]+")


def _keep(text: str, drop) -> str:
    """drop에 걸리는 문장을 뺌. 안내 번호가 든 문장은 빼지 않고, 남는 말이 없으면 그대로 둠."""
    parts = re.split(r"(?<=[.?!~…])\s+|\n+", text)
    keep = [p for p in parts if guard.NUMBER.search(p) or not drop(p)]
    if not any(keep) or len(keep) == len(parts):
        return text
    return re.sub(r"^(하지만|그래도|그리고|그래서|그런데|그러니까?),? ", "", " ".join(keep)) if keep[0] != parts[0] else " ".join(keep)


def finish(out: TurnReplyOut, text: str, past: list[str], lyric_ok: bool, hard: bool) -> TurnReplyOut:
    """작은 모델이 지시만으로는 지키지 못하는 것을 코드로 마무리: 힘든 이야기에는 음악 말과 가사를 빼고(FR-EMO-03),
    이미 한 말을 되풀이한 문장을 빼고(FR-ID-04), 가사는 가끔만 붙임(FR-EXP-02). text: 사용자의 마지막 말. hard: 최근에 힘든 이야기를 했는지 (낱말만 보므로 가사를 붙일지에만 쓰고, 문장은 지우지 않음)."""
    heavy, own = out.topic == "힘든 일" or not lyric_ok, asks_own_song(text)
    make = r"가사|한 ?소절|한 줄(?!씩)" + ("" if heavy or hard else r"|노래|(써|지어|만들어|불러|보여) ?(줘|주)")
    asked = bool(_LYRIC_OF.search(text)) or out.topic == "고르기나 만들기" and bool(re.search(make, f"{text}\n{out.reply}")) or bool(_ASKED.search(text)) and (not (heavy or hard) or re.search(r"가사|소절|한 줄|(지어|써|적어|만들어) ?(봤|드)", out.reply) or any(_ASKED.search(s) and _REQUEST.search(s) for s in re.split(r"(?<=[.!?~ㅠㅜㅎㅋ])\s+", text)))
    lyric = (out.lyric or "").strip(" \n\"“”'‘’")
    if lyric:  # 답 끝에도 쓴 가사는 걷어 냄
        rest = re.sub(rf"\s*[\"“'‘]?{re.escape(lyric)}[\"”'’]?\s*$", "", out.reply) or out.reply
        rest = _keep(rest, lambda p: _flat.sub("", lyric) in _flat.sub("", p))
        if rest != out.reply and own and not heavy:
            lyric = ""  # 자기 노래를 이야기하며 인용한 말이 곧 답이라 그대로 둠
        else:
            out.reply = rest
        if (not asked or own) and _flat.sub("", lyric) in _flat.sub("", out.reply):  # 한 문장뿐이라 못 뺀 것은 두 번 보이지 않게
            lyric = ""
    music = "|".join(llm.habit_words()) or "$^"
    out.reply = re.sub(rf"[\"“'‘]({music})[\"”'’]", r"\1", out.reply)
    out.reply = re.sub(rf"(?<=[.?!~…])\s*\(?({music})\)?[.!]?\s*$", "", out.reply)  # 답 끝에 낱말만 덩그러니 흘린 것
    if heavy and not asked and not own:
        words = [w for w in llm.habit_words() if w not in text]
        out.reply = _keep(out.reply, lambda p: any(w in p for w in words) and not _CARE.search(p))
    opener = _OPENER.search(text) or len(text.split()) <= 2 and "?" not in text  # "심심해요", "할 얘기 있어"처럼 말만 건넸을 때는 이야기를 여는 물음이 필요함
    bye = BYE.search(text) or _THANKS.search(text)  # 작별하는 사용자는 누구든 붙잡지 않음
    if _TIRED.search(text) and out.topic != "좋은 일":  # 지친 사용자에게 하루를 되짚게 하지 않음
        out.reply = _keep(out.reply, lambda p: re.search(r"(가장|제일) 기억.*\?$", p))
    if not _hard(text) and not _WORRY.search(out.reply) and out.topic not in ("힘든 일", "고르기나 만들기") and (bye or lyric_ok and not opener):  # 걱정해서 묻는 말과 판단을 돕는 물음은 둠
        cut = _keep(out.reply, lambda p: _EMPTY.search(p) and not _LINKED.search(p))
        if bye or len(_flat.sub("", cut)) > 5:  # "네."만 남으면 대화가 끊김
            out.reply = cut
    if lyric_ok and not own:  # 노래를 다시 물으면 같은 소절을 다시 말해도 됨
        said = _flat.sub("", "".join(past))
        out.reply = _keep(out.reply, lambda p: any(
            f[i:i + 12] in said for f in [_flat.sub("", p)] for i in range(len(f) - 11)))
    due = not hard and out.topic in ("좋은 일", "뜻밖의 일") and not any(LYRIC.search(p) for p in past[-2:])
    out.lyric = lyric if lyric_ok and lyric and (asked or due and len(lyric) <= 40) else None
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
