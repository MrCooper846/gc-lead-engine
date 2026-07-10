# Odoo Staging Export

The `odoo-staging` exporter writes approved `RunResult.contacts` to a CSV shape intended for a future Odoo `gc_lead_staging` module.

It is a safe integration boundary only. It does not call Odoo APIs, create partners, send emails, update existing records, or clean old contacts.

## CLI

```bash
gc-lead export --run-id <id> --format odoo-staging --output-dir <storage-root>
```

By default the export is written to the stored run directory as `odoo_staging_contacts.csv`. Pass `--destination <dir>` to write it elsewhere.

## Columns

The CSV columns are:

```text
batch_name
source_type
target_workflow
institution_name
institution_website
country
contact_name
contact_job_title
contact_email
contact_phone
source_url
source_text
confidence_score
suggested_action
evidence_type
evidence_title
evidence_url
evidence_text
run_id
institution_id
contact_type
score_reason
```

Default staging values:

- `source_type`: `Fresh Discovery`
- `target_workflow`: `Event Outreach`
- `suggested_action`: `Add Event Prospect`
- `batch_name`: derived from `run_id` and institution name unless provided by a later caller

## Evidence Mapping

One CSV row is written for each approved contact in `RunResult.contacts`. Rejected contacts are not exported.

`source_url` uses `contact.best_source_url`. The strongest evidence item by confidence supplies `evidence_type`, `evidence_title`, `evidence_url`, and `evidence_text`. Because the current evidence model has no separate page title field, `evidence_title` uses the evidence type value. `source_text` combines the evidence snippet and score reason when available.
