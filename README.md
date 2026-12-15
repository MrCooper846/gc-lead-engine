# GC Lead Engine

**Evidence-driven contact intelligence for international education outreach.**

A Python system that discovers relevant university contacts, records the evidence behind each candidate and prepares results for reviewed CRM staging. The project grew out of my [Computer Science final-year project](https://github.com/MrCooper846/fyp) and addresses a practical prospecting problem at Gulf Conferences: researching institutions at scale without treating every web page, extracted email or LLM suggestion as equally trustworthy.

## Why build it?

University websites vary widely in structure, language and the way they publish staff details. Manual research is time-consuming; indiscriminate scraping produces noisy lists; and an unrestricted LLM workflow makes cost, provenance and failure handling harder to reason about.

GC Lead Engine combines structured crawling and extraction with **LangGraph orchestration and bounded LLM assistance**. Its goal is to reduce repetitive research while keeping the decisions inspectable and the downstream CRM handoff controlled.

## Architecture

```mermaid
flowchart TD
    A["Institution input: name, CSV or OpenAlex"] --> B["Execution policy and runner"]
    B --> C["Resolve homepage and load available prior trace"]
    C --> D["Discover and rank candidate pages"]
    D --> E["Fetch bounded page batch"]
    E --> F["Deterministic extraction; optional LLM extraction"]
    F --> G["Score and deduplicate contacts"]
    G --> H{"Routing decision"}
    H -->|"More pages needed"| E
    H -->|"Eligible for agentic probe"| I["Bounded LLM planning and candidate proposals"]
    I -->|"New pages or contacts"| E
    I -->|"Contacts to score"| G
    I -->|"No further work"| J
    H -->|"Stop or exhaust budget"| J["Finalise result"]
    J --> K["Local run artifacts and audit traces"]
    K -->|"Weak seed or single result"| L["Deep-probe queue"]
    L -->|"Claim and rerun with broader policy"| B
    K --> M["Odoo staging CSV"]
    M --> N["Human review before downstream use"]
```

This is a simplified workflow, not an exact call graph. Normal single-institution runs use the compiled LangGraph state graph. Concurrent seeding uses the asynchronous deterministic runner, while deep probes use a checkpoint-enabled deterministic runner. All runners share the workflow nodes and routing logic.

## Engineering decisions worth inspecting

| Decision | Implementation |
| --- | --- |
| Explicit orchestration | [Graph builder](src/gc_lead_engine/graph/builder.py) defines state transitions; [routing](src/gc_lead_engine/graph/routers.py) decides when to fetch again, escalate or stop. |
| Bounded AI assistance | [AgentPolicy](src/gc_lead_engine/models/policy.py) limits pages, depth, concurrency and LLM work. [Agentic probe](src/gc_lead_engine/tools/agentic_probe.py) proposes candidates on eligible runs, rather than acting as an unrestricted autonomous browser. |
| Evidence before handoff | [Workflow nodes](src/gc_lead_engine/graph/nodes.py) score and deduplicate extracted contacts and retain audit data. [Odoo exporter](src/gc_lead_engine/exporters/odoo_staging_exporter.py) writes staging records with evidence and scoring fields. |
| Recovery visibility | [Runners](src/gc_lead_engine/graph/runner.py) and [local storage](src/gc_lead_engine/storage/local_jsonl.py) preserve checkpoints and queue markers for inspection. Automatic checkpoint replay is not implemented. |
| Testable failure handling | [Routing tests](tests/test_graph_routing.py) cover exhausted budgets, blocked fetches and insufficient results; [agentic tests](tests/test_agentic_probe.py) cover escalation and missing credentials. |

**Stack:** Python 3.11+, LangGraph, Pydantic, Typer, HTTPX, Beautiful Soup, optional Playwright, OpenAI-compatible model configuration, pytest and Ruff.

## Reproduce a small example

After installing the development dependencies below, run:

```bash
uv run --locked --extra dev pytest -q tests/test_langgraph_builder.py::test_langgraph_runner_success_path_with_mocked_tools tests/test_agentic_probe.py tests/test_odoo_staging_exporter.py
```

The first test uses a synthetic university and mocked discovery, fetching and extraction; it checks that the real compiled graph returns a contact and finishes on the success node. The other suites exercise the agentic path and staging export. These are existing tests, not a live-site performance benchmark. No real prospect data or paid model calls are needed for these examples.

For a live discovery run, use the CLI below with an institution you are authorised to research. Keep generated contact data and traces local.

## Scope and boundaries

The public implementation is a contact-discovery and export tool, not a full CRM or outreach automation platform. It does not modify Odoo, send emails, create partners or automatically promote records. Storage is local; automatic checkpoint replay, PDF extraction, general enrichment and a search-engine integration are not implemented. The [architecture notes](docs/current_architecture.md) explain current limitations in detail.

## Install

Use [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.13.15
(the version used in CI) and the committed `uv.lock` for reproducible installs.
Python 3.11�3.15 is covered by CI. For local development:

```bash
uv sync --locked --python 3.15 --extra dev
uv run --locked --extra dev gc-lead --help
```

These commands work on Windows, macOS, and Linux without activating the virtual
environment. Existing pip-based installs remain supported with
`python -m pip install -e '.[dev]'`, but resolve dependency versions afresh.

For browser-rendered fallback, retain the render extra on subsequent uv commands:

```bash
uv sync --locked --extra dev --extra render
uv run --locked --extra dev --extra render playwright install chromium
```

Playwright is optional. HTTP fetching remains available without it, and a missing browser is recorded as a fetch failure rather than silently ignored.

## Configuration

No environment variable is required for deterministic extraction. LLM extraction is enabled only when a key is present. Copy `.env.example` for reference. The LLM helpers check process environment variables first, then `.env` files in the working directory and its parents. File values are cached for the process lifetime; restart after editing them.

- `GC_LEAD_LLM_API_KEY` (fallback: `OPENAI_API_KEY`)
- `GC_LEAD_LLM_MODEL` (fallback: `OPENAI_MODEL`, then the policy default)
- `GC_LEAD_LLM_BASE_URL` (fallback: `OPENAI_BASE_URL`)
- `GC_LEAD_AGENTIC_API_KEY`, `GC_LEAD_AGENTIC_MODEL`, `GC_LEAD_AGENTIC_BASE_URL` for deep-probe planning; each falls back to the corresponding LLM setting

Keep `.env`, credentials, API responses, and local run data out of Git. The ignore rules cover these files and the named experiment batches currently used in this workspace.

## CLI

Use `uv run --locked --extra dev gc-lead` (add `--extra render` before `gc-lead` when using Playwright):

```bash
uv run --locked --extra dev gc-lead --help
uv run --locked --extra dev gc-lead single --name "University of Example" --homepage https://example.edu --output-dir ./work
uv run --locked --extra dev gc-lead seed --country GB --limit 10 --concurrency 3 --output-dir ./work
uv run --locked --extra dev gc-lead refresh --input institutions.csv --limit 10 --output-dir ./work
uv run --locked --extra dev gc-lead deep-probe --limit 10 --output-dir ./work
uv run --locked --extra dev gc-lead export --run-id RUN_ID --format odoo-staging --output-dir ./work --destination ./exports
```

Refresh input uses the institution CSV loader; expected fields and aliases are covered by `tests/test_csv_loader.py`. Seed currently loads institutions from OpenAlex. Weak seed/single results enter `.storage/deep_probe_queue.jsonl`; deep probe claims that queue, writes in-progress markers, enables checkpoints, and requeues results that still need deeper work. Refresh uses earlier failures from aggregate traces to avoid repeating known-dead pages.

There is no standalone resume command today. Deep-probe checkpoints are durable diagnostic/recovery material under the run directory, while queue claiming and in-progress markers provide workflow-level restart visibility.

## Locale behavior

The base English pack is always active. Italy (`IT` or `.it`) and South Korea (`KR`/`KOR` or `.kr`) add localized discovery paths, vocabulary, mailbox terms, and scoring context. Locale selection is automatic from institution country code and homepage suffix; there is no CLI locale flag. See `docs/country_localisation.md`.

## Storage and generated artifacts

`--output-dir ROOT` creates:

```text
ROOT/
├── .storage/                  # append-only aggregate indexes and deep-probe queue
│   ├── runs.jsonl
│   ├── contacts.jsonl
│   ├── rejected_contacts.jsonl
│   ├── traces.jsonl
│   ├── page_visits.jsonl
│   ├── failures.jsonl
│   ├── deep_probe_queue.jsonl
│   └── deep_probe_in_progress/
└── runs/YYYY-MM-DD/RUN_ID/
    ├── result.json
    ├── contacts.csv
    ├── rejected_contacts.csv
    ├── crm_contacts.csv
    ├── odoo_staging_contacts.csv
    ├── extraction_diagnostics.csv
    ├── trace.jsonl
    ├── page_visits.jsonl
    ├── failures.jsonl
    └── checkpoints/           # checkpoint-enabled deterministic runs only
```

Per-run directories are the source of truth. `LocalStorage.rebuild_aggregate_indexes()` is explicitly not implemented. Named `deep_probe_sample_*` and `odoo_*` directories are local experiments/exports, not test fixtures, and are ignored without being deleted. Test fixtures are generated in temporary directories or kept directly in tests.

Exports support `csv`, `json`, `crm`, `odoo-staging`, and `extraction-diagnostics`. Odoo staging is a reviewed file handoff only; see `docs/odoo_staging_export.md`.

## Development and verification

```bash
uv run --locked --extra dev pytest -q
uv run --locked --extra dev ruff check src tests
uv run --locked --extra dev ruff format --check src tests
uv run --locked --extra dev python -m compileall -q src tests
```

GitHub Actions runs Ruff lint/format checks and the full suite on Python 3.11�3.15, plus a separate Chromium smoke test against a local fixture. Set `GC_LEAD_TEST_BROWSER=1` to opt into the browser test locally after installing the render extra and Chromium. Network-backed tests and paid LLM calls are not required for the suite. Architecture and current limitations are documented in `docs/current_architecture.md`.

### Dependency maintenance

Ruff is pinned to 0.17.7 and uses its current default rule set. Lint findings are
fixed in the code, including modern `Annotated` CLI options; no blanket rule
suppression is configured. When upgrading Ruff, update both the dependency and
`required-version`, review the rule changes, and run lint and format checks.

Upgrade dependencies deliberately rather than during every CI run:

```bash
uv lock --upgrade
uv sync --locked --extra dev --extra render
uv run --locked --extra dev --extra render pytest -q
uv run --locked --extra dev ruff check src tests
uv run --locked --extra dev ruff format --check src tests
```

Commit `pyproject.toml` and `uv.lock` together when constraints change. Use
`uv lock --upgrade-package NAME` for a targeted update. CI rejects a stale lockfile.
The SDK compatibility test exercises the real OpenAI client with a mock HTTP
transport; it does not use credentials or make paid model calls. Live provider
behavior still requires a separately configured integration run.
