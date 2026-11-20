from __future__ import annotations

import pytest
from botocore.exceptions import ClientError

from refinery.aws import bedrock
from refinery.dataset_types import registry
from tests.aws.labeling_helpers import StubSession, set_env

CATS = ("billing", "delivery", "other")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    set_env(monkeypatch)
    monkeypatch.setattr(bedrock, "_sleep", lambda s: None)


def _reply(text: str) -> dict:
    return {
        "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
        "stopReason": "end_turn",
        "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
        "metrics": {"latencyMs": 1},
    }


def test_converse_params_and_parse():
    s = StubSession(("bedrock-runtime",))
    st = s.stubbers["bedrock-runtime"]
    st.add_response(
        "converse",
        _reply('{"label": "billing", "confidence": 0.9}'),
        {
            "modelId": "m1",
            "messages": [{"role": "user", "content": [{"text": "P:hello"}]}],
            "inferenceConfig": {"temperature": 0, "maxTokens": 64},
        },
    )
    lab = bedrock.BedrockPreLabeler(s, "m1", max_workers=1)
    out = lab.label(["hello"], CATS, prompt_fn=lambda t: f"P:{t}")
    assert out == [("billing", 0.9)]
    st.assert_no_pending_responses()


def test_default_prompt_and_custom_parse():
    s = StubSession(("bedrock-runtime",))
    s.stubbers["bedrock-runtime"].add_response("converse", _reply("DELIVERY"))
    lab = bedrock.BedrockPreLabeler(s, "m1", max_workers=1)
    out = lab.label(["x"], CATS, parse_fn=lambda t: (t.lower(), 0.5))
    assert out == [("delivery", 0.5)]


def test_retries_throttling_then_succeeds():
    s = StubSession(("bedrock-runtime",))
    st = s.stubbers["bedrock-runtime"]
    st.add_client_error("converse", "ThrottlingException")
    st.add_client_error("converse", "ServiceUnavailableException")
    st.add_response("converse", _reply('{"label": "other", "confidence": 0.4}'))
    lab = bedrock.BedrockPreLabeler(s, "m1", max_workers=1)
    assert lab.label(["x"], CATS) == [("other", 0.4)]
    st.assert_no_pending_responses()


def test_non_retryable_error_raises():
    s = StubSession(("bedrock-runtime",))
    s.stubbers["bedrock-runtime"].add_client_error("converse", "AccessDeniedException")
    lab = bedrock.BedrockPreLabeler(s, "m1", max_workers=1)
    with pytest.raises(ClientError):
        lab.label(["x"], CATS)


def test_gives_up_after_max_attempts():
    s = StubSession(("bedrock-runtime",))
    for _ in range(bedrock.MAX_ATTEMPTS):
        s.stubbers["bedrock-runtime"].add_client_error("converse", "ThrottlingException")
    lab = bedrock.BedrockPreLabeler(s, "m1", max_workers=1)
    with pytest.raises(ClientError):
        lab.label(["x"], CATS)


def test_stub_model_is_deterministic_and_needs_no_session():
    lab = bedrock.BedrockPreLabeler(None, "stub")
    texts = ["I was charged twice on my billing statement", "where is my delivery", "hi there"]
    first = lab.label(texts, CATS)
    assert first == lab.label(texts, CATS)
    assert [v for v, _ in first] == ["billing", "delivery", "other"]
    assert first[2][1] < 0.7 <= first[0][1]


def test_stub_works_with_real_plugin_categories():
    dt = registry.get("support-tickets")
    out = bedrock.StubPreLabeler().label(["please cancel my order"], dt.categories)
    assert out[0][0] in dt.categories
