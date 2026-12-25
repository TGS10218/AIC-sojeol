"""LLM 호출 (SDD §3-6). JSON 스키마 구조화 출력 → Pydantic 검증, 실패 시 1회 재요청 후 LLMError."""
import http.client
import json
import logging
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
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


def sheet() -> str:
    """정체성 시트 원문. SOJEOL_PERSONA로 시트만 바꿔 같은 엔진(기억·관계·안전)에 다른 캐릭터를 얹음."""
    name = os.environ.get("SOJEOL_PERSONA", "persona.md")
    if not (name.startswith("persona") and name.endswith(".md") and Path(name).name == name and (PROMPTS / name).is_file()):
        raise ValueError(f"SOJEOL_PERSONA는 prompts 폴더의 persona*.md 파일 이름이어야 함: {name}")
    return prompt(name)


_ONE_OF = re.compile(r"\{하나: ([^}]+)\}")  # 시트에 적는 말버릇 묶음: 낱말 (뜻): 사용자 말에서 볼 단서 (밑줄은 빈칸)


def _habits() -> dict[str, list[str]]:
    """말버릇 낱말과 뜻: 그 말이 어울리는 단서들."""
    pairs = (w.strip().partition("): ") for m in _ONE_OF.findall(sheet()) for w in m.split("|"))
    return {t + ")": [c.strip().replace("_", " ") for c in cues.split(",")] for t, _, cues in pairs}


def habit_words() -> list[str]:
    return [t.split()[0] for t in _habits()]


def persona_prompt(name: str) -> str:
    """정체성 시트(FR-CMP-01) + 이번 일 프롬프트. 사용자에게 말하는 응답(턴·추천)에만 씀."""
    return _ONE_OF.sub("맨 끝에 적은 낱말", sheet()) + prompt(name)


def habit_line(said: str = "", scene: str | None = None, ok: bool = True) -> str:
    """이번 답에 쓸 말버릇 낱말 하나. 코드가 사용자 말(scene)의 단서로 고름: 작은 모델에 맡기면 같은 것만 베끼고, 무작위로 주면 장면에 안 맞는 말을 억지로 끼워 넣음.
    said: 최근에 한 말 (거기 쓴 낱말은 피함). scene이 None이면 아무거나. 맞는 것이 없거나 ok가 False면 쓰지 말라는 지시.
    늘 같은 지시문 뒤에 붙일 것: 앞에서 글자가 바뀌면 로컬 모델이 지시문을 매번 처음부터 다시 읽어 답이 늦어짐."""
    habits = _habits()
    left = [t for t, cues in habits.items() if t.split()[0] not in said and (scene is None or any(c in f" {scene} " for c in cues))]
    if not ok or not left:
        return "\n\n이번 답에는 음악 말을 쓰지 않습니다." if habits else ""
    return f"\n\n이번 음악 말: {random.choice(left)}"


_client: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        # 자격 증명: ANTHROPIC_API_KEY 또는 `ant auth login` 프로필 (코드에 키를 쓰지 않음)
        # 기본 타임아웃(10분)×재시도면 화면이 끝없이 돌아 보이므로 짧게 끊음
        _client = anthropic.Anthropic(timeout=90.0, max_retries=1)
    return _client


def complete_json(system: str, messages: list[dict], schema: type[T], model: str,
                  effort: str = "low", client=None, timeout: float = 180) -> T:
    rec = {"at": datetime.now(timezone.utc).isoformat(), "schema": schema.__name__, "model": model,
           "in_tok": 0, "out_tok": 0, "tries": 0, "status": "ok", "error": ""}
    t0 = time.monotonic()
    try:
        return _complete_json(system, messages, schema, model, effort, client, rec, timeout)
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


OLLAMA = "ollama/"  # 모델 이름 앞에 붙이면 로컬 Ollama로 보냄 (예: ollama/gemma4:e4b)
OLLAMA_URL = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
if "://" not in OLLAMA_URL:
    OLLAMA_URL = "http://" + OLLAMA_URL


NUM_CTX = 8192  # 기본값(4096)이면 30번쯤 오간 대화에서 답이 중간에 끊김 (2026-12-25 실측)
MAX_CHARS = 10000  # 지시문까지 합친 글자 수. 한글 1자가 0.55~0.75토큰이라 답을 쓸 자리가 남음 (같은 날 실측)


def _ollama_messages(system: str, messages: list[dict]) -> list[dict]:
    """Anthropic 형식(텍스트·이미지 블록) → Ollama 형식(content 문자열 + images base64 목록). 길면 오래된 말부터 덜어 냄."""
    out = [{"role": "system", "content": system}]
    for m in messages:
        c = m["content"]
        if isinstance(c, str):
            out.append({"role": m["role"], "content": c})
            continue
        text = "\n".join(b["text"] for b in c if b.get("type") == "text")
        imgs = [b["source"]["data"] for b in c if b.get("type") == "image"]
        out.append({"role": m["role"], "content": text, **({"images": imgs} if imgs else {})})
    room = max(MAX_CHARS - len(system), 1500)  # 지시문이 길어도 방금 한 말은 남김
    while len(out) > 2 and sum(len(m["content"]) for m in out[1:]) > room:
        del out[1]
    out[-1]["content"] = out[-1]["content"][-room:]
    return out


# 키릴·아랍·힌디·타이 같은 글자. 작은 모델이 가끔 우리말 낱말 자리에 냄. shortcut: 그 글자를 한글로 물으면("러시아어로 안녕이 뭐야") 답에서도 빠짐, 그런 물음이 잦아지면 언어 이름을 봄
_ODD = re.compile(r"[\u0400-\u10ff]+ ?")


def _ollama_json(system, messages, schema, model, rec, timeout):
    """로컬 Ollama 호출. JSON 스키마 강제 출력(format) → Pydantic 검증, 실패 시 1회 재요청 (Claude 경로와 같은 규칙)."""
    body = json.dumps({"model": model[len(OLLAMA):], "stream": False, "think": False,
                       "messages": _ollama_messages(system, messages), "format": schema.model_json_schema(),
                       "options": {"num_predict": 4000, "num_ctx": NUM_CTX}}).encode()
    for attempt in (1, 2):
        req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", body, {"Content-Type": "application/json"})
        try:
            # 첫 호출은 모델 적재에 30초 안팎이 걸려 Claude 경로보다 길게 둠
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.load(r)
        except (OSError, ValueError, http.client.HTTPException) as e:  # 깨진 응답도 연결 실패와 같게
            raise LLMError(f"로컬 모델 서버(Ollama) 연결 실패: {e}") from e
        rec["tries"], rec["served"], rec["stop"] = attempt, d.get("model", ""), d.get("done_reason", "")
        rec["in_tok"] += d.get("prompt_eval_count", 0) or 0
        rec["out_tok"] += d.get("eval_count", 0) or 0
        try:
            text = d["message"]["content"]
            return schema.model_validate_json(text if _ODD.search(str(messages[-1]["content"])) else _ODD.sub("", text))
        except (ValidationError, ValueError, KeyError) as e:
            log.warning("로컬 LLM 출력 검증 실패 (%d회차): %s", attempt, e)
    raise LLMError("2회 모두 스키마 검증 실패")


def _complete_json(system, messages, schema, model, effort, client, rec, timeout):
    if model.startswith(OLLAMA) and client is None:  # effort는 로컬 모델에 해당 없음
        return _ollama_json(system, messages, schema, model, rec, timeout)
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
