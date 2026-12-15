from __future__ import annotations

from gc_lead_engine.locales import locale_pack_for_institution
from gc_lead_engine.models import ContactType, Institution


def test_italy_locale_pack_is_selected_by_country_code() -> None:
    pack = locale_pack_for_institution(
        Institution(
            id="inst-1", name="Example", country_code="IT", homepage_url="https://example.edu"
        )
    )

    assert "/ateneo/rapporti-internazionali" in pack.common_paths
    assert "relint" in pack.relevant_mailbox_terms
    assert "relazioni internazionali" in pack.high_value_terms[ContactType.PARTNERSHIPS]


def test_korea_locale_pack_is_selected_by_homepage_domain() -> None:
    pack = locale_pack_for_institution(
        Institution(id="inst-1", name="Example", homepage_url="https://example.ac.kr")
    )

    assert "/oia" in pack.common_paths
    assert "oia" in pack.relevant_mailbox_terms
    assert "office of international affairs" in pack.high_value_terms[ContactType.GLOBAL_ENGAGEMENT]


def test_base_locale_does_not_include_country_specific_paths() -> None:
    pack = locale_pack_for_institution(
        Institution(
            id="inst-1", name="Example", country_code="GB", homepage_url="https://example.ac.uk"
        )
    )

    assert "/international" in pack.common_paths
    assert "/oia" not in pack.common_paths
    assert "/ateneo/rapporti-internazionali" not in pack.common_paths
