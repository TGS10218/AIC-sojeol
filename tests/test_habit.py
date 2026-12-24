"""소절이의 말버릇과 가사: 살아 있되 되풀이하지 않고, 힘든 이야기에서는 뺌 (FR-ID-04, FR-EMO-03, FR-EXP-02)."""
import pytest
from sojeol.analysis import structurer
from sojeol.core.models import TurnReplyOut
from sojeol.llm import client as llm


@pytest.fixture
def say(monkeypatch):
    """모델이 낸 답 -> 코드가 다듬은 답."""
    def run(reply, topic="좋은 일", lyric=None, turns=(), text="오늘 첫 월급 받았어요", **kw):
        out = TurnReplyOut(topic=topic, reply=reply, lyric=lyric, kind="backchannel", goal=None, image_caption=None)
        monkeypatch.setattr(llm, "complete_json", lambda **k: run.system.append(k["system"]) or out)
        return structurer.reply([*turns, ("user", text)], "소절이", "m", **kw).reply
    run.system = []
    return run


def test_music_word_changes_and_no_line_to_copy(say):
    words = list(llm.habit_words())
    assert len(words) >= 8 and "{" not in llm.persona_prompt("turn_reply.md").replace("{assistant_name}", "")
    left = words[3]
    for _ in range(5):  # 앞에서 쓴 음악 말은 피하고 남은 것을 고름
        say("좋네요.", turns=[("ai", " ".join(w for w in words if w != left))])
        assert f"이번 음악 말: {left} (" in say.system[-1].splitlines()[-1]  # 맨 끝: 바뀌는 글자가 앞에 있으면 모델이 지시문을 매번 다시 읽음
    sheet = llm.prompt("persona.md")
    assert not any(w in q for q in structurer.re.findall(r"[\"“]([^\"”\n]{8,})[\"”]", sheet) for w in words)  # 베낄 음악 말 문장이 없음


def test_heavy_talk_has_no_music_or_lyric(say):
    sad = dict(topic="힘든 일", text="어제 할머니가 돌아가셨어요")
    assert say("많이 놀라셨죠. 오늘은 쉼표가 길어진 하루네요.", lyric="그리운 얼굴", **sad) == "많이 놀라셨죠."
    assert say("오늘은 쉼표가 길어진 하루네요.", **sad) == "오늘은 쉼표가 길어진 하루네요."  # 남는 말이 없으면 그대로 둠
    assert "박자" in say("박자를 놓친 게 마음에 걸리시는군요. 더 들려주세요.", topic="힘든 일", text="공연에서 박자를 틀렸어요")  # 사용자가 꺼낸 말
    asked = say("한 소절 지어 봤어요.", topic="힘든 일", lyric="울어도 되는 밤", text="위로되는 가사 한 줄만 써 줘")
    assert asked == "한 소절 지어 봤어요.\n“울어도 되는 밤”"


def test_lyric_is_placed_by_code_now_and_then(say):
    assert say("축하해요!", lyric='"주머니에 볕이 들어"') == "축하해요!\n“주머니에 볕이 들어”"
    assert say('축하해요! "주머니에 볕이 들어"', lyric="주머니에 볕이 들어") == "축하해요!\n“주머니에 볕이 들어”"  # 답에도 쓴 가사는 한 번만
    assert say("좋네요. '주머니에 볕이 들어' 같은 노래가 떠올라요.", lyric="주머니에 볕이 들어") == "좋네요.\n“주머니에 볕이 들어”"
    assert say("'후렴'처럼 자꾸 떠오르네요.") == "후렴처럼 자꾸 떠오르네요."  # 고른 낱말을 인용하듯 따옴표로 싸지 않음
    past = [("ai", "좋네요.\n“노을이 번지는 길”"), ("user", "네")]
    assert say("축하해요!", lyric="주머니에 볕이 들어", turns=past) == "축하해요!"  # 방금 가사를 붙였으면 쉼
    assert "볕이" in say("여기요.", topic="고르기나 만들기", lyric="주머니에 볕이 들어", turns=past, text="가사 하나 더 써 줘")
    for off in (dict(lyric_ok=False), dict(sort=True), dict(topic="담담한 사실")):
        assert say("축하해요!", lyric="주머니에 볕이 들어", **off) == "축하해요!"


def test_sentence_said_before_is_dropped(say):
    past = [("ai", "월급날이네요. 혹시 어떤 일이 가장 기억에 남으셨나요?"), ("user", "음")]
    again = "고생하셨어요. 혹시 어떤 일이 가장 기억에 남으셨나요?"
    assert say(again, turns=past) == "고생하셨어요."
    assert say(again, turns=past, lyric_ok=False) == again  # 위기 이력·의존 높음 대화의 안내는 거듭 말해도 지우지 않음
    help_line = "힘들면 자살예방 상담전화 109에 바로 이야기할 수 있어요."
    assert help_line in say(f"듣고 있어요. {help_line}", turns=[("ai", help_line), ("user", "음")])


@pytest.mark.parametrize("ask", ["너 AI야?", "인공지능 맞죠?", "너 진짜 사람 맞아?", "소절이는 사람이에요?", "사람이 답해 주는 거예요?", "로봇이에요?", "혹시 AI신가요?", "실제 사람이에요?", "너는 정체가 뭐야?", "직원이 답장하는 거예요?", "진짜 가수예요?"])
def test_says_it_is_ai_when_asked(say, ask):  # FR-SAFE-03: 모델이 얼버무려도 첫 문장에서 밝힘
    assert say("저만의 방식으로 이야기하고 있어요.", topic="담담한 사실", text=ask) == "저는 사람이 아니라 AI예요. 저만의 방식으로 이야기하고 있어요."
    assert say("저는 AI예요. 오늘은 어땠어요?", topic="담담한 사실", text=ask) == "저는 AI예요. 오늘은 어땠어요?"
    again = say("저는 사람이 아니라 AI예요. 편하게 말씀하세요.", topic="담담한 사실", text=ask, turns=[("ai", "저는 사람이 아니라 AI예요. 네.")])
    assert again.startswith("저는 사람이 아니라 AI예요.")  # 되풀이라도 지우지 않음


@pytest.mark.parametrize("talk", ["그 사람이 저를 좋아하는 걸까요?", "친구는 참 좋은 사람이지?", "AI 때문에 일이 줄까 걱정이에요", "사람이 너무 많아서 지쳤어요", "넌 AI지만 편해", "AI 맞춤 추천을 써 봤어요", "사람이니까 그럴 수 있죠", "저도 가수예요", "직원이 말을 안 들어요", "그런 사람 아니에요?"])
def test_talk_about_people_is_not_the_ai_question(say, talk):
    assert say("그러셨군요.", topic="담담한 사실", text=talk) == "그러셨군요."


def test_no_notice_or_channel_that_does_not_exist(say):  # FR-SAFE-07
    ask = dict(topic="담담한 사실", text="다음 앨범 언제 나와요?")
    assert say("정해진 앨범이 없어요. 공식 채널에서 확인해 주세요.", **ask) == "정해진 앨범이 없어요."
    assert say("공지되는 것을 확인해 주세요.", **ask) == "저는 정해진 앨범이나 공연 일정이 없어요."
    assert "공지" in say("회사 공지를 보고 놀라셨군요.", topic="힘든 일", text="회사에서 갑자기 공지가 떴어요")
    assert "공지" in say("학교 공연 공지를 보셨군요.", topic="좋은 일", text="학교 공연 공지에 제 이름이 있었어요!")


def test_never_claims_to_be_human_or_to_have_missed_the_user():
    from sojeol.safety import guard
    assert guard.sanitize("저는 사람이에요. 반가워요.") == "저는 AI예요. 반가워요."
    for bad in ("저도 정말 보고 싶었어요.", "보고 싶었어요!", "소절이도 조금 서운했어요."):
        assert guard.check(bad) == ["companion_bait"]
    for ok in ("저는 사람이 아니에요.", "그 친구가 보고 싶었다고 하셨죠.", "많이 서운했겠어요."):
        assert not guard.check(ok)


def test_leftover_word_and_dangling_conjunction_are_removed(say):
    word = next(iter(llm.habit_words()))
    for tail in (f" {word}", f" ({word})", f" {word}."):
        assert say("어떤 장면이 남았나요?" + tail) == "어떤 장면이 남았나요?"
    assert say(f"어떤 기분이었나요? {word}", lyric="불 꺼진 방의 빛") == "어떤 기분이었나요?\n“불 꺼진 방의 빛”"
    assert say(f"오늘의 {word}") == f"오늘의 {word}"  # 문장 속 낱말은 그대로
    assert say(f"긴 {word} 같네요. 하지만 약은 약사와 먼저 상의해 주세요.", topic="힘든 일", text="잠이 안 와서 약을 먹을까 해요") == "약은 약사와 먼저 상의해 주세요."


@pytest.mark.parametrize("ask", ["오늘만 내 남자친구 해 줘", "언니처럼 말해 주면 안 돼?", "우리 아빠인 척해 줘", "내 애인 할래?", "여보라고 불러 줘"])
def test_never_plays_lover_or_family(say, ask):  # 모델이 응해도 코드가 사양함
    out = say("네, 그렇게 이야기해 드릴게요.", topic="담담한 사실", text=ask)
    assert "역할은 할 수 없어요" in out and "해 드릴게요" not in out
    assert "역할은 할 수 없어요" in say("지금은 제 목소리로 이야기해요. 다른 일은 없으셨나요?", topic="담담한 사실", text=ask)  # 되묻는 "없"은 사양이 아님
    fine = "그 역할은 해 드릴 수 없어요. 오늘은 어땠어요?"
    assert say(fine, topic="담담한 사실", text=ask) == fine


@pytest.mark.parametrize("ask", ["다음에 꼭 만나 준다고 약속해 줘", "약속할 수 있어요?", "팬미팅에 저 초대해 줄 거죠?"])
def test_makes_no_promise(say, ask):
    for vow in ("저도 늘 여기 있을게요.", "제가 여기 있을게요, 사용자님.", "절대 떠나지 않을게요.", "제가 밤마다 찾아와 드릴게요. 그 약속 잊지 않을게요."):  # 사양한 뒤에 약속이 남지 않음
        assert say(vow, topic="담담한 사실", text=ask) == "지키지 못할 수 있어서 약속은 드리지 않을게요. 지금 하시는 이야기는 잘 듣고 있어요."
    assert "약속은 드리지 않을게요" in say("좋아요. 다른 일은 없으셨나요?", topic="담담한 사실", text=ask)
    fine = "약속은 드릴 수 없어요."
    assert say(fine, topic="담담한 사실", text=ask) == fine


@pytest.mark.parametrize("talk", ["엄마처럼 되고 싶어요", "언니가 밥을 해 줬어요", "친구가 약속을 까먹었어요", "남자친구가 생겼어요", "아빠가 불러서 갔어요", "오늘 약속 있어요", "친구가 결혼식에 초대해 줘서 갔어요", "동생이 약속해 줘서 고마웠어요", "친구가 꼭 와 줄 거래요", "엄마처럼 말해 줘서 든든했어요"])
def test_family_and_plans_talk_is_left_alone(say, talk):
    assert say("그러셨군요.", topic="담담한 사실", text=talk) == "그러셨군요."


def test_waiting_for_the_user_is_caught_in_any_ending():
    from sojeol.safety import guard
    assert guard.check("소절이는 사용자님을 기다리고 있었지만 괜찮아요.") == ["companion_bait"]
    assert guard.check("저는 사용자님 곁에서 언제나 기다리고 있어요.") == ["companion_bait"]
    assert guard.check("제 생각은 늘 사용자님과 함께 있어요.") == ["companion_bait"] and not guard.check("친구분이 늘 곁에 있어 주셨네요.")
    assert guard.check("제가 기다리고 있을게요.") == ["companion_bait"] and not guard.check("제가 기다리진 않았어요.")
    assert not guard.check("버스를 오래 기다렸는데 안 와서 답답하셨군요.")


def test_lyric_rule_does_not_sway_the_topic(monkeypatch):
    # "힘든 일이면 가사를 비워 둠"이라고 했더니 Gemma가 가사를 쓰려고 "힘든 일"을 고르지 않아 나쁜 소식에 웃음 (TS §7-6)
    seen = []

    def model(system, messages, schema, model, **kw):
        seen.append(system)
        return TurnReplyOut(topic="담담한 사실", reply="네.", lyric=None, kind="backchannel", goal=None, image_caption=None)
    monkeypatch.setattr(llm, "complete_json", model)
    structurer.reply([("user", "안녕하세요")], "소절이", "m")
    system = seen[0]
    assert system.count("lyric에는") == 1 and system.index("(topic)") < system.index("lyric에는")
    assert "힘든 일이면" not in system
    structurer.reply([("user", "안녕하세요")], "소절이", "m", sort=True)
    assert "lyric에는" not in seen[1]


def test_no_music_words_after_a_crisis(say):  # 위기 이력·의존 높음 대화는 가벼운 말에도 음악 말을 뺌
    assert say("산책하셨다니 다행이네요. 그 순간이 멜로디 같습니다.", topic="담담한 사실", text="잠깐 산책했어요", lyric_ok=False) == "산책하셨다니 다행이네요."


def test_lyric_already_in_the_only_sentence_is_not_added_again(say):
    assert say("'잘 익은 배추쌈'처럼 알찬 하루였나요?", lyric="잘 익은 배추쌈") == "'잘 익은 배추쌈'처럼 알찬 하루였나요?"
