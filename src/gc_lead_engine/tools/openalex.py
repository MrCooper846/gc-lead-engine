from __future__ import annotations

import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from gc_lead_engine.models import Institution, TargetSource

OPENALEX_INSTITUTIONS_URL = "https://api.openalex.org/institutions"


def institution_from_openalex_record(record: dict) -> Institution:
    openalex_id = str(record.get("id") or "").strip()
    name = str(
        record.get("display_name") or record.get("display_name_alternatives", [""])[0]
    ).strip()
    country_code = str(record.get("country_code") or "").strip() or None
    homepage_url = str(record.get("homepage_url") or "").strip() or None
    institution_id = (
        openalex_id.rsplit("/", 1)[-1] if openalex_id else name.lower().replace(" ", "-")
    )

    return Institution(
        id=institution_id,
        name=name,
        country_code=country_code,
        homepage_url=homepage_url,
        openalex_id=openalex_id or None,
        source=TargetSource.OPENALEX,
    )


def load_openalex_country(
    country_code: str, limit: int | None = None, timeout: float = 30.0
) -> list[Institution]:
    country = country_code.strip().upper()
    if not country:
        raise ValueError("country_code must not be empty")
    per_page = max(1, min(limit or 200, 200))
    params = urlencode(
        {
            "filter": f"country_code:{country},type:education",
            "per-page": per_page,
        }
    )
    request = Request(
        f"{OPENALEX_INSTITUTIONS_URL}?{params}",
        headers={"User-Agent": "gc-lead-engine/0.1"},
    )
    with urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    records = payload.get("results", [])
    institutions = [institution_from_openalex_record(record) for record in records]
    return institutions[:limit] if limit else institutions
