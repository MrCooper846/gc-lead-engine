"""Exercise the installed SDK's request and response handling without paid calls."""

from __future__ import annotations

import json

import httpx2
import pytest
from openai import OpenAI

from gc_lead_engine.tools import agentic_probe


def test_responses_sdk_structured_output(monkeypatch) -> None:
    requests = []

    def respond(request):
        requests.append(request)
        return httpx2.Response(
            200,
            json={
                "id": "resp_test",
                "object": "response",
                "created_at": 0,
                "model": "test-model",
                "status": "completed",
                "output": [
                    {
                        "id": "msg_test",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "text": '{"should_continue": false}',
                                "annotations": [],
                            }
                        ],
                    }
                ],
            },
        )

    with httpx2.Client(transport=httpx2.MockTransport(respond)) as transport:

        def client_factory(**kwargs):
            return OpenAI(**kwargs, http_client=transport, max_retries=0)

        monkeypatch.setattr(agentic_probe, "OpenAI", client_factory)
        monkeypatch.setattr(agentic_probe, "_api_key", lambda: "test-key")
        monkeypatch.setattr(agentic_probe, "_base_url", lambda: "https://mock.invalid/v1")
        result = agentic_probe._call_openai_responses("test prompt", model="test-model", timeout=5)

    assert json.loads(result) == {"should_continue": False}
    assert len(requests) == 1
    assert str(requests[0].url) == "https://mock.invalid/v1/responses"
    payload = json.loads(requests[0].content)
    assert payload["input"] == "test prompt"
    assert payload["text"]["format"]["schema"] == agentic_probe.RESPONSE_SCHEMA
    assert payload["text"]["format"]["strict"] is True


@pytest.mark.parametrize("url", ["https://example.edu:bad", "https://example.edu:99999"])
def test_invalid_port_is_rejected(url) -> None:
    from gc_lead_engine.tools.url_utils import normalize_url

    assert normalize_url(url) == ""
