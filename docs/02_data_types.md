
---

# `docs/02_data_types.md`

```md
# Data Types

## Rules

The new codebase must not pass loose dictionaries around as domain data.

Use Pydantic models for domain records.

Use LangGraph state only as the graph-level container.

Allowed loose dictionaries:

- config maps
- trace metadata
- JSON export rendering
- LangGraph partial state updates

Everything else should be typed.

## Enums

File: `src/gc_lead_engine/models/enums.py`

```python
from enum import StrEnum

class RunMode(StrEnum):
    SINGLE = "single"
    SEED = "seed"
    REFRESH = "refresh"
    DEEP_PROBE = "deep_probe"

class TargetSource(StrEnum):
    OPENALEX = "openalex"
    CSV = "csv"
    MANUAL = "manual"
    CRM = "crm"

class InstitutionStatus(StrEnum):
    NEW = "new"
    SEEDED_WITH_CONTACTS = "seeded_with_contacts"
    SEEDED_WEAK = "seeded_weak"
    NO_CONTACTS_FOUND = "no_contacts_found"
    REFRESH_DUE = "refresh_due"
    DEEP_PROBE_ACTIVE = "deep_probe_active"
    ARCHIVED = "archived"

class ContactStatus(StrEnum):
    RAW = "raw"
    QUALIFIED = "qualified"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"
    PROMOTED = "promoted"
    REJECTED = "rejected"
    STALE = "stale"
    REPLACED = "replaced"
    DEAD = "dead"

class ContactType(StrEnum):
    INTERNATIONAL_RECRUITMENT = "international_recruitment"
    INTERNATIONAL_ADMISSIONS = "international_admissions"
    GLOBAL_ENGAGEMENT = "global_engagement"
    PARTNERSHIPS = "partnerships"
    SCHOOLS_LIAISON = "schools_liaison"
    REGIONAL_OFFICER = "regional_officer"
    GENERIC_ADMISSIONS = "generic_admissions"
    GENERIC_INTERNATIONAL = "generic_international"
    UNKNOWN = "unknown"

class EvidenceType(StrEnum):
    DIRECT_EMAIL = "direct_email"
    MAILTO = "mailto"
    OBFUSCATED_EMAIL = "obfuscated_email"
    STAFF_PROFILE = "staff_profile"
    DIRECTORY_ENTRY = "directory_entry"
    PDF = "pdf"
    INFERRED_PATTERN = "inferred_pattern"
    GENERIC_CONTACT_PAGE = "generic_contact_page"
    PAGE_TEXT = "page_text"

class FetchMethod(StrEnum):
    HTTP = "http"
    PLAYWRIGHT = "playwright"
    CACHE = "cache"

class FailureType(StrEnum):
    NONE = "none"
    HTTP_ERROR = "http_error"
    TIMEOUT = "timeout"
    EMPTY_CONTENT = "empty_content"
    BLOCKED = "blocked"
    LOW_VALUE_PAGE = "low_value_page"
    NO_CONTACTS_FOUND = "no_contacts_found"
    PARSE_ERROR = "parse_error"
    EXTRACTION_ERROR = "extraction_error"
    UNKNOWN = "unknown"