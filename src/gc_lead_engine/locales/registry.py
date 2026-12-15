from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlparse

from gc_lead_engine.models import ContactType, Institution


@dataclass(frozen=True)
class LocalePack:
    code: str
    country_codes: tuple[str, ...] = ()
    domain_suffixes: tuple[str, ...] = ()
    discovery_positive_terms: dict[str, float] = field(default_factory=dict)
    search_terms: tuple[str, ...] = ()
    common_paths: tuple[str, ...] = ()
    high_value_terms: dict[ContactType, tuple[str, ...]] = field(default_factory=dict)
    relevant_mailbox_terms: tuple[str, ...] = ()
    strong_positive_terms: tuple[str, ...] = ()
    weak_positive_terms: tuple[str, ...] = ()
    positive_context_terms: tuple[str, ...] = ()
    hard_negative_localpart_terms: tuple[str, ...] = ()


def locale_pack_for_institution(institution: Institution) -> LocalePack:
    country_code = institution.country_code
    homepage_url = institution.homepage_url
    return _merge_locale_packs([_base_pack(), *_matching_country_packs(country_code, homepage_url)])


def locale_pack_for_country(
    country_code: str | None, homepage_url: str | None = None
) -> LocalePack:
    return _merge_locale_packs([_base_pack(), *_matching_country_packs(country_code, homepage_url)])


def all_locale_pack() -> LocalePack:
    return _merge_locale_packs([_base_pack(), *_country_packs()])


def _matching_country_packs(country_code: str | None, homepage_url: str | None) -> list[LocalePack]:
    normalized_country = (country_code or "").strip().upper()
    hostname = urlparse(homepage_url or "").hostname or ""
    hostname = hostname.lower()
    matches = []
    for pack in _country_packs():
        if normalized_country and normalized_country in pack.country_codes:
            matches.append(pack)
            continue
        if hostname and any(hostname.endswith(suffix) for suffix in pack.domain_suffixes):
            matches.append(pack)
    return matches


def _merge_locale_packs(packs: list[LocalePack]) -> LocalePack:
    discovery_positive_terms: dict[str, float] = {}
    high_value_terms: dict[ContactType, tuple[str, ...]] = {}
    common_paths: list[str] = []
    search_terms: list[str] = []
    relevant_mailbox_terms: list[str] = []
    strong_positive_terms: list[str] = []
    weak_positive_terms: list[str] = []
    positive_context_terms: list[str] = []
    hard_negative_localpart_terms: list[str] = []
    codes = []

    for pack in packs:
        codes.append(pack.code)
        discovery_positive_terms.update(pack.discovery_positive_terms)
        for contact_type, terms in pack.high_value_terms.items():
            high_value_terms[contact_type] = _unique(
                (*high_value_terms.get(contact_type, ()), *terms)
            )
        search_terms.extend(pack.search_terms)
        common_paths.extend(pack.common_paths)
        relevant_mailbox_terms.extend(pack.relevant_mailbox_terms)
        strong_positive_terms.extend(pack.strong_positive_terms)
        weak_positive_terms.extend(pack.weak_positive_terms)
        positive_context_terms.extend(pack.positive_context_terms)
        hard_negative_localpart_terms.extend(pack.hard_negative_localpart_terms)

    return LocalePack(
        code="+".join(codes),
        discovery_positive_terms=discovery_positive_terms,
        search_terms=_unique(search_terms),
        common_paths=_unique(common_paths),
        high_value_terms=high_value_terms,
        relevant_mailbox_terms=_unique(relevant_mailbox_terms),
        strong_positive_terms=_unique(strong_positive_terms),
        weak_positive_terms=_unique(weak_positive_terms),
        positive_context_terms=_unique(positive_context_terms),
        hard_negative_localpart_terms=_unique(hard_negative_localpart_terms),
    )


def _unique(values) -> tuple[str, ...]:
    seen = set()
    output = []
    for value in values:
        if value not in seen:
            seen.add(value)
            output.append(value)
    return tuple(output)


def _base_pack() -> LocalePack:
    from gc_lead_engine.locales.base import BASE_LOCALE

    return BASE_LOCALE


def _country_packs() -> tuple[LocalePack, ...]:
    from gc_lead_engine.locales.italy import ITALY_LOCALE
    from gc_lead_engine.locales.south_korea import SOUTH_KOREA_LOCALE

    return (ITALY_LOCALE, SOUTH_KOREA_LOCALE)
