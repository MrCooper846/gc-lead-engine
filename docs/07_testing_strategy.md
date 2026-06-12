
```md
# Testing Strategy

## Test levels

### 1. Model tests

Ensure Pydantic models:

- reject unknown fields
- enforce confidence bounds
- validate emails
- preserve evidence
- serialise/deserialise cleanly

### 2. Tool tests

Test each tool independently.

Examples:

- URL ranking prefers international/admissions/contact pages
- HTTP fetch handles timeout
- extraction finds mailto links
- scoring promotes relevant roles
- dedupe merges duplicate emails

### 3. Graph tests

Use mocked tools.

Test:

- successful path
- no homepage path
- failed fetch then next page
- no contacts then deep probe
- enough contacts then finalise
- enrichment path

### 4. CLI tests

Test CLI command parsing and output creation.

### 5. Golden behaviour tests

Use a few known institutions from the old FYP runs as reference examples.

Do not require exact identical output.

Require:

- finds at least one useful contact where old system did
- produces evidence
- produces trace
- exports CSV/JSON

## Required test files

```text
tests/test_models.py
tests/test_discovery.py
tests/test_fetch.py
tests/test_extraction.py
tests/test_scoring.py
tests/test_dedupe.py
tests/test_graph_smoke.py
tests/test_graph_routing.py
tests/test_cli.py
Testing rule

No graph node should need real network access in unit tests.

Network tests should be integration tests and marked separately.