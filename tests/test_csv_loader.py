from __future__ import annotations

import pytest

from gc_lead_engine.models import TargetSource
from gc_lead_engine.tools.csv_loader import load_institutions_csv


def test_load_institutions_csv_accepts_common_headers(tmp_path) -> None:
    path = tmp_path / "institutions.csv"
    path.write_text(
        "institution_name,website,country_code\n"
        "Example University,https://example.ac.uk,gb\n",
        encoding="utf-8",
    )

    [institution] = load_institutions_csv(path)

    assert institution.id == "example-university"
    assert institution.name == "Example University"
    assert institution.homepage_url == "https://example.ac.uk"
    assert institution.country_code == "GB"
    assert institution.source == TargetSource.CSV


def test_load_institutions_csv_respects_limit(tmp_path) -> None:
    path = tmp_path / "institutions.csv"
    path.write_text(
        "name,homepage\n"
        "One,https://one.ac.uk\n"
        "Two,https://two.ac.uk\n",
        encoding="utf-8",
    )

    institutions = load_institutions_csv(path, limit=1)

    assert [institution.name for institution in institutions] == ["One"]


def test_load_institutions_csv_requires_name(tmp_path) -> None:
    path = tmp_path / "institutions.csv"
    path.write_text("website\nhttps://example.ac.uk\n", encoding="utf-8")

    with pytest.raises(ValueError, match="missing an institution name"):
        load_institutions_csv(path)
