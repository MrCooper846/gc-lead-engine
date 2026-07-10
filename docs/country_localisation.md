# Country Localisation Packs

Country-specific discovery and scoring hints live in `src/gc_lead_engine/locales/`.

The core graph should not accumulate country-specific URL paths, translated terms, mailbox aliases, or local false-positive patterns. Add those to a locale pack instead, then register the pack in `locales/registry.py`.

## Current Packs

- `base.py`: generic international office, partnerships, admissions, mobility, exchange, and contact terms.
- `italy.py`: Italian university paths and terms such as `rapporti internazionali`, `relazioni internazionali`, `internazionalizzazione`, `mobilita`, `relint`, and Italian structural staff/contact paths.
- `south_korea.py`: Korean university conventions observed during the South Korea batch, including `oia`, `Office of International Affairs`, English/global sub-sites, exchange/study-abroad paths, and relevant mailbox aliases.

## Selection

Locale packs are selected from `Institution.country_code` first. If no country code is present, the registry can infer from the homepage domain suffix, for example `.it` or `.ac.kr`.

The selected country pack is merged with the base pack. Public helper functions that do not receive an institution keep using the combined pack for backwards compatibility.

## Adding A Country

1. Add `src/gc_lead_engine/locales/<country>.py`.
2. Define a `LocalePack` with country codes, domain suffixes, discovery terms, common paths, scoring terms, mailbox aliases, and local hard-negative aliases.
3. Register it in `_country_packs()` in `locales/registry.py`.
4. Add focused tests proving the pack is selected and that generic/base institutions do not inherit its country-specific paths.
