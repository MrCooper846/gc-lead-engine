from __future__ import annotations

from gc_lead_engine.models import TargetSource
from gc_lead_engine.tools.openalex import institution_from_openalex_record


def test_institution_from_openalex_record() -> None:
    institution = institution_from_openalex_record(
        {
            "id": "https://openalex.org/I123",
            "display_name": "Example University",
            "country_code": "gb",
            "homepage_url": "https://example.ac.uk",
        }
    )

    assert institution.id == "I123"
    assert institution.name == "Example University"
    assert institution.country_code == "GB"
    assert institution.homepage_url == "https://example.ac.uk"
    assert institution.source == TargetSource.OPENALEX
