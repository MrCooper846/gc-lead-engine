from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gc_lead_engine.locales import locale_pack_for_institution
from gc_lead_engine.models import (
    AgentPolicy,
    Contact,
    ContactEvidence,
    EvidenceType,
    FetchedPage,
    Institution,
    LLMExtractionAudit,
)
from gc_lead_engine.tools.contact_extract import normalize_email
from gc_lead_engine.tools.html import normalize_space

PROMPT_VERSION = "llm_contact_extraction_v1"
DEFAULT_BASE_URL = "https://api.openai.com/v1"


@dataclass(frozen=True)
class LLMExtractionResult:
    contacts: list[Contact] = field(default_factory=list)
    audit: LLMExtractionAudit | None = None


def llm_extraction_configured() -> bool:
    return bool(_api_key())


def extract_contacts_with_llm(
    institution: Institution,
    page: FetchedPage,
    policy: AgentPolicy,
) -> LLMExtractionResult:
    page_text = normalize_space(page.text or "")
    source_url = page.final_url or page.url
    model = _model(policy)
    prompt = _build_prompt(institution, source_url, page_text[: policy.llm_max_input_chars])
    input_sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()

    if not policy.allow_llm_extraction:
        return LLMExtractionResult()
    if not _page_is_promising(institution, source_url, page_text):
        return LLMExtractionResult()

    try:
        raw_response = _call_openai_chat(prompt, model=model, timeout=policy.llm_timeout_seconds)
        contacts = _contacts_from_response(
            raw_response,
            institution=institution,
            source_url=source_url,
        )
        return LLMExtractionResult(
            contacts=contacts,
            audit=LLMExtractionAudit(
                source_url=source_url,
                model=model,
                prompt_version=PROMPT_VERSION,
                input_sha256=input_sha,
                prompt=prompt,
                raw_response=raw_response,
                parsed_contacts=len(contacts),
            ),
        )
    except Exception as exc:  # pragma: no cover - exact network errors are environment-specific.
        logging.getLogger(__name__).exception("LLM extraction failed")
        return LLMExtractionResult(
            audit=LLMExtractionAudit(
                source_url=source_url,
                model=model,
                prompt_version=PROMPT_VERSION,
                input_sha256=input_sha,
                prompt=prompt,
                error=str(exc)[:500],
            )
        )


def _call_openai_chat(prompt: str, *, model: str, timeout: float) -> str:
    key = _api_key()
    if not key:
        raise RuntimeError("LLM extraction requested but no API key is configured")

    payload = {
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "Extract university contact leads for Gulf Conferences. "
                    "Return only valid JSON. Prefer named people responsible for "
                    "international partnerships, global engagement, international "
                    "relations, exchange, mobility, or international recruitment. "
                    "Generic mailboxes are useful only when clearly scoped to those functions."
                ),
            },
            {"role": "user", "content": prompt},
        ],
    }
    request = urllib.request.Request(
        f"{_base_url().rstrip('/')}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"LLM API HTTP {exc.code}: {error_body[:300]}") from exc

    parsed = json.loads(body)
    choices = parsed.get("choices") or []
    if choices:
        content = ((choices[0].get("message") or {}).get("content") or "").strip()
        if content:
            return content
    raise RuntimeError("LLM API returned no message content")


def _contacts_from_response(
    raw_response: str,
    *,
    institution: Institution,
    source_url: str,
) -> list[Contact]:
    payload = _load_json_object(raw_response)
    items = payload.get("contacts") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return []

    contacts: list[Contact] = []
    seen: set[str] = set()
    for item in items[:12]:
        if not isinstance(item, dict):
            continue
        email = normalize_email(str(item.get("email") or ""))
        name = _clean_optional_text(item.get("name"), max_length=120)
        role = _clean_optional_text(item.get("role"), max_length=180)
        department = _clean_optional_text(item.get("department"), max_length=160)
        snippet = _clean_optional_text(item.get("evidence"), max_length=320)
        relevance = _clean_optional_text(item.get("relevance"), max_length=220)
        confidence = _confidence(item.get("confidence"), default=0.62 if email else 0.34)
        if not email and not (name and role):
            continue
        key = email or f"{name}|{role}|{source_url}"
        if key.lower() in seen:
            continue
        seen.add(key.lower())
        contacts.append(
            Contact(
                institution_id=institution.id,
                name=name,
                role=role,
                email=email or None,
                department=department,
                confidence=confidence,
                email_source="llm_extracted" if email else "missing",
                candidate_status="llm_contact" if email else "person_without_email",
                cleanup_flags=["llm_extracted", *([] if email else ["missing_email"])],
                notes=[note for note in [relevance] if note],
                evidence=[
                    ContactEvidence(
                        source_url=source_url,
                        evidence_type=EvidenceType.STAFF_PROFILE
                        if name
                        else EvidenceType.PAGE_TEXT,
                        extraction_method="llm_contact_extraction",
                        snippet=snippet,
                        confidence=confidence,
                    )
                ],
            )
        )
    return contacts


def _build_prompt(institution: Institution, source_url: str, page_text: str) -> str:
    return (
        f"Institution: {institution.name}\n"
        f"Country: {institution.country_code or 'unknown'}\n"
        f"Homepage: {institution.homepage_url or 'unknown'}\n"
        f"Page URL: {source_url}\n\n"
        "Extract contact leads from the page text below.\n"
        "Return JSON exactly shaped as:\n"
        '{"contacts":[{"name":null,"role":null,"email":null,"department":null,'
        '"confidence":0.0,"relevance":"","evidence":""}]}\n\n'
        "Rules:\n"
        "- Prefer named people over generic mailboxes when both are present.\n"
        "- Include only contacts relevant to international partnerships, global engagement, "
        "international relations, exchange/mobility, or international recruitment.\n"
        "- Do not invent emails, names, roles, or departments.\n"
        "- If a relevant named person has no email, include them with email null.\n"
        "- Evidence must be a short quote or close paraphrase from the page text.\n\n"
        f"Page text:\n{page_text}"
    )


def _page_is_promising(institution: Institution, source_url: str, text: str) -> bool:
    haystack = f"{source_url} {text}".lower()
    if "@" in haystack or "mailto:" in haystack:
        return True
    locale_pack = locale_pack_for_institution(institution)
    terms = (
        *locale_pack.search_terms,
        *locale_pack.strong_positive_terms,
        "director",
        "head",
        "manager",
        "officer",
        "coordinator",
    )
    return any(re.search(rf"\b{re.escape(term)}\b", haystack) for term in terms)


def _load_json_object(raw_response: str) -> dict[str, Any]:
    text = raw_response.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def _clean_optional_text(value: object, *, max_length: int) -> str | None:
    if value is None:
        return None
    text = normalize_space(str(value))
    if not text or text.lower() in {"none", "null", "n/a", "unknown"}:
        return None
    return text[:max_length]


def _confidence(value: object, *, default: float) -> float:
    try:
        score = float(value)
    except (TypeError, ValueError):
        score = default
    return max(0.0, min(0.85, score))


def _api_key() -> str:
    return _env_value("GC_LEAD_LLM_API_KEY") or _env_value("OPENAI_API_KEY")


def _model(policy: AgentPolicy) -> str:
    return _env_value("GC_LEAD_LLM_MODEL") or _env_value("OPENAI_MODEL") or policy.llm_model


def _base_url() -> str:
    return _env_value("GC_LEAD_LLM_BASE_URL") or _env_value("OPENAI_BASE_URL") or DEFAULT_BASE_URL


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
            if key not in {
                "GC_LEAD_LLM_API_KEY",
                "OPENAI_API_KEY",
                "GC_LEAD_LLM_MODEL",
                "OPENAI_MODEL",
                "GC_LEAD_LLM_BASE_URL",
                "OPENAI_BASE_URL",
            }:
                continue
            values[key] = raw_value.strip().strip("'\"")
        break

    _DOTENV_CACHE = values
    return values
