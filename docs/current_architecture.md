# Current Architecture and System Boundaries

This document describes the implemented system as of the stabilization baseline. Older numbered documents retain useful design history, but references to future tools in them are not proof of current capability.

## Runtime pipeline

The CLI constructs an `Institution` and an `AgentPolicy`, then invokes a workflow in `flows/`. Single runs normally use the compiled LangGraph. Concurrent seed uses the async deterministic runner. Deep probe uses the deterministic runner with checkpointing enabled. Nodes resolve the homepage, discover and rank candidate pages, fetch bounded batches, extract contacts, score, deduplicate, optionally perform a bounded agentic probe, and finalize a `RunResult`.

HTTP is the primary fetch mechanism. Playwright is an optional fallback for blocked/empty cases. Deterministic HTML extraction runs first; configured LLM extraction can add audited proposals on promising pages. The system keeps source URLs, evidence, scoring reasons, page visits, failures, traces, and LLM audit data.

## Workflows

- `single`: one supplied name/homepage, default policy, then local persistence.
- `seed`: OpenAlex country loading followed by sequential or bounded-concurrent institution runs. Weak results are appended to the deep-probe queue.
- `refresh`: CSV-loaded institutions with a smaller policy and previous failed-URL traces.
- `deep-probe`: atomically claims queued items, writes an in-progress marker, uses the broader policy and per-node checkpoints, persists results, and clears the marker after completion.
- `export`: loads a stored `RunResult` and writes CSV, JSON, CRM CSV, Odoo staging CSV, or extraction diagnostics.

Checkpoint files record state after each deterministic node. They are not currently consumed by a resume command. Queue files and in-progress markers make interrupted deep-probe work inspectable, but automatic checkpoint replay is not implemented.

## Locales

The base locale is merged with matching country packs. Italy and South Korea are implemented. Matching uses `Institution.country_code` and homepage domain suffix. Locale data influences candidate discovery, common paths, extraction context, relevant mailbox detection, and scoring; it does not translate arbitrary pages.

## Persistence

`LocalStorage` writes complete per-run artifacts under `runs/YYYY-MM-DD/<run_id>/` and optional aggregate JSONL indexes under `.storage/`. The per-run `result.json` and adjacent artifacts are canonical. Aggregate writes are protected by process-local locks. Storage is local filesystem only; there is no Postgres adapter.

## Odoo boundary

The only implemented Odoo-related capability is `odoo-staging` CSV generation. There are no Odoo credentials, API clients, direct imports, partner mutation, cleanup, promotion, or email actions in this repository. A human or separately governed staging process must review evidence before importing anything.

## Known incomplete or absent areas

- `LocalStorage.rebuild_aggregate_indexes()` raises `NotImplementedError`.
- PDF URLs may be discovered/scored, but PDF download/text extraction is not implemented.
- `AgentPolicy.allow_search_engine` exists and deep-probe enables it, but there is no search-engine client/integration.
- Postgres storage is not implemented.
- There is no separate enrichment stage; deterministic/LLM extraction may fill fields from page evidence, but general enrichment is absent.
- There is no review dashboard.
- Direct Odoo imports are intentionally absent.
- Checkpoint replay/resume is not implemented as a command.

## Operational safety

Default runs may access institution websites and OpenAlex. LLM and agentic calls require explicit environment configuration and are bounded by policy. Generated runs can contain personal contact data, fetched page content, model prompts/responses, and research traces; keep them in access-controlled local storage and outside Git. Human review remains required for inferred email addresses and downstream use.
