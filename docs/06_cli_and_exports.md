# CLI and Exports

## CLI goals

The CLI should support:

- one-off institution runs
- OpenAlex country seed
- refresh runs from stored contacts
- deep probe queue processing

## CLI commands

Use Typer.

```bash
gc-lead single --name "University of Example" --homepage "https://example.ac.uk"

gc-lead seed --country GB --limit 50

gc-lead refresh --input data/institutions_to_refresh.csv

gc-lead deep-probe --limit 20

gc-lead export --run-id <run_id> --format csv
Output formats
JSON result

result.json contains complete RunResult.

CSV contacts

Columns:

run_id
institution_id
institution_name
name
role
email
phone
department
contact_type
confidence
status
source_urls
evidence_types
best_source_url
observed_at
CRM-style export

Keep a simple CRM-friendly CSV:

company_name
website
country
contact_name
job_title
email
phone
lead_source
confidence
source_url
notes

This is enough until Odoo sync exists.

Odoo later

Future Odoo sync should use approved contacts only.

Do not push:

raw contacts
rejected contacts
inferred contacts needing review
low-confidence contacts
debug traces

Store Odoo IDs back on contacts later:

odoo_partner_id
odoo_company_id
synced_at
sync_status