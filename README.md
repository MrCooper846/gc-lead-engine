# GC Lead Engine

GC Lead Engine is a Python 3.11+ contact-intelligence system for finding university pages and relevant contacts while preserving evidence, decisions, and execution traces. The current implementation includes a Typer CLI, LangGraph and deterministic runners, locale-aware discovery/extraction/scoring, local JSON/JSONL/CSV storage, checkpointed deep probes, and export-only Odoo staging.

The safety boundary is deliberate: this package does not modify Odoo, create partners, clean CRM data, send email, or promote records without human review.

## Install

Use the repository virtual environment; do not rely on global Python.

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e '.[dev]'
```

For browser-rendered fallback:

```bash
.venv/bin/python -m pip install -e '.[render]'
.venv/bin/playwright install chromium
```

Playwright is optional. HTTP fetching remains available without it, and a missing browser is recorded as a fetch failure rather than silently ignored.

## Configuration

No environment variable is required for deterministic extraction. LLM extraction is enabled only when a key is present. Copy `.env.example` for reference, but note that the application reads process environment variables directly; it does not automatically load `.env`.

- `GC_LEAD_LLM_API_KEY` (fallback: `OPENAI_API_KEY`)
- `GC_LEAD_LLM_MODEL` (fallback: `OPENAI_MODEL`, then the policy default)
- `GC_LEAD_LLM_BASE_URL` (fallback: `OPENAI_BASE_URL`)
- `GC_LEAD_AGENTIC_API_KEY`, `GC_LEAD_AGENTIC_MODEL`, `GC_LEAD_AGENTIC_BASE_URL` for deep-probe planning; each falls back to the corresponding LLM setting

Keep `.env`, credentials, API responses, and local run data out of Git. The ignore rules cover these files and the named experiment batches currently used in this workspace.

## CLI

Use `.venv/bin/gc-lead` (or `.venv/bin/python -m gc_lead_engine`):

```bash
.venv/bin/gc-lead --help
.venv/bin/gc-lead single --name "University of Example" --homepage https://example.edu --output-dir ./work
.venv/bin/gc-lead seed --country GB --limit 10 --concurrency 3 --output-dir ./work
.venv/bin/gc-lead refresh --input institutions.csv --limit 10 --output-dir ./work
.venv/bin/gc-lead deep-probe --limit 10 --output-dir ./work
.venv/bin/gc-lead export --run-id RUN_ID --format odoo-staging --output-dir ./work --destination ./exports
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
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check src tests
.venv/bin/python -m compileall -q src tests
```

GitHub Actions runs Ruff and the full suite on Python 3.11 and 3.12. Network-backed tests and paid LLM calls are not required for the suite. Architecture and current limitations are documented in `docs/current_architecture.md`.
