# Mapping Old FYP Features to New Tools

The old FYP repo is a behavioural reference, not a dependency.

Do not import the old repo.

Use it to understand which features need to exist in the new clean implementation.

## Old repo reference points

The old repo README identifies:

- `benchmark_runner.py` as the benchmark entrypoint
- `scripts/serve_dashboard.py` as dashboard serving
- `gc_contacts/` as the core library
- `benchmark_runs/` and `benchmark_contacts/` as saved output concepts
- `logs/` as runtime logging

The old `gc_contacts/core` contains:

- `acquisition.py`
- `cache.py`
- `debug.py`
- `discovery.py`
- `extraction.py`
- `filtering.py`
- `harvest.py`
- `http_client.py`
- `llm.py`
- `models.py`

The old `gc_contacts/agent` contains:

- `contact_classifier.py`
- `controller.py`
- `enrichment.py`
- `models.py`
- `rules.py`

The old `gc_contacts/exporters` contains:

- `benchmark_exporter.py`
- `crm_exporter.py`
- `postgres_exporter.py`

## New tool mapping

| Old feature/file | New tool/module | Role in new system |
|---|---|---|
| `core/acquisition.py` | `tools/homepage.py`, `tools/openalex.py` | Load target institutions and resolve homepage data |
| `core/discovery.py` | `tools/discovery.py` | Discover candidate URLs and rank useful pages |
| `core/http_client.py` | `tools/http_fetch.py` | Static HTTP page fetching |
| old dynamic page behaviour if present | `tools/playwright_fetch.py` | Render JS-heavy pages |
| `core/extraction.py` | `tools/contact_extract.py` | Extract names, roles, emails, phone numbers |
| `core/filtering.py` | `tools/scoring.py` | Filter and score contacts |
| `core/harvest.py` | graph flow + `tools/discovery.py` | Replace broad harvest orchestration with graph nodes |
| `core/llm.py` | `tools/contact_extract.py` + prompts | Optional LLM extraction/planning |
| `core/cache.py` | `storage/local_jsonl.py` initially | Store cached pages/results/traces |
| `core/debug.py` | `tools/trace.py` | Structured trace events and failures |
| `agent/controller.py` | `graph/builder.py`, `graph/runner.py` | Replaced by LangGraph orchestration |
| `agent/contact_classifier.py` | `tools/scoring.py` | Contact relevance classification |
| `agent/enrichment.py` | `tools/enrichment.py` | Fill gaps and infer missing fields carefully |
| `agent/rules.py` | `tools/scoring.py`, `models/policy.py` | Explicit scoring and policy rules |
| `exporters/benchmark_exporter.py` | `exporters/json_exporter.py`, `exporters/csv_exporter.py` | Preserve run/result output |
| `exporters/crm_exporter.py` | `exporters/crm_exporter.py` | Preserve CRM-style output for now |
| `exporters/postgres_exporter.py` | future `storage/postgres.py` | Future trace/contact DB |
| `benchmark_runner.py` | `flows/seed.py` and CLI mode | Seed/run many institutions |
| `recover_nafsa_partial.py` | `storage/recovery.py` later | Recovery should be built into run persistence |
| `failing_fr_unis_mixed.txt` | `DeepProbeQueueItem` storage | Failed institutions become queue items |
| `scripts/serve_dashboard.py` | future dashboard | Not required initially |
| `view_benchmark_contacts.html` | future review UI | Not required initially |

## New tools

### `tools/openalex.py`

Responsibilities:

- fetch institutions by country
- normalise OpenAlex records
- produce `Institution` models

Main functions:

```python
def load_openalex_country(country_code: str, limit: int | None = None) -> list[Institution]:
    ...
tools/homepage.py

Responsibilities:

validate homepage URL
normalise domain
resolve redirects
produce HomepageResolution

Main functions:

def resolve_homepage(institution: Institution) -> HomepageResolution:
    ...
tools/discovery.py

Responsibilities:

extract links from homepage
generate common path guesses
parse sitemap
rank candidate pages
avoid known failed pages

Main functions:

def discover_candidate_pages(
    institution: Institution,
    homepage: HomepageResolution,
    policy: AgentPolicy,
    previous_trace: dict | None = None,
) -> list[CandidatePage]:
    ...

def rank_candidate_pages(
    pages: list[CandidatePage],
    policy: AgentPolicy,
    previous_trace: dict | None = None,
) -> list[CandidatePage]:
    ...
tools/http_fetch.py

Responsibilities:

fetch static webpages
handle timeouts/status codes
extract text/title
compute content hash
produce FetchedPage

Main functions:

def fetch_page(candidate: CandidatePage, policy: AgentPolicy) -> FetchedPage:
    ...
tools/playwright_fetch.py

Responsibilities:

render JS-heavy pages
use only when HTTP fetch fails or content is empty
never submit forms initially
produce FetchedPage

Main functions:

def render_page(candidate: CandidatePage, policy: AgentPolicy) -> FetchedPage:
    ...
tools/pdf_extract.py

Responsibilities:

detect PDF URLs
download PDF safely
extract text
produce FetchedPage or page text payload

Main functions:

def fetch_and_extract_pdf(candidate: CandidatePage, policy: AgentPolicy) -> FetchedPage:
    ...
tools/contact_extract.py

Responsibilities:

regex extraction
mailto extraction
obfuscated email extraction
optional LLM extraction
every contact gets evidence

Main functions:

def extract_contacts_from_page(
    institution: Institution,
    page: FetchedPage,
    policy: AgentPolicy,
) -> list[Contact]:
    ...
tools/scoring.py

Responsibilities:

classify contacts by relevance
assign contact type
score confidence
reject irrelevant contacts

Main functions:

def score_contacts(
    institution: Institution,
    contacts: list[Contact],
    policy: AgentPolicy,
) -> tuple[list[Contact], list[Contact]]:
    ...
tools/dedupe.py

Responsibilities:

merge duplicate contacts
preserve strongest evidence
normalise email/name/role

Main functions:

def dedupe_contacts(contacts: list[Contact]) -> list[Contact]:
    ...
tools/enrichment.py

Responsibilities:

fill missing fields
infer email only when allowed
mark inferred contacts as review-needed

Main functions:

def enrich_contacts(
    institution: Institution,
    contacts: list[Contact],
    policy: AgentPolicy,
) -> list[Contact]:
    ...
tools/trace.py

Responsibilities:

create trace events
persist trace
load previous trace summaries
summarise failed attempts for deep probe

Main functions:

def trace_event(run_id: str, node_name: str, message: str, data: dict | None = None) -> TraceEvent:
    ...

def persist_run_result(result: RunResult) -> None:
    ...

def load_previous_trace_summary(institution_id: str) -> dict | None:
    ...