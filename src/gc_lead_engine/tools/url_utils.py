from __future__ import annotations

from urllib.parse import urljoin, urlparse, urlunparse


def normalize_url(url: str, *, base_url: str | None = None) -> str:
    value = str(url or "").strip()
    if not value:
        return ""
    if base_url:
        value = urljoin(base_url, value)
    parsed = urlparse(value if "://" in value else f"https://{value}")
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    if "@" in parsed.netloc:
        return ""
    try:
        _ = parsed.port  # Access validates malformed or out-of-range ports.
    except ValueError:
        return ""
    path = parsed.path or ""
    if path == "/":
        path = ""
    else:
        path = path.rstrip("/")
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            "",
            parsed.query,
            "",
        )
    )


def site_root(url: str) -> str:
    host = urlparse(normalize_url(url)).netloc.lower()
    parts = [part for part in host.split(".") if part and part != "www"]
    if len(parts) <= 2:
        return ".".join(parts)
    if len(parts[-1]) == 2 and parts[-2] in {"ac", "co", "gov", "org", "edu"}:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def same_site(url: str, base_url: str) -> bool:
    return bool(site_root(url) and site_root(url) == site_root(base_url))
