from __future__ import annotations

import csv
from pathlib import Path

from gc_lead_engine.models import Institution, TargetSource


def load_institutions_csv(path: str | Path, limit: int | None = None) -> list[Institution]:
    csv_path = Path(path)
    institutions: list[Institution] = []
    with csv_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for index, row in enumerate(reader, start=1):
            institution = institution_from_csv_row(row, fallback_index=index)
            institutions.append(institution)
            if limit is not None and len(institutions) >= limit:
                break
    return institutions


def institution_from_csv_row(row: dict[str, str], *, fallback_index: int) -> Institution:
    normalized = {
        str(key or "").strip().lower(): str(value or "").strip() for key, value in row.items()
    }
    name = _first(
        normalized, "name", "institution_name", "organisation", "organization", "company_name"
    )
    homepage = _first(normalized, "homepage_url", "homepage", "website", "url")
    institution_id = _first(normalized, "id", "institution_id", "openalex_id") or _slugify(name)
    country = _first(normalized, "country_code", "country")
    openalex_id = _first(normalized, "openalex_id")

    if not name:
        raise ValueError(f"CSV row {fallback_index} is missing an institution name")

    return Institution(
        id=institution_id or f"csv-{fallback_index}",
        name=name,
        country_code=country or None,
        homepage_url=homepage or None,
        openalex_id=openalex_id or None,
        source=TargetSource.CSV,
    )


def _first(row: dict[str, str], *keys: str) -> str:
    for key in keys:
        value = row.get(key, "")
        if value:
            return value
    return ""


def _slugify(value: str) -> str:
    slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in value.strip())
    return "-".join(part for part in slug.split("-") if part)
