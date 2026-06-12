# Storage and Traces

## Principle

Every run must be explainable.

For any contact, we should know:

- source URL
- extraction method
- evidence type
- confidence
- run ID
- date observed

For any failed institution, we should know:

- pages visited
- failure types
- what was already tried
- suggested next strategy

## First version: local storage

Use local JSONL files first.

```text
.storage/
  institutions.jsonl
  contacts.jsonl
  runs.jsonl
  traces.jsonl
  page_visits.jsonl
  failures.jsonl
  deep_probe_queue.jsonl

Each line is a Pydantic model dumped as JSON.

Run output folder

Also write per-run outputs:

runs/
  2026-06-10/
    run_<uuid>/
      result.json
      contacts.csv
      trace.jsonl
      page_visits.jsonl
      failures.jsonl
Future Postgres mapping

Later tables:

institutions
contacts
contact_evidence
runs
trace_events
page_visits
failures
deep_probe_queue
Contact lifecycle
raw
  ↓
qualified
  ↓
approved / needs_review / rejected
  ↓
promoted_to_odoo later
  ↓
active / stale / replaced / dead
Refresh behaviour

Do not automatically delete contacts from Odoo/CRM just because they disappear from a website.

Instead:

mark as not seen
lower confidence if repeated missing
create review task later
preserve contact history
Deep probe memory

For every no-contact institution, store:

failed URLs
dead URLs
low-value URLs
search terms tried
useful path hints
failure summary
next suggested probe

This prevents the agent repeating the same work.