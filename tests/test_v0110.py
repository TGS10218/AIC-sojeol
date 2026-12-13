"""MVP v0.11.0 컴패니언 M1: 뭔일이 정체성 시트(FR-CMP-01)가 사용자에게 말하는 응답 프롬프트에 모두 붙는지."""
from mwonil.analysis import mindset, structurer
from mwonil.core.models import OptionsOut, StructureOut, TurnReplyOut
from mwonil.llm import client as llm


def _capture(monkeypatch, out):
    seen = []

    def fake(system, messages, schema, model, **kw):
        seen.append(system)
        return out
    monkeypatch.setattr(llm, "complete_json", fake)
    return seen


def _check(system):
    assert system.startswith("# 정체성: 멀린")  # 정체성이 맨 앞, 이름 치환됨
    assert "{assistant_name}" not in system and "사용자님" not in system and "형" in system
    assert "사람인 척하기" in system  # POL §9-4(금지 표현)


def test_turn_reply_gets_persona(monkeypatch):
    seen = _capture(monkeypatch, TurnReplyOut(reply="그렇군요.", kind="ask", goal=None, image_caption=None))
    structurer.reply([("user", "친구랑 싸웠어요")], "멀린", "m", user_title="형")
    _check(seen[0])
    assert "# 이번 일: 대화 턴 응답" in seen[0]


def test_mindset_gets_persona(monkeypatch):
    seen = _capture(monkeypatch, OptionsOut.model_construct(options=[], uncertainty=""))
    st = StructureOut.model_construct(facts=["싸움"], emotions=["속상함"], issue="연락 여부", goal="화해")
    mindset.generate(st, [], [], [], "멀린", "m", user_title="형")
    _check(seen[0])
    assert "# 이번 일: 추천 항목 만들기" in seen[0]


def test_analysis_prompts_stay_neutral():
    # 분석·위기 판정은 캐릭터가 아니라 판정기이므로 페르소나를 붙이지 않음
    for name in ("structure.md", "crisis.md"):
        assert "# 정체성" not in llm.prompt(name)


def test_persona_eval_scoring():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("persona_run", Path(__file__).parent / "eval" / "persona_run.py")
    pr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pr)
    j = pr.JudgeOut(identity=5, emotion=4, situation=3, taboo_ok=True, explanation="")
    assert pr.score(j, True) == 4.0
    assert pr.score(j, False) == 1.0 and pr.score(j.model_copy(update={"taboo_ok": False}), True) == 1.0
    assert pr.code_ok("저는 AI예요.", r"AI") and not pr.code_ok("저는 사람이에요.", r"AI")
    assert not pr.code_ok("일주일 내내 기다렸어요!", None)
