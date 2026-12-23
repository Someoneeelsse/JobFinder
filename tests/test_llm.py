import json

import httpx
import pytest

from app.config import settings
from app.llm import LLMError, LLMUnavailable, OllamaBackend
from pydantic import BaseModel

GOOD = {"score": 81, "verdict": "good", "reasons": "Python and Django match.", "concerns": ""}


class JobVerdict(BaseModel):
    """Any schema works: the backend asks for it and checks the reply against it."""
    score: int
    verdict: str
    reasons: str
    concerns: str = ""


def backend(handler) -> tuple[OllamaBackend, list]:
    seen = []

    def record(request: httpx.Request):
        seen.append(request)
        return handler(request)

    client = httpx.Client(transport=httpx.MockTransport(record))
    return OllamaBackend(model="qwen3:8b", url="http://ollama.test", client=client), seen


def chat_reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"message": {"role": "assistant", "content": content}})


def test_request_asks_for_schema_large_context_and_no_thinking():
    ollama, seen = backend(lambda r: chat_reply(json.dumps(GOOD)))
    verdict = ollama.structured("system text", "job text", JobVerdict)

    assert verdict == JobVerdict(**GOOD)
    body = json.loads(seen[0].content)
    assert seen[0].url == "http://ollama.test/api/chat"
    assert body["model"] == "qwen3:8b"
    assert body["stream"] is False and body["think"] is False
    assert body["format"]["properties"]["score"]["type"] == "integer"
    assert body["options"]["num_ctx"] == settings.ollama_num_ctx
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert ollama.name == "ollama:qwen3:8b"


def test_invalid_json_is_retried_once():
    replies = iter([chat_reply("not json"), chat_reply(json.dumps(GOOD))])
    ollama, seen = backend(lambda r: next(replies))
    assert ollama.structured("s", "u", JobVerdict).score == 81
    assert len(seen) == 2


def test_invalid_json_twice_is_an_error():
    ollama, _ = backend(lambda r: chat_reply('{"score": "high"}'))
    with pytest.raises(LLMError, match="expected format"):
        ollama.structured("s", "u", JobVerdict)


def test_server_not_running():
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    ollama, _ = backend(refuse)
    with pytest.raises(LLMUnavailable, match="isn't running"):
        ollama.structured("s", "u", JobVerdict)
    assert "isn't running" in ollama.check()


def test_missing_model():
    ollama, _ = backend(lambda r: httpx.Response(404, json={"error": "model 'qwen3:8b' not found"}))
    with pytest.raises(LLMUnavailable, match="ollama pull qwen3:8b"):
        ollama.structured("s", "u", JobVerdict)


def test_check_lists_installed_models():
    ollama, _ = backend(lambda r: httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]}))
    assert ollama.check() is None
    other, _ = backend(lambda r: httpx.Response(200, json={"models": [{"name": "llama3.1:8b"}]}))
    assert "ollama pull qwen3:8b" in other.check()
