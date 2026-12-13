"""MVP v0.16.0: 컴패니언 M6 페르소나 교체 (FR-CMP-01): 정체성 시트만 바꾸고 엔진은 그대로."""
import pytest

from mwonil.llm import client as llm


def test_persona_sheet_switch(monkeypatch):
    base = llm.persona_prompt("turn_reply.md")
    assert "인공지능 참견쟁이" in base
    monkeypatch.setenv("MWONIL_PERSONA", "persona_artist.md")
    artist = llm.persona_prompt("turn_reply.md")
    assert "싱어송라이터" in artist and "참견쟁이" not in artist.split("# 이번 일")[0]
    assert artist.endswith(llm.prompt("turn_reply.md"))  # 일(흐름) 프롬프트는 같음
    for must in ("109", "AI라고", "연인", "지어내"):  # 안전 규칙은 캐릭터가 바뀌어도 그대로
        assert must in artist


@pytest.mark.parametrize("bad", ["../config.yaml", "turn_reply.md", "persona_none.md", "persona.txt"])
def test_persona_sheet_rejects_other_files(monkeypatch, bad):
    monkeypatch.setenv("MWONIL_PERSONA", bad)
    with pytest.raises(ValueError):
        llm.persona_prompt("turn_reply.md")
