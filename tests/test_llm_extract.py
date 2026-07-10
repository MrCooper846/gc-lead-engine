from __future__ import annotations

import json

from gc_lead_engine.graph import nodes
from gc_lead_engine.models import AgentPolicy, FetchedPage, Institution
from gc_lead_engine.tools import llm_extract


def _ignore_repo_dotenv(monkeypatch) -> None:
    monkeypatch.setattr(llm_extract, "_DOTENV_CACHE", {})


def test_llm_extraction_is_inert_without_api_key(monkeypatch) -> None:
    _ignore_repo_dotenv(monkeypatch)
    monkeypatch.delenv("GC_LEAD_LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy(allow_llm_extraction=True),
            "pages_to_extract": [
                FetchedPage(
                    institution_id="inst-1",
                    url="https://example.ac.uk/global",
                    final_url="https://example.ac.uk/global",
                    success=True,
                    text="Dr Jane Smith, Director of Global Partnerships",
                )
            ],
        }
    )

    state.update(nodes.extract_contacts_node(state))

    assert state["raw_contacts"] == []
    assert state["llm_extraction_audits"] == []
    assert state["trace"][-1].data["llm_enabled"] is False
    assert state["trace"][-1].data["llm_configured"] is False


def test_llm_extraction_parses_named_contacts_and_audits(monkeypatch) -> None:
    _ignore_repo_dotenv(monkeypatch)
    monkeypatch.setenv("GC_LEAD_LLM_API_KEY", "test-key")
    monkeypatch.delenv("GC_LEAD_LLM_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.setattr(
        llm_extract,
        "_call_openai_chat",
        lambda prompt, *, model, timeout: json.dumps(
            {
                "contacts": [
                    {
                        "name": "Dr Jane Smith",
                        "role": "Director of Global Partnerships",
                        "email": "Jane.Smith@Example.ac.uk",
                        "department": "Global Engagement",
                        "confidence": 0.77,
                        "relevance": "Leads global partnerships.",
                        "evidence": "Dr Jane Smith, Director of Global Partnerships",
                    }
                ]
            }
        ),
    )
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/global",
        final_url="https://example.ac.uk/global",
        success=True,
        text="Dr Jane Smith, Director of Global Partnerships. Email Jane.Smith@Example.ac.uk",
    )

    result = llm_extract.extract_contacts_with_llm(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        page,
        AgentPolicy(llm_model="test-model"),
    )

    assert result.audit is not None
    assert result.audit.model == "test-model"
    assert result.audit.parsed_contacts == 1
    assert result.audit.raw_response
    assert result.audit.prompt
    assert result.contacts[0].name == "Dr Jane Smith"
    assert result.contacts[0].email == "jane.smith@example.ac.uk"
    assert result.contacts[0].cleanup_flags == ["llm_extracted"]


def test_extract_node_persists_llm_audit(monkeypatch) -> None:
    monkeypatch.setattr(nodes, "llm_extraction_configured", lambda: True)
    monkeypatch.setattr(
        nodes,
        "extract_contacts_with_llm",
        lambda institution, page, policy: llm_extract.LLMExtractionResult(
            contacts=[],
            audit=llm_extract.LLMExtractionAudit(
                source_url=page.url,
                model="test-model",
                prompt_version="test",
                input_sha256="abc",
                prompt="prompt",
                raw_response='{"contacts":[]}',
                parsed_contacts=0,
            ),
        ),
    )
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy(llm_model="test-model"),
            "pages_to_extract": [
                FetchedPage(
                    institution_id="inst-1",
                    url="https://example.ac.uk/global",
                    success=True,
                    text="Director of Global Partnerships",
                )
            ],
        }
    )

    state.update(nodes.extract_contacts_node(state))
    state.update(nodes.finalise_empty_or_deep_probe_node(state))

    assert len(state["result"].llm_extraction_audits) == 1
    assert state["trace"][-2].data["llm_attempts"] == 1
