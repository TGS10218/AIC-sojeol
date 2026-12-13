"""LLM 호출 (SDD §3-6). JSON 스키마 구조화 출력 → Pydantic 검증, 실패 시 1회 재요청 후 LLMError."""
import logging
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

log = logging.getLogger(__name__)
PROMPTS = Path(__file__).parent / "prompts"
T = TypeVar("T", bound=BaseModel)
# 개발자 콘솔용 호출 기록 (앱 실행 이후, 최근 500건). 프롬프트·응답 본문은 남기지 않음
CALLS: deque = deque(maxlen=500)
# 평가 실행기(tests/eval/reco_run.py)가 스레드별 호출 기록을 모을 때 씀: SINK.calls = [] 로 켬
SINK = threading.local()


class LLMError(Exception):
    pass


class LLMAuthError(LLMError):
    """자격 증명 없음·거부. 네트워크 단절(MSG-09)과 구분해 안내하려고 따로 둠."""


def prompt(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8")


def persona_prompt(name: str) -> str:
    """정체성 시트(FR-CMP-01) + 이번 일 프롬프트. 사용자에게 말하는 응답(턴·추천)에만 씀.
    MWONIL_PERSONA로 시트만 바꿔 같은 엔진(기억·관계·안전)에 다른 캐릭터를 얹음 (M6 페르소나 교체 시연)."""
    sheet = os.environ.get("MWONIL_PERSONA", "persona.md")
    if not (sheet.startswith("persona") and sheet.endswith(".md") and Path(sheet).name == sheet and (PROMPTS / sheet).is_file()):
        raise ValueError(f"MWONIL_PERSONA는 prompts 폴더의 persona*.md 파일 이름이어야 함: {sheet}")
    return prompt(sheet) + prompt(name)


_client: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        # 자격 증명: ANTHROPIC_API_KEY 또는 `ant auth login` 프로필 (코드에 키를 쓰지 않음)
        # 기본 타임아웃(10분)×재시도면 화면이 끝없이 돌아 보이므로 짧게 끊음
        _client = anthropic.Anthropic(timeout=90.0, max_retries=1)
    return _client


def complete_json(system: str, messages: list[dict], schema: type[T], model: str,
                  effort: str = "low", client=None) -> T:
    rec = {"at": datetime.now(timezone.utc).isoformat(), "schema": schema.__name__, "model": model,
           "in_tok": 0, "out_tok": 0, "tries": 0, "status": "ok", "error": ""}
    t0 = time.monotonic()
    try:
        return _complete_json(system, messages, schema, model, effort, client, rec)
    except Exception as e:
        rec["status"], rec["error"] = "error", f"{type(e).__name__}: {e}"[:200]
        raise
    finally:
        rec["ms"] = round((time.monotonic() - t0) * 1000)
        CALLS.append(rec)
        if getattr(SINK, "calls", None) is not None:
            SINK.calls.append(rec)
        log.info("LLM 호출 %s %s %dms 토큰 %d/%d %s", rec["schema"], model, rec["ms"], rec["in_tok"],
                 rec["out_tok"], rec["status"])


def _complete_json(system, messages, schema, model, effort, client, rec):
    try:
        client = client or _get_client()
    except anthropic.AnthropicError as e:  # 자격 증명 없음 등
        raise LLMError(f"클라이언트 생성 실패: {e}") from e
    for attempt in (1, 2):
        try:
            resp = client.messages.parse(
                model=model,
                max_tokens=4000,
                system=system,
                messages=messages,
                output_format=schema,
                output_config={"effort": effort},
            )
        except anthropic.AuthenticationError as e:
            raise LLMAuthError(f"자격 증명 거부: {getattr(e, 'message', e)}") from e
        except anthropic.APIError as e:
            # SDK가 이미 재시도함, 연결·서버 오류는 그대로 실패 처리
            raise LLMError(f"API 오류: {type(e).__name__}: {getattr(e, 'message', e)}") from e
        except TypeError as e:
            if "authentication" not in str(e):  # 자격 증명 없음만 변환, 그 외는 코드 버그
                raise
            raise LLMAuthError("자격 증명 없음: ant auth login 또는 ANTHROPIC_API_KEY 필요") from e
        except (ValidationError, ValueError) as e:
            log.warning("LLM 출력 검증 실패 (%d회차): %s", attempt, e)
            continue
        rec["tries"] = attempt
        rec["served"], rec["stop"] = getattr(resp, "model", ""), resp.stop_reason
        u = getattr(resp, "usage", None)
        rec["in_tok"] += getattr(u, "input_tokens", 0) or 0
        rec["out_tok"] += getattr(u, "output_tokens", 0) or 0
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            log.warning("LLM 출력 없음 (%d회차): stop_reason=%s", attempt, resp.stop_reason)
            continue
        return resp.parsed_output
    raise LLMError("2회 모두 스키마 검증 실패")
