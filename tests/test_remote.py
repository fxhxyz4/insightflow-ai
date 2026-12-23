import json

import pytest

from config.config import CATEGORIES
from src.classify import LLMClassifier
from src.remote import RemoteError, RemoteLLM


class FakeResp:
    def __init__(self, status, body):
        self.status_code, self._body, self.text = status, body, json.dumps(body)

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, answer="science", errors=(), reject_structured=False):
        self.answer, self.errors, self.reject_structured, self.calls = answer, list(errors), reject_structured, []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        if self.errors:
            return FakeResp(self.errors.pop(0), {"error": "x"})
        if self.reject_structured and "structured_outputs" in json:
            return FakeResp(400, {"error": "unknown parameter"})
        return FakeResp(
            200,
            {
                "model": "gemma4-26b",
                "choices": [{"message": {"content": self.answer}}],
                "usage": {"prompt_tokens": 50},
            },
        )


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr("src.remote.time.sleep", lambda s: None)


def remote(session, **kw):
    return RemoteLLM("gemma4", api_key="k", base_url="https://llm.test/v1/", session=session, **kw)


def test_request_shape_and_prediction():
    s = FakeSession()
    llm = remote(s)
    assert LLMClassifier(llm).predict(["a", "b"]) == ["science", "science"]
    call = s.calls[0]
    assert call["url"] == "https://llm.test/v1/chat/completions"
    assert call["headers"]["Authorization"] == "Bearer k"
    assert call["json"]["model"] == "gemma4-26b" and call["json"]["temperature"] == 0
    assert call["json"]["structured_outputs"] == {"choice": CATEGORIES}
    assert llm.model_version == "gemma4-26b" and llm.input_tokens == 100


def test_falls_back_when_structured_output_is_rejected():
    s = FakeSession(answer="**Science**.", reject_structured=True)
    llm = remote(s)
    assert LLMClassifier(llm).predict(["a", "b"]) == ["science", "science"]
    assert llm.constrained is False and len(s.calls) == 3


def test_unknown_answer_is_invalid():
    assert LLMClassifier(remote(FakeSession(answer="sports"))).predict(["a"]) == ["invalid"]


def test_retries_on_502_and_stops_on_401():
    s = FakeSession(errors=[502, 502])
    assert LLMClassifier(remote(s)).predict(["a"]) == ["science"] and len(s.calls) == 3
    s = FakeSession(errors=[401])
    with pytest.raises(RemoteError, match="HTTP 401"):
        remote(s).chat([{"role": "user", "content": "x"}])
    assert len(s.calls) == 1


def test_missing_settings():
    with pytest.raises(RemoteError, match="LLM_API_KEY"):
        RemoteLLM("gemma4")
