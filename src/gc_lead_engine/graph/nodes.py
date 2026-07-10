from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import re
from datetime import datetime
from inspect import Parameter, signature
from urllib.parse import quote_plus, urlparse, urlunparse
from uuid import uuid4

from gc_lead_engine.graph.events import failure_record, trace_event
from gc_lead_engine.graph.routers import deep_probe_recent_fetches_blocked
from gc_lead_engine.models import (
    AgentPolicy,
    CandidatePage,
    Contact,
    ContactGraphState,
    FailureType,
    FetchedPage,
    Institution,
    PageVisit,
    RunResult,
)
from gc_lead_engine.models.time import utc_now
from gc_lead_engine.tools import (
    dedupe_contacts,
    discover_cms_urls,
    discover_candidate_pages,
    discover_sitemap_urls,
    extract_contacts_from_page,  # noqa: F401 -- retained as a test/integration monkeypatch hook
    extract_contacts_from_page_with_stats,
    extract_contacts_with_llm,
    fetch_page,
    llm_extraction_configured,
    rank_candidate_pages,
    rank_contacts_for_output,
    resolve_homepage,
    run_agentic_probe,
    score_contacts,
    should_run_agentic_probe,
)
from gc_lead_engine.tools.discovery import score_candidate_url
from gc_lead_engine.tools.discovery import deep_probe_excluded_url
from gc_lead_engine.tools.contact_extract import EMAIL_RE, extract_role, normalize_email
from gc_lead_engine.tools.html import extract_links
from gc_lead_engine.tools.url_utils import normalize_url, same_site


def initialise_run(state: ContactGraphState) -> ContactGraphState:
    institution = _require_institution(state)
    policy = state.get("policy") or AgentPolicy()
    run_id = state.get("run_id") or f"run_{uuid4().hex}"
    started_at = state.get("started_at") or utc_now().isoformat()
    return {
        "run_id": run_id,
        "started_at": started_at,
        "institution": institution,
        "policy": policy,
        "candidate_pages": state.get("candidate_pages", []),
        "page_queue": state.get("page_queue", []),
        "pending_page_candidates": state.get("pending_page_candidates", []),
        "fetched_pages": state.get("fetched_pages", []),
        "pages_to_extract": state.get("pages_to_extract", []),
        "raw_contacts": state.get("raw_contacts", []),
        "scored_contacts": state.get("scored_contacts", []),
        "approved_contacts": state.get("approved_contacts", []),
        "rejected_contacts": state.get("rejected_contacts", []),
        "llm_extraction_audits": state.get("llm_extraction_audits", []),
        "agentic_probe_audits": state.get("agentic_probe_audits", []),
        "agentic_probe_attempted": state.get("agentic_probe_attempted", False),
        "agentic_probe_contacts_added": state.get("agentic_probe_contacts_added", False),
        "page_visits": state.get("page_visits", []),
        "failures": state.get("failures", []),
        "trace": [
            *state.get("trace", []),
            trace_event(
                run_id=run_id,
                institution_id=institution.id,
                node_name="initialise_run",
                message="Run initialised.",
                data={"mode": policy.mode.value},
            ),
        ],
        "needs_deep_probe": state.get("needs_deep_probe", False),
    }


def resolve_homepage_node(state: ContactGraphState) -> ContactGraphState:
    # Future async boundary: replace sync urllib resolver with an async HTTP client.
    institution = _require_institution(state)
    run_id = _require_run_id(state)
    policy = _require_policy(state)
    homepage = _call_with_optional_timeout(
        resolve_homepage,
        institution,
        timeout=policy.homepage_timeout_seconds,
    )
    trace = trace_event(
        run_id=run_id,
        institution_id=institution.id,
        node_name="resolve_homepage",
        message="Homepage resolved." if homepage.resolved_url else "Homepage could not be resolved.",
        data={
            "input_url": homepage.input_url,
            "resolved_url": homepage.resolved_url,
            "confidence": homepage.confidence,
            "method": homepage.method,
            "notes": homepage.notes,
            "recovery_attempts": homepage.recovery_attempts,
        },
    )
    failures = []
    if not homepage.resolved_url:
        failures.append(
            failure_record(
                run_id=run_id,
                institution_id=institution.id,
                node_name="resolve_homepage",
                failure_type=FailureType.HTTP_ERROR,
                message="No usable homepage URL.",
                recoverable=False,
            )
        )
    updates: ContactGraphState = {
        "homepage": homepage,
        "trace": [*state.get("trace", []), trace],
        "failures": [*state.get("failures", []), *failures],
    }
    if homepage.resolved_url and homepage.resolved_url != institution.homepage_url:
        updates["institution"] = institution.model_copy(update={"homepage_url": homepage.resolved_url})
    return updates


def load_previous_trace_node(state: ContactGraphState) -> ContactGraphState:
    institution = _require_institution(state)
    policy = _require_policy(state)
    run_id = _require_run_id(state)
    previous_trace = state.get("previous_trace") if policy.use_previous_traces else None
    failed_count = len((previous_trace or {}).get("failed_urls", []))
    message = (
        f"Loaded previous trace summary with {failed_count} failed URLs."
        if previous_trace is not None
        else "Previous trace loading skipped by local scaffold."
    )
    return {
        "trace": [
            *state.get("trace", []),
            trace_event(
                run_id=run_id,
                institution_id=institution.id,
                node_name="load_previous_trace",
                message=message,
                data={"failed_urls": failed_count} if previous_trace is not None else {},
            ),
        ]
    }


def discover_candidate_pages_node(state: ContactGraphState) -> ContactGraphState:
    institution = _require_institution(state)
    policy = _require_policy(state)
    homepage = state.get("homepage")
    run_id = _require_run_id(state)
    homepage_html = _fetch_homepage_html_for_discovery(institution, homepage, policy)
    sitemap_urls = _discover_sitemap_urls_for_discovery(homepage, policy)
    cms_urls = _discover_cms_urls_for_discovery(homepage, policy)
    previous_trace = state.get("previous_trace") if policy.use_previous_traces else None
    pages = (
        _call_with_optional_keywords(
            discover_candidate_pages,
            institution,
            homepage,
            policy,
            previous_trace=previous_trace,
            homepage_html=homepage_html,
            sitemap_urls=sitemap_urls,
            cms_urls=cms_urls,
        )
        if homepage
        else []
    )
    return {
        "candidate_pages": pages,
        "trace": [
            *state.get("trace", []),
            trace_event(
                run_id=run_id,
                institution_id=institution.id,
                node_name="discover_candidate_pages",
                message=f"Discovered {len(pages)} candidate pages.",
                data={"sitemap_urls": len(sitemap_urls), "cms_urls": len(cms_urls)},
            ),
        ],
    }


def rank_page_queue_node(state: ContactGraphState) -> ContactGraphState:
    policy = _require_policy(state)
    pages = rank_candidate_pages(state.get("candidate_pages", []), policy)
    institution = _require_institution(state)
    run_id = _require_run_id(state)
    return {
        "page_queue": pages,
        "pending_page_candidates": [],
        "trace": [
            *state.get("trace", []),
            trace_event(
                run_id=run_id,
                institution_id=institution.id,
                node_name="rank_page_queue",
                message=f"Ranked {len(pages)} candidate pages.",
            ),
        ],
    }


def fetch_pages_node(state: ContactGraphState) -> ContactGraphState:
    # Future async boundary: replace this sync loop with gather + semaphores/domain throttles.
    queue = list(state.get("page_queue", []))
    if not queue:
        return {
            "pending_page_candidates": [],
            "pages_to_extract": [],
            "trace": [
                *state.get("trace", []),
                trace_event(
                    run_id=_require_run_id(state),
                    institution_id=_require_institution(state).id,
                    node_name="fetch_pages",
                    message="No candidate pages available.",
                ),
            ],
        }
    policy = _require_policy(state)
    run_id = _require_run_id(state)
    institution = _require_institution(state)
    batch_size = _page_batch_size(policy, queue)
    batch = queue[:batch_size]
    remaining = queue[batch_size:]
    fetched_pages: list[FetchedPage] = []
    page_visits: list[PageVisit] = []
    failures = list(state.get("failures", []))

    for candidate in batch:
        fetched = _call_with_optional_timeout(
            fetch_page,
            candidate,
            policy,
            timeout=policy.http_timeout_seconds,
        )
        fetched_pages.append(fetched)
        page_visits.append(
            PageVisit(
                institution_id=candidate.institution_id,
                run_id=run_id,
                url=candidate.url,
                status_code=fetched.status_code,
                method=fetched.method,
                useful_score=candidate.score,
                failure_type=fetched.failure_type,
                failure_reason=fetched.failure_reason,
            )
        )
        if not fetched.success:
            failures.append(
                failure_record(
                    run_id=run_id,
                    institution_id=candidate.institution_id,
                    node_name="fetch_pages",
                    failure_type=fetched.failure_type,
                    message=fetched.failure_reason or "Page fetch failed.",
                    url=candidate.url,
                )
            )

    remaining = _extend_queue_with_fetched_links(
        remaining=remaining,
        batch=batch,
        fetched_pages=fetched_pages,
        policy=policy,
        visited_urls={visit.url for visit in state.get("page_visits", [])},
    )
    pages_to_extract = [page for page in fetched_pages if page.success and page.text.strip()]
    return {
        "pending_page_candidates": batch,
        "page_queue": remaining,
        "pages_to_extract": pages_to_extract,
        "fetched_pages": [*state.get("fetched_pages", []), *fetched_pages],
        "page_visits": [*state.get("page_visits", []), *page_visits],
        "failures": failures,
        "trace": [
            *state.get("trace", []),
            trace_event(
                run_id=run_id,
                institution_id=institution.id,
                node_name="fetch_pages",
                message=f"Fetched {len(fetched_pages)} candidate pages.",
                data={
                    "fetched": len(fetched_pages),
                    "extractable": len(pages_to_extract),
                    "remaining": len(remaining),
                },
            ),
        ],
    }


async def afetch_pages_node(state: ContactGraphState) -> ContactGraphState:
    queue = list(state.get("page_queue", []))
    if not queue:
        return {
            "pending_page_candidates": [],
            "pages_to_extract": [],
            "trace": [
                *state.get("trace", []),
                trace_event(
                    run_id=_require_run_id(state),
                    institution_id=_require_institution(state).id,
                    node_name="fetch_pages",
                    message="No candidate pages available.",
                ),
            ],
        }
    policy = _require_policy(state)
    run_id = _require_run_id(state)
    institution = _require_institution(state)
    batch_size = _page_batch_size(policy, queue)
    batch = queue[:batch_size]
    remaining = queue[batch_size:]
    executor = ThreadPoolExecutor(
        max_workers=min(policy.max_concurrent_fetches, len(batch)),
        thread_name_prefix="gc-lead-fetch",
    )
    futures = [
        executor.submit(
            _call_with_optional_timeout,
            fetch_page,
            candidate,
            policy,
            timeout=policy.http_timeout_seconds,
        )
        for candidate in batch
    ]
    try:
        # Polling avoids depending on the event loop's cross-thread wakeup pipe, which can
        # remain asleep during executor shutdown in some embedded/test runners.
        while not all(future.done() for future in futures):
            await asyncio.sleep(0.01)
        fetched_pages = [future.result() for future in futures]
    except asyncio.CancelledError:
        for future in futures:
            future.cancel()
        raise
    finally:
        executor.shutdown(wait=True, cancel_futures=True)
    page_visits: list[PageVisit] = []
    failures = list(state.get("failures", []))
    for candidate, fetched in zip(batch, fetched_pages, strict=False):
        page_visits.append(
            PageVisit(
                institution_id=candidate.institution_id,
                run_id=run_id,
                url=candidate.url,
                status_code=fetched.status_code,
                method=fetched.method,
                useful_score=candidate.score,
                failure_type=fetched.failure_type,
                failure_reason=fetched.failure_reason,
            )
        )
        if not fetched.success:
            failures.append(
                failure_record(
                    run_id=run_id,
                    institution_id=candidate.institution_id,
                    node_name="fetch_pages",
                    failure_type=fetched.failure_type,
                    message=fetched.failure_reason or "Page fetch failed.",
                    url=candidate.url,
                )
            )

    remaining = _extend_queue_with_fetched_links(
        remaining=remaining,
        batch=batch,
        fetched_pages=fetched_pages,
        policy=policy,
        visited_urls={visit.url for visit in state.get("page_visits", [])},
    )
    pages_to_extract = [page for page in fetched_pages if page.success and page.text.strip()]
    return {
        "pending_page_candidates": batch,
        "page_queue": remaining,
        "pages_to_extract": pages_to_extract,
        "fetched_pages": [*state.get("fetched_pages", []), *fetched_pages],
        "page_visits": [*state.get("page_visits", []), *page_visits],
        "failures": failures,
        "trace": [
            *state.get("trace", []),
            trace_event(
                run_id=run_id,
                institution_id=institution.id,
                node_name="fetch_pages",
                message=f"Fetched {len(fetched_pages)} candidate pages.",
                data={
                    "fetched": len(fetched_pages),
                    "extractable": len(pages_to_extract),
                    "remaining": len(remaining),
                    "async": True,
                },
            ),
        ],
    }


def extract_contacts_node(state: ContactGraphState) -> ContactGraphState:
    institution = _require_institution(state)
    policy = _require_policy(state)
    pages = state.get("pages_to_extract", [])
    run_id = _require_run_id(state)
    contacts = []
    llm_audits = []
    person_blocks_found = 0
    named_contacts_created = 0
    named_contacts_with_email = 0
    named_contacts_without_email = 0
    skipped_known_email_pages = 0
    skipped_known_email_contacts = 0
    extraction_method_counts: dict[str, int] = {}
    existing_llm_attempts = len(state.get("llm_extraction_audits", []))
    llm_budget = max(0, policy.llm_max_pages_per_run - existing_llm_attempts)
    llm_enabled = (
        policy.allow_llm_extraction
        and policy.llm_max_pages_per_run > 0
        and llm_extraction_configured()
    )
    for page in pages:
        if _should_skip_known_email_page(state, page):
            skipped_known_email_pages += 1
            continue
        page_contacts, page_stats = extract_contacts_from_page_with_stats(institution, page, policy)
        page_contacts, page_skipped_contacts = _filter_duplicate_known_email_contacts(
            state,
            page_contacts,
            extra_contacts=contacts,
        )
        skipped_known_email_contacts += page_skipped_contacts
        contacts.extend(page_contacts)
        person_blocks_found += page_stats.person_blocks_found
        named_contacts_created += page_stats.named_contacts_created
        named_contacts_with_email += page_stats.named_contacts_with_email
        named_contacts_without_email += page_stats.named_contacts_without_email
        for method, count in page_stats.extraction_method_counts.items():
            extraction_method_counts[method] = extraction_method_counts.get(method, 0) + count
        if llm_enabled and llm_budget > 0:
            llm_result = extract_contacts_with_llm(institution, page, policy)
            llm_contacts, llm_skipped_contacts = _filter_duplicate_known_email_contacts(
                state,
                llm_result.contacts,
                extra_contacts=contacts,
            )
            skipped_known_email_contacts += llm_skipped_contacts
            contacts.extend(llm_contacts)
            if llm_result.audit is not None:
                llm_audits.append(llm_result.audit)
                llm_budget -= 1
    return {
        "raw_contacts": [*state.get("raw_contacts", []), *contacts],
        "llm_extraction_audits": [*state.get("llm_extraction_audits", []), *llm_audits],
        "pages_to_extract": [],
        "trace": [
            *state.get("trace", []),
            trace_event(
                run_id=run_id,
                institution_id=institution.id,
                node_name="extract_contacts",
                message=f"Extracted {len(contacts)} raw contacts from {len(pages)} pages.",
                data={
                    "llm_enabled": llm_enabled,
                    "llm_configured": llm_extraction_configured(),
                    "llm_attempts": len(llm_audits),
                    "llm_contacts": sum(item.parsed_contacts for item in llm_audits),
                    "person_blocks_found": person_blocks_found,
                    "named_contacts_created": named_contacts_created,
                    "named_contacts_with_email": named_contacts_with_email,
                    "named_contacts_without_email": named_contacts_without_email,
                    "skipped_known_email_pages": skipped_known_email_pages,
                    "skipped_known_email_contacts": skipped_known_email_contacts,
                    "extraction_method_counts": extraction_method_counts,
                },
            ),
        ],
    }


def _should_skip_known_email_page(state: ContactGraphState, page: FetchedPage) -> bool:
    page_emails = _emails_in_page(page)
    if not page_emails:
        return False

    known_by_email = _known_contacts_by_email(state)
    if not page_emails.issubset(known_by_email):
        return False

    if _page_mentions_unresolved_named_lead(state, page):
        return False

    return not any(
        _page_can_enrich_known_email_contact(known_by_email[email], page)
        for email in page_emails
    )


def _filter_duplicate_known_email_contacts(
    state: ContactGraphState,
    contacts: list[Contact],
    *,
    extra_contacts: list[Contact] | None = None,
) -> tuple[list[Contact], int]:
    known_by_email = _known_contacts_by_email(state, extra_contacts=extra_contacts)
    kept: list[Contact] = []
    skipped = 0
    for contact in contacts:
        if not contact.email:
            kept.append(contact)
            continue
        known = known_by_email.get(contact.email.lower())
        if known is None or _contact_enriches_known_email_contact(known, contact):
            kept.append(contact)
            continue
        skipped += 1
    return kept, skipped


def _known_contacts_by_email(
    state: ContactGraphState,
    *,
    extra_contacts: list[Contact] | None = None,
) -> dict[str, Contact]:
    known_contacts = dedupe_contacts(
        [
            *state.get("raw_contacts", []),
            *state.get("approved_contacts", []),
            *state.get("rejected_contacts", []),
            *(extra_contacts or []),
        ]
    )
    return {contact.email.lower(): contact for contact in known_contacts if contact.email}


def _contact_enriches_known_email_contact(known: Contact, candidate: Contact) -> bool:
    return any(
        [
            not known.name and bool(candidate.name),
            bool(candidate.name)
            and _is_placeholder_contact_name(known.name)
            and _looks_like_person_name(candidate.name),
            not known.role and bool(candidate.role),
            not known.phone and bool(candidate.phone),
            not known.department and bool(candidate.department),
        ]
    )


def _is_placeholder_contact_name(value: str | None) -> bool:
    if not value:
        return False
    text = value.lower()
    return any(
        term in text
        for term in (
            "admissions",
            "department",
            "enquiries",
            "global",
            "international",
            "office",
            "partnerships",
            "service",
            "team",
            "unit",
        )
    )


def _looks_like_person_name(value: str | None) -> bool:
    if not value:
        return False
    text = str(value).strip()
    if _is_placeholder_contact_name(text):
        return False
    return re.fullmatch(r"[A-Z][a-z]+(?:[-'][A-Z][a-z]+)?(?:\s+[A-Z][a-z]+(?:[-'][A-Z][a-z]+)?){1,3}", text) is not None


def _emails_in_page(page: FetchedPage) -> set[str]:
    text = "\n".join([page.text or "", page.html or ""])
    return {
        email
        for email in (normalize_email(match.group(0)) for match in EMAIL_RE.finditer(text))
        if email
    }


def _page_mentions_unresolved_named_lead(state: ContactGraphState, page: FetchedPage) -> bool:
    text = _normalise_match_text("\n".join([page.text or "", page.html or ""]))
    if not text:
        return False
    contacts = [
        *state.get("raw_contacts", []),
        *state.get("approved_contacts", []),
        *state.get("rejected_contacts", []),
    ]
    return any(
        not contact.email
        and contact.name
        and _normalise_match_text(contact.name) in text
        for contact in contacts
    )


def _page_can_enrich_known_email_contact(contact: Contact, page: FetchedPage) -> bool:
    text = re.sub(r"\s+", " ", "\n".join([page.text or "", page.html or ""])).strip()
    if not text or not contact.email:
        return False
    email = contact.email.lower()
    email_index = text.lower().find(email)
    if email_index < 0:
        return False
    window = text[max(0, email_index - 180) : email_index + len(email) + 180]
    if not contact.name and _email_context_has_matching_name(email, window):
        return True
    return not contact.role and extract_role(window) is not None


def _email_context_has_matching_name(email: str, text: str) -> bool:
    localpart = email.split("@", 1)[0].lower()
    local_tokens = {
        token
        for token in re.split(r"[^a-z]+", localpart)
        if len(token) > 1
    }
    if not local_tokens:
        return False
    searchable = re.sub(re.escape(email), " ", text, flags=re.IGNORECASE)
    for candidate in re.findall(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3}\b", searchable):
        candidate_tokens = {
            token
            for token in re.split(r"[^a-z]+", candidate.lower())
            if len(token) > 1
        }
        if local_tokens.intersection(candidate_tokens):
            return True
    return False


def _normalise_match_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def score_contacts_node(state: ContactGraphState) -> ContactGraphState:
    institution = _require_institution(state)
    policy = _require_policy(state)
    raw_contacts = dedupe_contacts(state.get("raw_contacts", []))
    approved, rejected = score_contacts(institution, raw_contacts, policy)
    run_id = _require_run_id(state)
    probe_pages = _named_lead_probe_pages(state, approved=approved, rejected=rejected)
    agentic_accepted = sum(1 for contact in approved if "agentic_proposed" in contact.cleanup_flags)
    agentic_audits = _agentic_audits_with_accepted_count(state, agentic_accepted)
    trace = [
        *state.get("trace", []),
        trace_event(
            run_id=run_id,
            institution_id=institution.id,
            node_name="score_contacts",
            message=f"Scored contacts: {len(approved)} approved, {len(rejected)} rejected.",
            data={
                "named_lead_probe_pages_added": len(probe_pages),
                "agentic_contacts_accepted": agentic_accepted,
            },
        ),
    ]
    if state.get("agentic_probe_audits"):
        trace.append(
            trace_event(
                run_id=run_id,
                institution_id=institution.id,
                node_name="agentic_probe",
                message="Agentic probe proposals validated.",
                data={"accepted_contacts": agentic_accepted},
            )
        )
    return {
        "scored_contacts": [*approved, *rejected],
        "raw_contacts": raw_contacts,
        "approved_contacts": approved,
        "rejected_contacts": rejected,
        "agentic_probe_audits": agentic_audits,
        "agentic_probe_contacts_added": False,
        "page_queue": rank_candidate_pages([*state.get("page_queue", []), *probe_pages], policy),
        "trace": trace,
    }


def dedupe_contacts_node(state: ContactGraphState) -> ContactGraphState:
    policy = _require_policy(state)
    institution = _require_institution(state)
    ranked_contacts = rank_contacts_for_output(
        institution,
        dedupe_contacts(state.get("approved_contacts", [])),
    )
    contacts_with_email = [contact for contact in ranked_contacts if contact.email]
    contacts_without_email = [contact for contact in ranked_contacts if not contact.email]
    remaining_slots = max(0, policy.stop_after_contacts - len(contacts_with_email))
    contacts = [
        *contacts_with_email[: policy.stop_after_contacts],
        *contacts_without_email[:remaining_slots],
    ]
    run_id = _require_run_id(state)
    return {
        "approved_contacts": contacts,
        "trace": [
            *state.get("trace", []),
            trace_event(
                run_id=run_id,
                institution_id=institution.id,
                node_name="dedupe_contacts",
                message=f"Deduped to {len(contacts)} approved contacts.",
            ),
        ],
    }


def agentic_probe_node(state: ContactGraphState) -> ContactGraphState:
    institution = _require_institution(state)
    policy = _require_policy(state)
    run_id = _require_run_id(state)
    decision = should_run_agentic_probe(state)
    trace = [
        *state.get("trace", []),
        trace_event(
            run_id=run_id,
            institution_id=institution.id,
            node_name="agentic_probe",
            message="Agentic probe requested." if decision.should_run else "Agentic probe skipped.",
            data={"reason": decision.reason},
        ),
    ]
    if not decision.should_run:
        return {
            "agentic_probe_attempted": True,
            "agentic_probe_contacts_added": False,
            "trace": trace,
        }

    result = run_agentic_probe(
        institution,
        state,
        policy,
        trigger_reason=decision.reason,
    )
    candidate_pages = rank_candidate_pages(
        [*state.get("page_queue", []), *result.candidate_pages],
        policy,
    )
    trace.append(
        trace_event(
            run_id=run_id,
            institution_id=institution.id,
            node_name="agentic_probe",
            message=(
                f"Agentic probe proposed {len(result.candidate_pages)} pages "
                f"and {len(result.contacts)} contacts."
            ),
            data={
                "trigger_reason": decision.reason,
                "candidate_pages": len(result.candidate_pages),
                "contacts": len(result.contacts),
                "error": result.audit.error if result.audit else None,
            },
        )
    )
    updates: ContactGraphState = {
        "agentic_probe_attempted": True,
        "agentic_probe_contacts_added": bool(result.contacts),
        "candidate_pages": [*state.get("candidate_pages", []), *result.candidate_pages],
        "page_queue": candidate_pages,
        "raw_contacts": [*state.get("raw_contacts", []), *result.contacts],
        "trace": trace,
    }
    if result.audit is not None:
        updates["agentic_probe_audits"] = [*state.get("agentic_probe_audits", []), result.audit]
    return updates


def finalise_success_node(state: ContactGraphState) -> ContactGraphState:
    return _finalise(
        state,
        success=True,
        needs_deep_probe=_should_deep_probe(state),
        node_name="finalise_success",
    )


def finalise_empty_or_deep_probe_node(state: ContactGraphState) -> ContactGraphState:
    needs_deep_probe = _should_deep_probe(state)
    return _finalise(
        state,
        success=False,
        needs_deep_probe=needs_deep_probe,
        node_name="finalise_empty_or_deep_probe",
    )


def _finalise(
    state: ContactGraphState,
    *,
    success: bool,
    needs_deep_probe: bool,
    node_name: str,
) -> ContactGraphState:
    institution = _require_institution(state)
    policy = _require_policy(state)
    run_id = _require_run_id(state)
    started_at = _parse_started_at(state.get("started_at"))
    trace = [
        *state.get("trace", []),
        trace_event(
            run_id=run_id,
            institution_id=institution.id,
            node_name=node_name,
            message="Run finalised.",
            data={"success": success, "needs_deep_probe": needs_deep_probe},
        ),
    ]
    result = RunResult(
        run_id=run_id,
        mode=policy.mode,
        institution_id=institution.id,
        institution_name=institution.name,
        contacts=state.get("approved_contacts", []),
        rejected_contacts=dedupe_contacts(state.get("rejected_contacts", [])),
        llm_extraction_audits=state.get("llm_extraction_audits", []),
        agentic_probe_audits=state.get("agentic_probe_audits", []),
        page_visits=state.get("page_visits", []),
        failures=state.get("failures", []),
        trace=trace,
        started_at=started_at,
        finished_at=utc_now(),
        success=success,
        needs_deep_probe=needs_deep_probe,
    )
    return {"result": result, "trace": trace, "needs_deep_probe": needs_deep_probe}


def _agentic_audits_with_accepted_count(
    state: ContactGraphState,
    accepted_contacts: int,
):
    audits = list(state.get("agentic_probe_audits", []))
    if not audits:
        return audits
    audits[-1] = audits[-1].model_copy(update={"accepted_contacts": accepted_contacts})
    return audits


def _should_deep_probe(state: ContactGraphState) -> bool:
    policy = _require_policy(state)
    if policy.mode.value == "refresh":
        return False
    if (
        policy.mode.value == "deep_probe"
        and policy.llm_max_pages_per_run > 0
        and len(state.get("llm_extraction_audits", [])) >= policy.llm_max_pages_per_run
    ):
        return False
    approved = state.get("approved_contacts", [])
    contacts_with_email = [contact for contact in approved if contact.email]
    if deep_probe_recent_fetches_blocked(state):
        return False
    if policy.mode.value == "deep_probe" and not state.get("page_queue") and not state.get("pages_to_extract"):
        return False
    if not contacts_with_email:
        return True
    if policy.mode.value == "deep_probe":
        return False
    return _has_named_emailless_leads(state)


def _has_named_emailless_leads(state: ContactGraphState) -> bool:
    contacts = [
        *state.get("approved_contacts", []),
        *state.get("scored_contacts", []),
        *state.get("rejected_contacts", []),
        *state.get("raw_contacts", []),
    ]
    return any(contact.name and contact.role and not contact.email for contact in contacts)


def _named_lead_probe_pages(
    state: ContactGraphState,
    *,
    approved: list[Contact],
    rejected: list[Contact],
) -> list[CandidatePage]:
    policy = _require_policy(state)
    if not policy.allow_llm_extraction or policy.llm_max_pages_per_run <= 0:
        return []
    if policy.mode.value == "deep_probe" and _approved_email_count(approved) >= 4:
        return []
    institution = _require_institution(state)
    homepage = state.get("homepage")
    base_url = (
        homepage.resolved_url
        if homepage and homepage.resolved_url
        else institution.homepage_url
    )
    origin = _site_origin(base_url)
    if not origin:
        return []

    existing_urls = {
        page.url
        for page in [
            *state.get("candidate_pages", []),
            *state.get("page_queue", []),
            *state.get("pending_page_candidates", []),
        ]
    }
    existing_urls.update(visit.url for visit in state.get("page_visits", []))
    seen = set(existing_urls)
    candidates: list[CandidatePage] = []
    lead_limit = 3 if policy.mode.value == "deep_probe" else 12
    urls_per_lead = 1 if policy.mode.value == "deep_probe" else 5
    for contact in _unique_named_emailless_contacts([*approved, *rejected])[:lead_limit]:
        query = _named_lead_query(contact)
        if not query:
            continue
        for url in _onsite_search_urls(origin, query)[:urls_per_lead]:
            if url in seen:
                continue
            seen.add(url)
            candidates.append(
                CandidatePage(
                    institution_id=institution.id,
                    url=url,
                    source="named_lead_probe",
                    score=0.34,
                    reason=f"targeted probe for {contact.name} ({contact.role})",
                    depth=1,
                )
            )
    return candidates


def _approved_email_count(contacts: list[Contact]) -> int:
    return sum(1 for contact in contacts if contact.email)


def _unique_named_emailless_contacts(contacts: list[Contact]) -> list[Contact]:
    seen: set[tuple[str, str]] = set()
    output = []
    for contact in contacts:
        if not _is_probeable_named_emailless_contact(contact):
            continue
        key = (contact.name.lower(), contact.role.lower())
        if key in seen:
            continue
        seen.add(key)
        output.append(contact)
    return output


def _is_probeable_named_emailless_contact(contact: Contact) -> bool:
    if contact.email or not contact.name or not contact.role:
        return False
    if contact.confidence < 0.45:
        return False
    text = _normalise_match_text(f"{contact.name} {contact.role}")
    if any(
        term in text
        for term in (
            "email:",
            "results for",
            "sort filter",
            "where 0 match",
        )
    ):
        return False
    return True


def _named_lead_query(contact: Contact) -> str:
    parts = [
        contact.name,
        contact.role,
        contact.department,
    ]
    return " ".join(part for part in parts if part)


def _onsite_search_urls(origin: str, query: str) -> list[str]:
    encoded = quote_plus(query)
    urls = [
        f"{origin}/search?query={encoded}",
        f"{origin}/search?q={encoded}",
        f"{origin}/staff/search?query={encoded}",
        f"{origin}/people/search?query={encoded}",
        f"{origin}/profiles/search?query={encoded}",
    ]
    return [url for url in (normalize_url(item) for item in urls) if url]


def _site_origin(url: str | None) -> str:
    normalized = normalize_url(url or "")
    if not normalized:
        return ""
    parsed = urlparse(normalized)
    return urlunparse((parsed.scheme, parsed.netloc, "", "", "", ""))


def _require_institution(state: ContactGraphState) -> Institution:
    institution = state.get("institution")
    if institution is None:
        raise ValueError("state must include institution")
    return institution


def _require_policy(state: ContactGraphState) -> AgentPolicy:
    policy = state.get("policy")
    if policy is None:
        raise ValueError("state must include policy")
    return policy


def _require_run_id(state: ContactGraphState) -> str:
    run_id = state.get("run_id")
    if not run_id:
        raise ValueError("state must include run_id")
    return run_id


def _parse_started_at(value: str | None) -> datetime:
    if not value:
        return utc_now()
    return datetime.fromisoformat(value)


def _page_batch_size(policy: AgentPolicy, queue: list[CandidatePage]) -> int:
    return max(1, min(5, policy.max_concurrent_fetches, len(queue)))


def _fetch_homepage_html_for_discovery(
    institution: Institution,
    homepage,
    policy: AgentPolicy,
) -> str | None:
    if not homepage or not homepage.resolved_url or not policy.allow_http:
        return None
    candidate = CandidatePage(
        institution_id=institution.id,
        url=homepage.resolved_url,
        source="homepage",
        reason="homepage link discovery",
    )
    fetched = _call_with_optional_timeout(fetch_page, candidate, policy, timeout=policy.http_timeout_seconds)
    return fetched.html if fetched.success else None


def _discover_sitemap_urls_for_discovery(homepage, policy: AgentPolicy) -> list[str]:
    # Future async boundary: fetch robots/sitemap with async HTTP and per-domain throttling.
    if not homepage or not homepage.resolved_url or not policy.allow_http:
        return []
    return _call_with_optional_timeout(
        discover_sitemap_urls,
        homepage.resolved_url,
        policy,
        timeout=policy.http_timeout_seconds,
    )


def _discover_cms_urls_for_discovery(homepage, policy: AgentPolicy) -> list[str]:
    # Future async boundary: query CMS endpoints with async HTTP and per-domain throttling.
    if not homepage or not homepage.resolved_url or not policy.allow_http:
        return []
    return _call_with_optional_timeout(
        discover_cms_urls,
        homepage.resolved_url,
        policy,
        timeout=policy.http_timeout_seconds,
    )


def _extend_queue_with_fetched_links(
    *,
    remaining: list[CandidatePage],
    batch: list[CandidatePage],
    fetched_pages: list[FetchedPage],
    policy: AgentPolicy,
    visited_urls: set[str] | None = None,
) -> list[CandidatePage]:
    by_url = {page.url: page for page in remaining}
    seen = {page.url for page in [*remaining, *batch]}
    seen.update(visited_urls or set())
    for candidate, fetched in zip(batch, fetched_pages, strict=False):
        if not fetched.html or candidate.depth >= policy.max_depth:
            continue
        base_url = fetched.final_url or fetched.url
        for href, anchor_text in extract_links(fetched.html, base_url):
            normalized = normalize_url(href, base_url=base_url)
            if not normalized or normalized in seen or not same_site(normalized, base_url):
                continue
            if deep_probe_excluded_url(normalized, policy=policy, anchor_text=anchor_text):
                continue
            score = score_candidate_url(normalized, anchor_text=anchor_text)
            if score < 0.22:
                continue
            seen.add(normalized)
            by_url[normalized] = CandidatePage(
                institution_id=candidate.institution_id,
                url=normalized,
                source="page_link",
                score=score,
                reason=f"linked from {base_url}",
                depth=candidate.depth + 1,
            )
    return rank_candidate_pages(list(by_url.values()), policy)


def _call_with_optional_timeout(function, *args, timeout: float):
    return _call_with_optional_keywords(function, *args, timeout=timeout)


def _call_with_optional_keywords(function, *args, **kwargs):
    parameters = signature(function).parameters
    accepts_kwargs = any(
        parameter.kind is Parameter.VAR_KEYWORD for parameter in parameters.values()
    )
    accepted = {
        key: value
        for key, value in kwargs.items()
        if accepts_kwargs or key in parameters
    }
    return function(*args, **accepted)
