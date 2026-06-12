# Implementation Plan

## Phase 1 — Create repo skeleton

- Create `gc-lead-engine`
- Add `pyproject.toml`
- Add Typer CLI
- Add Pydantic models
- Add docs folder
- Add test skeleton

Acceptance:

```bash
pytest
gc-lead --help
Phase 2 — Implement typed models

Implement all models in models/.

Acceptance:

all model tests pass
serialisation round trip works
Phase 3 — Implement tools

Implement tools in this order:

openalex.py
homepage.py
discovery.py
http_fetch.py
contact_extract.py
scoring.py
dedupe.py
trace.py
playwright_fetch.py
pdf_extract.py
enrichment.py

Acceptance:

each tool has unit tests
tools return typed models only
Phase 4 — Implement LangGraph

Implement:

graph/nodes.py
graph/routers.py
graph/builder.py
graph/runner.py

Acceptance:

mocked graph smoke tests pass
one real institution can run end-to-end
Phase 5 — Implement CLI and exports

Implement:

cli.py
exporters/csv_exporter.py
exporters/json_exporter.py
exporters/crm_exporter.py

Acceptance:

gc-lead single works
outputs JSON and CSV
trace files written
Phase 6 — Implement seed flow

Implement OpenAlex country runs.

Acceptance:

gc-lead seed --country GB --limit 5 works
successful contacts exported
empty institutions queued for deep probe
Phase 7 — Implement refresh/deep probe scaffolding

Implement simple local queue-based refresh and probe.

Acceptance:

stale institutions can be loaded
failed/no-contact institutions can be retried
previous trace summary is loaded
Phase 8 — Compare with old FYP behaviour

Use old FYP as reference.

Check:

output fields
contact categories
useful URL patterns
failure cases
trace/debug requirements

Do not import old code.

Definition of done
New repo runs independently
Graph-based flow is the only orchestration path
Pydantic models are used throughout
CLI supports single/seed/deep-probe basics
CSV/JSON/CRM-style exports work
Trace output exists for every run
No-contact institutions are not lost; they become queue items