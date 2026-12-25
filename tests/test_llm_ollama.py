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


def test_long_talk_leaves_room_for_the_answer(monkeypatch):
    """대화가 길어져 글 길이를 다 채우면 Gemma가 답을 쓰다 끊김: 오래된 말부터 덜고, 방금 한 말은 늘 보냄."""
    sent = []
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen([OK, OK, OK], sent))
    talk = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"{i}번째 " + "가" * 95} for i in range(301)]
    call(messages=talk)
    call(messages=[{"role": "user", "content": "나" * 20000 + "끝말"}])
    call(messages=talk[:9])
    long, one, short = ([m["content"] for m in b["messages"][1:]] for b in sent)
    assert sent[0]["options"]["num_ctx"] == 8192 and sent[0]["messages"][0]["content"] == "시스템"
    assert 5000 < sum(map(len, long)) <= 10000 and long == [m["content"] for m in talk][-len(long):]
    assert len(one[0]) <= 10000 and one[0].endswith("끝말") and len(short) == 9


def test_letters_nobody_can_read_are_dropped(monkeypatch):
    """Gemma가 "드럼" 자리에 힌디 글자를 낸 적이 있음 (2026-12-25). 사용자가 그 글자를 쓴 대화면 그대로 둠."""
    odd = json.dumps({"kind": "none", "evidence": "부원들에게 \u0921\u094d\u0930\u092e 연습 시간 묻기, 漢字와 café는 그대로", "crisis": False}, ensure_ascii=False)
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen([odd, odd], []))
    assert call().evidence == "부원들에게 연습 시간 묻기, 漢字와 café는 그대로"
    assert "\u0921" in call(messages=[{"role": "user", "content": "힌디어 \u0928 글자 읽는 법 알려 줘"}]).evidence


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


def test_last_words_reach_the_model_however_long_the_prompt_is():
    for n in (9990, 10020, 20000):
        assert llm._ollama_messages("가" * n, [{"role": "user", "content": "나" * 50}])[-1]["content"] == "나" * 50
