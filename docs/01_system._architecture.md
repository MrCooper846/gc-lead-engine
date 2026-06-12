# System Architecture

## High-level architecture

```text
Target sources
  - OpenAlex
  - manual CSV
  - future CRM/Odoo list
        ↓
Flow layer
  - seed flow
  - refresh flow
  - deep probe flow
        ↓
LangGraph contact graph
        ↓
Tools
  - source loading
  - homepage resolution
  - URL discovery
  - HTTP fetching
  - Playwright rendering
  - PDF extraction
  - contact extraction
  - scoring
  - dedupe
  - trace storage
        ↓
Storage
  - local JSONL/SQLite initially
  - Postgres later
        ↓
Exports
  - CSV
  - JSON
  - CRM-style export
  - Odoo later


  Main runtime split

The system has four layers:

1. Flows

Flows decide which institutions to run and under which policy.

Examples:

seed a country
refresh stale contacts
deep probe failed institutions
2. Graph

The graph decides what happens for one institution.

It handles:

node order
retry logic
conditional routing
stopping conditions
trace events
3. Tools

Tools do focused work.

Examples:

fetch page
parse links
extract contacts
score contact
dedupe contacts
4. Storage/export

Storage keeps traces and run state.

Exporters produce CSV/JSON/CRM-friendly outputs.

Dependency direction

Correct dependency direction:

flows → graph → tools → models
flows → storage
graph → storage
exporters → models
cli → flows / graph / exporters

Avoid:

tools importing graph
models importing tools
storage importing CLI
exporters mutating graph state
First version storage

Use local storage first:

runs/
  seed/
  refresh/
  deep_probe/

data/
  institutions.jsonl
  contacts.jsonl
  traces.jsonl
  page_visits.jsonl
  deep_probe_queue.jsonl

Later, replace local storage with Postgres without changing the graph/tool interfaces.