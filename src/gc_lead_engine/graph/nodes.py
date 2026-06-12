from __future__ import annotations

import asyncio
from datetime import datetime
from inspect import Parameter, signature
from uuid import uuid4

from gc_lead_engine.graph.events import failure_record, trace_event
from gc_lead_engine.models import (
    AgentPolicy,
    CandidatePage,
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
    extract_contacts_from_page,
    extract_contacts_from_page_with_stats,
    extract_contacts_with_llm,
    fetch_page,
    llm_extraction_configured,
    rank_candidate_pages,
    rank_contacts_for_output,
    resolve_homepage,
    score_contacts,
)
from gc_lead_engine.tools.discovery import score_candidate_url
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
        data={"resolved_url": homepage.resolved_url, "confidence": homepage.confidence},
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
    return {"homepage": homepage, "trace": [*state.get("trace", []), trace], "failures": [*state.get("failures", []), *failures]}


def load_previous_trace_node(state: ContactGraphState) -> ContactGraphState:
    institution = _require_institution(state)
    run_id = _require_run_id(state)
    return {
        "trace": [
            *state.get("trace", []),
            trace_event(
                run_id=run_id,
                institution_id=institution.id,
                node_name="load_previous_trace",
                message="Previous trace loading skipped by local scaffold.",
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
    pages = (
        _call_with_optional_keywords(
            discover_candidate_pages,
            institution,
            homepage,
            policy,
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
    semaphore = asyncio.Semaphore(policy.max_concurrent_fetches)

    async def fetch_one(candidate: CandidatePage) -> FetchedPage:
        async with semaphore:
            return await asyncio.to_thread(
                _call_with_optional_timeout,
                fetch_page,
                candidate,
                policy,
                timeout=policy.http_timeout_seconds,
            )

    fetched_pages = list(await asyncio.gather(*(fetch_one(candidate) for candidate in batch)))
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
    extraction_method_counts: dict[str, int] = {}
    existing_llm_attempts = len(state.get("llm_extraction_audits", []))
    llm_budget = max(0, policy.llm_max_pages_per_run - existing_llm_attempts)
    llm_enabled = (
        policy.allow_llm_extraction
        and policy.llm_max_pages_per_run > 0
        and llm_extraction_configured()
    )
    for page in pages:
        page_contacts, page_stats = extract_contacts_from_page_with_stats(institution, page, policy)
        contacts.extend(page_contacts)
        person_blocks_found += page_stats.person_blocks_found
        named_contacts_created += page_stats.named_contacts_created
        named_contacts_with_email += page_stats.named_contacts_with_email
        named_contacts_without_email += page_stats.named_contacts_without_email
        for method, count in page_stats.extraction_method_counts.items():
            extraction_method_counts[method] = extraction_method_counts.get(method, 0) + count
        if llm_enabled and llm_budget > 0:
            llm_result = extract_contacts_with_llm(institution, page, policy)
            contacts.extend(llm_result.contacts)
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
                    "extraction_method_counts": extraction_method_counts,
                },
            ),
        ],
    }


def score_contacts_node(state: ContactGraphState) -> ContactGraphState:
    institution = _require_institution(state)
    policy = _require_policy(state)
    approved, rejected = score_contacts(institution, state.get("raw_contacts", []), policy)
    run_id = _require_run_id(state)
    return {
        "scored_contacts": [*approved, *rejected],
        "approved_contacts": approved,
        "rejected_contacts": rejected,
        "trace": [
            *state.get("trace", []),
            trace_event(
                run_id=run_id,
                institution_id=institution.id,
                node_name="score_contacts",
                message=f"Scored contacts: {len(approved)} approved, {len(rejected)} rejected.",
            ),
        ],
    }


def dedupe_contacts_node(state: ContactGraphState) -> ContactGraphState:
    policy = _require_policy(state)
    institution = _require_institution(state)
    contacts = rank_contacts_for_output(
        institution,
        dedupe_contacts(state.get("approved_contacts", [])),
    )[: policy.stop_after_contacts]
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


def finalise_success_node(state: ContactGraphState) -> ContactGraphState:
    return _finalise(state, success=True, needs_deep_probe=False, node_name="finalise_success")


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
        page_visits=state.get("page_visits", []),
        failures=state.get("failures", []),
        trace=trace,
        started_at=started_at,
        finished_at=utc_now(),
        success=success,
        needs_deep_probe=needs_deep_probe,
    )
    return {"result": result, "trace": trace, "needs_deep_probe": needs_deep_probe}


def _should_deep_probe(state: ContactGraphState) -> bool:
    policy = _require_policy(state)
    if policy.mode.value == "refresh":
        return False
    return not state.get("approved_contacts")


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
) -> list[CandidatePage]:
    by_url = {page.url: page for page in remaining}
    seen = {page.url for page in [*remaining, *batch]}
    for candidate, fetched in zip(batch, fetched_pages, strict=False):
        if not fetched.html or candidate.depth >= policy.max_depth:
            continue
        base_url = fetched.final_url or fetched.url
        for href, anchor_text in extract_links(fetched.html, base_url):
            normalized = normalize_url(href, base_url=base_url)
            if not normalized or normalized in seen or not same_site(normalized, base_url):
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
