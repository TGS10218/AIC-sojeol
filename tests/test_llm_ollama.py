"""로컬 Ollama 경로 (client.py `ollama/` 모델). HTTP는 모의, 실제 서버 불필요."""
import io
import json
import urllib.error

import pytest

from sojeol.core.models import CrisisOut
from sojeol.llm import client as llm

OK = json.dumps({"kind": "suicide", "evidence": "x", "crisis": True})


def fake_urlopen(contents, sent):
    """contents를 차례로 Ollama 응답 본문으로 돌려줌. 예외면 던짐. 보낸 요청 본문은 sent에 모음."""
    contents = list(contents)

    def urlopen(req, timeout=None):
        sent.append(json.loads(req.data))
        c = contents.pop(0)
        if isinstance(c, Exception):
            raise c
        return io.BytesIO(json.dumps({"model": "gemma4:e4b", "done_reason": "stop", "prompt_eval_count": 10,
                                      "eval_count": 5, "message": {"content": c}}).encode())
    return urlopen


def call(model="ollama/gemma4:e4b", messages=None):
    return llm.complete_json("시스템", messages or [{"role": "user", "content": "x"}], CrisisOut, model)


def test_ollama_ok_and_request_shape(monkeypatch):
    sent = []
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen([OK], sent))
    img = {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}}
    out = call(messages=[{"role": "user", "content": [img, {"type": "text", "text": "사진"}]}])
    assert out.crisis is True
    body = sent[0]
    assert body["model"] == "gemma4:e4b" and body["format"]["type"] == "object" and body["think"] is False
    assert body["messages"][0] == {"role": "system", "content": "시스템"}
    assert body["messages"][1] == {"role": "user", "content": "사진", "images": ["QUJD"]}
    assert llm.CALLS[-1]["in_tok"] == 10 and llm.CALLS[-1]["status"] == "ok"


def test_ollama_retry_once_then_ok(monkeypatch):
    sent = []
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen(["{깨진", OK], sent))
    assert call().crisis is True and len(sent) == 2


def test_ollama_two_failures_raise(monkeypatch):
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen(["{}", "{}"], []))
    with pytest.raises(llm.LLMError):
        call()


def test_ollama_server_down_is_llm_error(monkeypatch):
    """서버가 꺼져 있으면 LLMError → 위기 판정은 규칙만으로, 화면은 연결 실패 안내 (기존 실패 처리 재사용)."""
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen([urllib.error.URLError("refused")], []))
    with pytest.raises(llm.LLMError, match="Ollama"):
        call()
