## One graph, multiple policies

The system should not have three completely separate agents.

It should have:

```text
InstitutionContactGraph(policy)

The policy decides whether the run behaves like:

seed
refresh
deep_probe
single/manual
Core graph
START
  ↓
initialise_run
  ↓
resolve_homepage
  ↓
load_previous_trace
  ↓
discover_candidate_pages
  ↓
rank_page_queue
  ↓
select_next_page
  ↓
fetch_page
  ↓
extract_contacts
  ↓
score_contacts
  ↓
dedupe_contacts
  ↓
route_after_page
      ├── enough_contacts → finalise_success
      ├── more_pages → select_next_page
      ├── needs_enrichment → enrich_contacts → score_contacts
      └── exhausted → finalise_empty_or_deep_probe
  ↓
persist_trace
  ↓
export_result
  ↓
END
Nodes
initialise_run

Inputs:

run_id
institution
policy

Outputs:

initial trace event
empty lists if missing
started_at

Responsibilities:

validate state
initialise run metadata
resolve_homepage

Tool:

homepage.resolve_homepage

Inputs:

Institution

Outputs:

HomepageResolution

Responsibilities:

use provided homepage if valid
normalise URL
optionally discover homepage from source metadata
record confidence/method
load_previous_trace

Tool:

trace.load_previous_trace

Inputs:

institution
policy

Outputs:

trace summary
previously failed URLs
useful URL patterns

Responsibilities:

no-op for seed mode initially
important for refresh/deep_probe
discover_candidate_pages

Tool:

discovery.discover_candidate_pages

Inputs:

institution
homepage
previous trace
policy

Outputs:

list[CandidatePage]

Responsibilities:

generate likely useful pages
include homepage links
include common contact/international/admissions paths
include sitemap results where available
include PDFs if policy allows
rank_page_queue

Tool:

discovery.rank_candidate_pages

Inputs:

candidate pages
previous trace
policy

Outputs:

ordered page queue

Responsibilities:

prioritise international/admissions/partnerships pages
deprioritise irrelevant pages
avoid already-failed pages where appropriate
cap by policy max_pages
select_next_page

Inputs:

page_queue

Outputs:

current_page_candidate
updated page_queue

Responsibilities:

pick next page
avoid repeats
fetch_page

Tools:

http_fetch.fetch_page
playwright_fetch.render_page if needed

Inputs:

current_page_candidate
policy

Outputs:

FetchedPage
PageVisit

Responsibilities:

try HTTP first
use Playwright when static fetch fails or content is empty
compute content hash
record failure type
extract_contacts

Tools:

contact_extract.extract_contacts_regex
contact_extract.extract_contacts_llm
pdf_extract.extract_pdf_text

Inputs:

fetched page
institution
policy

Outputs:

raw contacts

Responsibilities:

extract email/name/role/phone/department
attach evidence to every contact
avoid hallucinated contacts
mark inferred contacts clearly
score_contacts

Tool:

scoring.score_contacts

Inputs:

raw contacts
institution
policy

Outputs:

scored contacts
rejected contacts

Responsibilities:

score based on role relevance
score based on evidence strength
score based on direct email vs inferred email
identify generic vs named contacts
assign ContactType
dedupe_contacts

Tool:

dedupe.dedupe_contacts

Inputs:

scored contacts

Outputs:

approved/scored contacts

Responsibilities:

dedupe by email
dedupe by name+role+source if no email
preserve strongest evidence
preserve source URLs
enrich_contacts

Tool:

enrichment.enrich_contacts

Inputs:

scored contacts
institution
policy

Outputs:

enriched contacts

Responsibilities:

fill missing role/name where possible
infer email only if policy allows
mark inferred emails as needs_review
finalise_success

Inputs:

approved contacts
trace
page visits
failures

Outputs:

RunResult

Responsibilities:

set success true
set needs_deep_probe false
finalise_empty_or_deep_probe

Inputs:

trace
page visits
failures
policy

Outputs:

RunResult
deep probe queue item if needed

Responsibilities:

set success false
decide whether institution should be probed later
persist_trace

Tool:

trace.persist_trace

Inputs:

RunResult

Outputs:

stored trace files

Responsibilities:

write JSONL trace
write page visits
write failures
write deep probe queue item if required
export_result

Tools:

csv_exporter
json_exporter
crm_exporter

Inputs:

RunResult

Outputs:

files

Responsibilities:

write current CLI-compatible outputs
do not push to Odoo yet
Router rules
After fetch
if page.success and page.text not empty:
    extract_contacts
elif page failed and page_queue not empty:
    select_next_page
else:
    finalise_empty_or_deep_probe
After score/dedupe
if approved_contacts >= policy.stop_after_contacts:
    finalise_success
elif enrichment_allowed and contacts_have_gaps:
    enrich_contacts
elif page_queue not empty and page budget remains:
    select_next_page
else:
    finalise_empty_or_deep_probe
Deep probe decision

Send to deep probe if:

no contacts found
only very weak contacts found
fetch failures suggest dynamic UI/directory issue
useful pages found but extraction failed
previous mode was seed/single

Do not deep probe if:

institution homepage is invalid/dead after multiple attempts
institution is irrelevant/closed
policy mode is refresh and CRM contact still exists