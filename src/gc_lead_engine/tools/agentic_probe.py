from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openai import OpenAI

from gc_lead_engine.models import (
    AgenticProbeAudit,
    AgentPolicy,
    CandidatePage,
    Contact,
    ContactEvidence,
    ContactGraphState,
    ContactType,
    EvidenceType,
    FailureType,
    FetchedPage,
    Institution,
)
from gc_lead_engine.tools.contact_extract import normalize_email
from gc_lead_engine.tools.html import normalize_space
from gc_lead_engine.tools.url_utils import normalize_url, same_site

PROMPT_VERSION = "agentic_contact_probe_v1"
DEFAULT_BASE_URL = "https://api.openai.com/v1"


@dataclass(frozen=True)
class AgenticProbeDecision:
    should_run: bool
    reason: str


@dataclass(frozen=True)
class AgenticProbeResult:
    candidate_pages: list[CandidatePage] = field(default_factory=list)
    contacts: list[Contact] = field(default_factory=list)
    audit: AgenticProbeAudit | None = None


RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "should_continue": {"type": "boolean"},
        "failure_mode": {"type": ["string", "null"]},
        "candidate_pages": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "url": {"type": "string"},
                    "reason": {"type": "string"},
                    "expected_relevance": {"type": "number"},
                },
                "required": ["url", "reason", "expected_relevance"],
            },
        },
        "contact_proposals": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "name": {"type": ["string", "null"]},
                    "role": {"type": ["string", "null"]},
                    "email": {"type": ["string", "null"]},
                    "phone": {"type": ["string", "null"]},
                    "department": {"type": ["string", "null"]},
                    "contact_type": {"type": ["string", "null"]},
                    "confidence": {"type": "number"},
                    "source_url": {"type": "string"},
                    "evidence_text": {"type": "string"},
                    "score_reason": {"type": "string"},
                },
                "required": [
                    "name",
                    "role",
                    "email",
                    "phone",
                    "department",
                    "contact_type",
                    "confidence",
                    "source_url",
                    "evidence_text",
                    "score_reason",
                ],
            },
        },
        "email_recovery_targets": {
            "type": "array",
            "items": {"type": "string"},
        },
        "audit_summary": {"type": "string"},
    },
    "required": [
        "should_continue",
        "failure_mode",
        "candidate_pages",
        "contact_proposals",
        "email_recovery_targets",
        "audit_summary",
    ],
}


def agentic_probe_configured() -> bool:
    return bool(_api_key())


def should_run_agentic_probe(state: ContactGraphState) -> AgenticProbeDecision:
    policy = state.get("policy")
    if policy is None:
        return AgenticProbeDecision(False, "missing_policy")
    if not policy.allow_llm_planning:
        return AgenticProbeDecision(False, "llm_planning_disabled")
    if policy.agentic_max_calls_per_run <= 0:
        return AgenticProbeDecision(False, "agentic_budget_disabled")
    if (
        state.get("agentic_probe_attempted")
        or len(state.get("agentic_probe_audits", [])) >= policy.agentic_max_calls_per_run
    ):
        return AgenticProbeDecision(False, "already_attempted")
    if not agentic_probe_configured():
        return AgenticProbeDecision(False, "llm_not_configured")
    fetched_pages = state.get("fetched_pages", [])
    if not fetched_pages:
        return AgenticProbeDecision(False, "no_fetched_pages")
    if _mostly_http_errors(state):
        return AgenticProbeDecision(False, "mostly_http_errors")
    approved = state.get("approved_contacts", [])
    approved_with_email = [contact for contact in approved if contact.email]
    if len(approved_with_email) >= policy.stop_after_contacts:
        return AgenticProbeDecision(False, "enough_approved_email_contacts")
    if _has_named_emailless_contacts(state):
        return AgenticProbeDecision(True, "named_emailless_leads")
    if _has_relevant_rejected_contacts(state):
        return AgenticProbeDecision(True, "relevant_rejected_contacts")
    if _has_blank_generic_contacts(approved):
        return AgenticProbeDecision(True, "blank_generic_contacts")
    if _person_blocks_without_approved_email(state):
        return AgenticProbeDecision(True, "person_blocks_without_approved_email")
    return AgenticProbeDecision(False, "no_useful_evidence")


def run_agentic_probe(
    institution: Institution,
    state: ContactGraphState,
    policy: AgentPolicy,
    *,
    trigger_reason: str,
) -> AgenticProbeResult:
    pages = _candidate_input_pages(state, policy)
    model = _model(policy)
    prompt = _build_prompt(institution, state, pages, trigger_reason, policy)
    input_sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    source_urls = [page.final_url or page.url for page in pages]

    try:
        raw_response = _call_openai_responses(
            prompt, model=model, timeout=policy.llm_timeout_seconds
        )
        payload = _load_json_object(raw_response)
        candidate_pages = _candidate_pages_from_payload(payload, institution, state, policy)
        contacts = _contacts_from_payload(payload, institution, state, policy)
        audit = AgenticProbeAudit(
            source_urls=source_urls,
            model=model,
            prompt_version=PROMPT_VERSION,
            input_sha256=input_sha,
            prompt=prompt,
            raw_response=raw_response,
            trigger_reason=trigger_reason,
            failure_mode=_clean_optional_text(payload.get("failure_mode"), max_length=160),
            proposed_pages=len(candidate_pages),
            proposed_contacts=len(contacts),
        )
        return AgenticProbeResult(candidate_pages=candidate_pages, contacts=contacts, audit=audit)
    except Exception as exc:  # pragma: no cover - concrete API failures vary by environment.
        logging.getLogger(__name__).exception("Agentic probe failed")
        return AgenticProbeResult(
            audit=AgenticProbeAudit(
                source_urls=source_urls,
                model=model,
                prompt_version=PROMPT_VERSION,
                input_sha256=input_sha,
                prompt=prompt,
                error=str(exc)[:500],
                trigger_reason=trigger_reason,
            )
        )


def _call_openai_responses(prompt: str, *, model: str, timeout: float) -> str:
    key = _api_key()
    if not key:
        raise RuntimeError("agentic probe requested but no API key is configured")

    client_kwargs: dict[str, Any] = {"api_key": key, "timeout": timeout}
    base_url = _base_url()
    if base_url and base_url != DEFAULT_BASE_URL:
        client_kwargs["base_url"] = base_url
    client = OpenAI(**client_kwargs)
    response = client.responses.create(
        model=model,
        instructions=(
            "You are a cautious trace reviewer for a university contact discovery engine. "
            "Use only the provided traces and page text. Do not invent people, emails, roles, "
            "or pages. Return JSON matching the requested schema."
        ),
        input=prompt,
        text={
            "format": {
                "type": "json_schema",
                "name": "agentic_contact_probe",
                "schema": RESPONSE_SCHEMA,
                "strict": True,
            }
        },
        temperature=0,
    )
    output_text = getattr(response, "output_text", "")
    if output_text:
        return output_text
    chunks: list[str] = []
    for item in getattr(response, "output", []) or []:
        for content in getattr(item, "content", []) or []:
            text = getattr(content, "text", None)
            if text:
                chunks.append(text)
    if chunks:
        return "\n".join(chunks)
    raise RuntimeError("agentic probe returned no output text")


def _build_prompt(
    institution: Institution,
    state: ContactGraphState,
    pages: list[FetchedPage],
    trigger_reason: str,
    policy: AgentPolicy,
) -> str:
    parts = [
        f"Institution: {institution.name}",
        f"Country: {institution.country_code or 'unknown'}",
        f"Homepage: {institution.homepage_url or 'unknown'}",
        f"Trigger reason: {trigger_reason}",
        "",
        (
            "Goal: decide whether the deterministic run missed useful international recruitment, "
            "global engagement, partnerships, mobility, or international admissions contacts."
        ),
        "",
        (
            "Return JSON with keys: should_continue, failure_mode, candidate_pages, "
            "contact_proposals, email_recovery_targets, audit_summary."
        ),
        "",
        "Rules:",
        "- Propose same-site candidate pages only.",
        "- Propose contacts only when evidence text supports the name, role, email, or relevance.",
        "- If a named person has no email, include email null.",
        "- Do not infer an email from a naming pattern.",
        "- Keep confidence conservative; agentic proposals are rescored later.",
        "",
        _contact_context(state),
        "",
        "Fetched pages:",
    ]
    remaining = policy.agentic_max_input_chars - len("\n".join(parts))
    for index, page in enumerate(pages, start=1):
        if remaining <= 0:
            break
        source_url = page.final_url or page.url
        text = normalize_space(page.text or "")
        snippet = text[: max(0, min(2500, remaining))]
        remaining -= len(snippet)
        parts.append(
            f"\nPage {index}\nURL: {source_url}\nTitle: {page.title or ''}\nText:\n{snippet}"
        )
    return "\n".join(parts)[: policy.agentic_max_input_chars]


def _contact_context(state: ContactGraphState) -> str:
    contacts = [
        *state.get("approved_contacts", []),
        *state.get("rejected_contacts", []),
        *state.get("raw_contacts", []),
    ]
    lines = ["Contact evidence already seen:"]
    for contact in contacts[:24]:
        lines.append(
            "- "
            f"name={contact.name or ''}; role={contact.role or ''}; email={contact.email or ''}; "
            f"type={contact.contact_type.value}; confidence={contact.confidence:.2f}; "
            f"status={contact.status.value}; reason={contact.score_reason or ''}; "
            f"sources={', '.join(contact.source_urls[:2])}"
        )
    if len(lines) == 1:
        lines.append("- none")
    return "\n".join(lines)


def _candidate_input_pages(state: ContactGraphState, policy: AgentPolicy) -> list[FetchedPage]:
    successful = [
        page for page in state.get("fetched_pages", []) if page.success and page.text.strip()
    ]
    return successful[-policy.agentic_max_candidate_pages :]


def _candidate_pages_from_payload(
    payload: dict[str, Any],
    institution: Institution,
    state: ContactGraphState,
    policy: AgentPolicy,
) -> list[CandidatePage]:
    items = payload.get("candidate_pages")
    if not isinstance(items, list):
        return []
    existing_urls = _known_urls(state)
    base_url = _base_url_for_state(institution, state)
    output: list[CandidatePage] = []
    seen: set[str] = set()
    for item in items[: policy.agentic_max_candidate_pages]:
        if not isinstance(item, dict):
            continue
        url = normalize_url(str(item.get("url") or ""), base_url=base_url)
        if not url or url in existing_urls or url in seen or not _same_site_as_base(url, base_url):
            continue
        reason = _clean_optional_text(item.get("reason"), max_length=220)
        score = min(0.75, max(0.2, _float_value(item.get("expected_relevance"), default=0.55)))
        seen.add(url)
        output.append(
            CandidatePage(
                institution_id=institution.id,
                url=url,
                source="agentic_probe",
                score=score,
                reason=reason,
                depth=1,
            )
        )
    return output


def _contacts_from_payload(
    payload: dict[str, Any],
    institution: Institution,
    state: ContactGraphState,
    policy: AgentPolicy,
) -> list[Contact]:
    items = payload.get("contact_proposals")
    if not isinstance(items, list):
        return []
    base_url = _base_url_for_state(institution, state)
    contacts: list[Contact] = []
    seen: set[str] = set()
    for item in items[: policy.agentic_max_contact_proposals]:
        if not isinstance(item, dict):
            continue
        source_url = normalize_url(str(item.get("source_url") or ""), base_url=base_url)
        evidence_text = _clean_optional_text(item.get("evidence_text"), max_length=420)
        if not source_url or not evidence_text or not _same_site_as_base(source_url, base_url):
            continue
        email = normalize_email(str(item.get("email") or ""))
        name = _clean_optional_text(item.get("name"), max_length=120)
        role = _clean_optional_text(item.get("role"), max_length=180)
        if not email and not (name and role):
            continue
        key = (email or f"{name}|{role}|{source_url}").lower()
        if key in seen:
            continue
        seen.add(key)
        confidence = min(
            0.75, max(0.0, _float_value(item.get("confidence"), default=0.55 if email else 0.35))
        )
        score_reason = _clean_optional_text(item.get("score_reason"), max_length=260)
        contact_type = _contact_type(item.get("contact_type"))
        contacts.append(
            Contact(
                institution_id=institution.id,
                name=name,
                role=role,
                email=email or None,
                phone=_clean_optional_text(item.get("phone"), max_length=60),
                department=_clean_optional_text(item.get("department"), max_length=160),
                contact_type=contact_type,
                confidence=confidence,
                score_reason=score_reason,
                email_source="agentic_extracted" if email else "missing",
                candidate_status="agentic_contact" if email else "person_without_email",
                cleanup_flags=["agentic_proposed", *([] if email else ["missing_email"])],
                evidence=[
                    ContactEvidence(
                        source_url=source_url,
                        evidence_type=EvidenceType.STAFF_PROFILE
                        if name
                        else EvidenceType.PAGE_TEXT,
                        extraction_method="agentic_probe",
                        snippet=evidence_text,
                        confidence=confidence,
                    )
                ],
            )
        )
    return contacts


def _load_json_object(raw_response: str) -> dict[str, Any]:
    text = raw_response.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    payload = json.loads(text)
    return payload if isinstance(payload, dict) else {}


def _has_named_emailless_contacts(state: ContactGraphState) -> bool:
    contacts = [
        *state.get("approved_contacts", []),
        *state.get("scored_contacts", []),
        *state.get("rejected_contacts", []),
        *state.get("raw_contacts", []),
    ]
    return any(contact.name and contact.role and not contact.email for contact in contacts)


def _has_relevant_rejected_contacts(state: ContactGraphState) -> bool:
    for contact in state.get("rejected_contacts", []):
        if contact.contact_type != ContactType.UNKNOWN and (
            contact.name or contact.role or contact.email
        ):
            return True
        reason = (contact.score_reason or "").lower()
        if any(
            term in reason
            for term in ["international", "global", "partnership", "mobility", "admission"]
        ):
            return True
    return False


def _has_blank_generic_contacts(contacts: list[Contact]) -> bool:
    with_email = [contact for contact in contacts if contact.email]
    if len(with_email) < 2:
        return False
    blank = [
        contact
        for contact in with_email
        if not contact.name
        and not contact.role
        and contact.contact_type
        in {ContactType.GENERIC_ADMISSIONS, ContactType.GENERIC_INTERNATIONAL, ContactType.UNKNOWN}
    ]
    return len(blank) >= 2 and len(blank) >= len(with_email) / 2


def _person_blocks_without_approved_email(state: ContactGraphState) -> bool:
    if any(contact.email for contact in state.get("approved_contacts", [])):
        return False
    for event in state.get("trace", []):
        if event.node_name != "extract_contacts":
            continue
        try:
            if int(event.data.get("person_blocks_found") or 0) > 0:
                return True
        except (TypeError, ValueError):
            continue
    return False


def _mostly_http_errors(state: ContactGraphState) -> bool:
    visits = state.get("page_visits", [])
    if len(visits) < 3:
        return False
    errors = [
        visit
        for visit in visits
        if visit.failure_type in {FailureType.HTTP_ERROR, FailureType.TIMEOUT, FailureType.BLOCKED}
    ]
    return len(errors) / len(visits) >= 0.8


def _known_urls(state: ContactGraphState) -> set[str]:
    urls = {
        page.url
        for page in [
            *state.get("candidate_pages", []),
            *state.get("page_queue", []),
            *state.get("pending_page_candidates", []),
        ]
    }
    urls.update(page.url for page in state.get("fetched_pages", []))
    urls.update(page.final_url for page in state.get("fetched_pages", []) if page.final_url)
    urls.update(visit.url for visit in state.get("page_visits", []))
    return {url for url in (normalize_url(item) for item in urls) if url}


def _base_url_for_state(institution: Institution, state: ContactGraphState) -> str:
    homepage = state.get("homepage")
    if homepage and homepage.resolved_url:
        return homepage.resolved_url
    return institution.homepage_url


def _same_site_as_base(url: str, base_url: str) -> bool:
    if not base_url:
        return True
    return same_site(url, base_url)


def _contact_type(value: object) -> ContactType:
    text = str(value or "").strip().lower()
    for item in ContactType:
        if item.value == text:
            return item
    return ContactType.UNKNOWN


def _float_value(value: object, *, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clean_optional_text(value: object, *, max_length: int) -> str | None:
    if value is None:
        return None
    text = normalize_space(str(value))
    if not text or text.lower() in {"none", "null", "n/a", "unknown"}:
        return None
    return text[:max_length]


def _api_key() -> str:
    return (
        _env_value("GC_LEAD_AGENTIC_API_KEY")
        or _env_value("GC_LEAD_LLM_API_KEY")
        or _env_value("OPENAI_API_KEY")
    )


def _model(policy: AgentPolicy) -> str:
    return (
        _env_value("GC_LEAD_AGENTIC_MODEL")
        or _env_value("GC_LEAD_LLM_MODEL")
        or _env_value("OPENAI_MODEL")
        or policy.llm_model
    )


def _base_url() -> str:
    return (
        _env_value("GC_LEAD_AGENTIC_BASE_URL")
        or _env_value("GC_LEAD_LLM_BASE_URL")
        or _env_value("OPENAI_BASE_URL")
        or DEFAULT_BASE_URL
    )


def _env_value(name: str) -> str:
    value = os.environ.get(name)
    if value:
        return value
    return _dotenv_values().get(name, "")


_DOTENV_CACHE: dict[str, str] | None = None


def _dotenv_values() -> dict[str, str]:
    global _DOTENV_CACHE
    if _DOTENV_CACHE is not None:
        return _DOTENV_CACHE

    keys = {
        "GC_LEAD_AGENTIC_API_KEY",
        "GC_LEAD_AGENTIC_MODEL",
        "GC_LEAD_AGENTIC_BASE_URL",
        "GC_LEAD_LLM_API_KEY",
        "GC_LEAD_LLM_MODEL",
        "GC_LEAD_LLM_BASE_URL",
        "OPENAI_API_KEY",
        "OPENAI_MODEL",
        "OPENAI_BASE_URL",
    }
    values: dict[str, str] = {}
    for directory in [Path.cwd(), *Path.cwd().parents]:
        path = directory / ".env"
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            item = line.strip()
            if not item or item.startswith("#") or "=" not in item:
                continue
            key, raw_value = item.split("=", 1)
            key = key.strip()
            if key in keys:
                values[key] = raw_value.strip().strip("'\"")
        break

    _DOTENV_CACHE = values
    return values
