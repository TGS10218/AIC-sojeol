"""MVP v0.16.0: 정체성 시트(FR-CMP-01)와 SOJEOL_PERSONA 검증."""
import pytest

from sojeol.llm import client as llm


def test_persona_sheet_is_sojeol():
    base = llm.persona_prompt("turn_reply.md")
    head = base.split("# 이번 일")[0]
    assert "싱어송라이터" in head and "참견쟁이" not in head  # 분리 뒤 기본 시트는 소절이 하나
    assert base.endswith(llm.prompt("turn_reply.md"))  # 시트 + 일(흐름) 프롬프트
    for must in ("109", "AI라고", "연인", "지어내"):  # 안전 규칙
        assert must in head


@pytest.mark.parametrize("bad", ["../config.yaml", "turn_reply.md", "persona_none.md", "persona.txt"])
def test_persona_sheet_rejects_other_files(monkeypatch, bad):
    monkeypatch.setenv("SOJEOL_PERSONA", bad)
    with pytest.raises(ValueError):
        llm.persona_prompt("turn_reply.md")
