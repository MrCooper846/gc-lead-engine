from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
from urllib.parse import unquote, urlparse

from gc_lead_engine.models import (
    AgentPolicy,
    Contact,
    ContactEvidence,
    EvidenceType,
    FetchedPage,
    Institution,
    PersonBlock,
)
from gc_lead_engine.tools.html import extract_links, normalize_space
from gc_lead_engine.tools.url_utils import normalize_url

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
OBFUSCATED_EMAIL_RE = re.compile(
    r"""
    \b
    (?P<local>[A-Za-z0-9._%+-]+)
    \s*(?:\[\s*at\s*\]|\(\s*at\s*\)|\s+at\s+)\s*
    (?P<domain>[A-Za-z0-9.-]+)
    (?P<tlds>
        (?:
            \s*(?:\[\s*dot\s*\]|\(\s*dot\s*\)|\s+dot\s+)\s*
            [A-Za-z0-9-]+
        )+
    )
    \b
    """,
    re.IGNORECASE | re.VERBOSE,
)
PHONE_RE = re.compile(r"(?:\+?\d[\d\s().-]{7,}\d)")
GENERIC_LOCALPART_RE = re.compile(
    r"^(info|contact|enquiries|enquiry|hello|support|admissions|international|office|study)$",
    re.IGNORECASE,
)
ROLE_HINT_RE = re.compile(
    r"(international|global|partnership|partnerships|admissions|recruitment|mobility|exchange|"
    r"chancellor|director|head|manager|officer|coordinator|relations|engagement)",
    re.IGNORECASE,
)
ROLE_TITLE_RE = re.compile(
    r"\b("
    r"adviser|advisor|assistant|coordinator|counsellor|counselor|dean|director|head|"
    r"manager|officer|provost|recruiter|specialist|supervisor|vice|chancellor"
    r")\b",
    re.IGNORECASE,
)
ROLE_PAGE_TEXT_RE = re.compile(
    r"\b("
    r"about|academic course|address|announcement|application|apply|brochure|campus|"
    r"click|complete|contact information|copyright|document review|engaged by|faq|fees|"
    r"floor|following the|for all queries|further questions|highway|hunter street|"
    r"instagram|initial enquiries can be directed|it will be sent|level\s+\d|"
    r"global supporters|home|homepage|kakao|learn more|menu|more|notice|notices|"
    r"office document|office no|overview|program overview|programs|recruiting|"
    r"recruitment notice|requirements|scholarship|student life|supporters|"
    r"the international office of your|there are various ways|twitter|"
    r"undergraduate courses|url copy|visit our|website|with full details"
    r")\b",
    re.IGNORECASE,
)
NAME_PAGE_HEADING_RE = re.compile(
    r"^(?:"
    r"about us|admission guide|application guide|contact us|contact information|"
    r"entry requirements|general entry requirements|key reminders|more info|read more|"
    r"related links|skip navigation|student life|study abroad|top menu|view more|"
    r"who to contact"
    r")$",
    re.IGNORECASE,
)
NAME_FRAGMENT_RE = re.compile(
    r"^(?:"
    r"apply|contact|entry|guide|information|links|menu|more|navigation|reminders|"
    r"requirements|top|us|view"
    r")$",
    re.IGNORECASE,
)
PROFILE_LINK_RE = re.compile(r"(staff|profile|person|people|directory|team)", re.IGNORECASE)
BLOCK_HINT_RE = re.compile(r"(staff|profile|person|people|team|contact|directory)", re.IGNORECASE)
DEPARTMENT_RE = re.compile(
    r"\b(department|faculty|school|college|office|division|directorate)\b", re.IGNORECASE
)
MAX_ROLE_LENGTH = 120
MAX_ROLE_WORDS = 14
ROLE_PREFIX_TERMS = {
    "admission",
    "admissions",
    "engagement",
    "exchange",
    "global",
    "international",
    "partnership",
    "partnerships",
    "program",
    "programs",
    "recruitment",
    "relations",
    "student",
    "students",
    "team",
}


@dataclass
class ExtractionStats:
    person_blocks_found: int = 0
    named_contacts_created: int = 0
    named_contacts_with_email: int = 0
    named_contacts_without_email: int = 0
    extraction_method_counts: dict[str, int] = field(default_factory=dict)


def extract_contacts_from_page(
    institution: Institution,
    page: FetchedPage,
    policy: AgentPolicy,
) -> list[Contact]:
    contacts, _stats = extract_contacts_from_page_with_stats(institution, page, policy)
    return contacts


def extract_contacts_from_page_with_stats(
    institution: Institution,
    page: FetchedPage,
    policy: AgentPolicy,
) -> tuple[list[Contact], ExtractionStats]:
    if not page.success and not page.text and not page.html:
        return [], ExtractionStats()

    records: dict[str, Contact] = {}
    html = page.html or ""
    text = page.text or ""
    page_url = page.final_url or page.url
    stats = ExtractionStats()

    person_blocks = extract_person_blocks(html=html, text=text, source_url=page_url)
    stats.person_blocks_found = len(person_blocks)
    for block in person_blocks:
        stats.extraction_method_counts[block.extraction_method] = (
            stats.extraction_method_counts.get(block.extraction_method, 0) + 1
        )
        contact = _contact_from_person_block(institution, block)
        if contact is None:
            continue
        key = _contact_key(contact)
        records[key] = _merge_contact(records.get(key), contact)

    for email, evidence_type, method, snippet in _iter_email_evidence(html, text, page_url):
        contact = _contact_from_email(
            institution=institution,
            email=email,
            evidence_type=evidence_type,
            extraction_method=method,
            source_url=page_url,
            snippet=snippet,
        )
        key = _contact_key(contact)
        records[key] = _merge_contact(records.get(key), contact)

    if policy.allow_email_inference:
        for name, role in _iter_person_without_email(text):
            key = f"{name}|{role}"
            records[key] = Contact(
                institution_id=institution.id,
                name=name,
                role=role,
                email=None,
                confidence=0.2,
                email_source="missing",
                candidate_status="person_without_email",
                cleanup_flags=["missing_email"],
                evidence=[
                    ContactEvidence(
                        source_url=page_url,
                        evidence_type=EvidenceType.PAGE_TEXT,
                        extraction_method="person_text_pattern",
                        snippet=role,
                        confidence=0.25,
                    )
                ],
            )

    contacts = list(records.values())
    named_contacts = [contact for contact in contacts if contact.name]
    stats.named_contacts_created = len(named_contacts)
    stats.named_contacts_with_email = len([contact for contact in named_contacts if contact.email])
    stats.named_contacts_without_email = len(
        [contact for contact in named_contacts if not contact.email]
    )
    return contacts, stats


def extract_person_blocks(*, html: str, text: str, source_url: str) -> list[PersonBlock]:
    tree = _parse_html_tree(html, source_url) if html else None
    blocks: list[PersonBlock] = []
    if tree is not None:
        blocks.extend(_extract_html_card_blocks(tree, source_url))
        blocks.extend(_extract_heading_sibling_blocks(tree, source_url))
        blocks.extend(_extract_table_row_blocks(tree, source_url))
        blocks.extend(_extract_profile_link_blocks(tree, source_url))
    blocks.extend(
        _extract_email_context_blocks(
            text or _html_text(tree) if tree is not None else text, source_url
        )
    )
    return _dedupe_person_blocks(blocks)


def _iter_email_evidence(
    html: str,
    text: str,
    page_url: str,
) -> list[tuple[str, EvidenceType, str, str | None]]:
    evidence: list[tuple[str, EvidenceType, str, str | None]] = []
    seen: set[tuple[str, str]] = set()

    for href, anchor_text in extract_links(html, page_url):
        parsed = urlparse(href)
        if parsed.scheme.lower() != "mailto":
            continue
        email = normalize_email(unquote(parsed.path))
        if email:
            _append_unique(
                evidence, seen, email, EvidenceType.MAILTO, "mailto", anchor_text or href
            )

    for source, method in _email_regex_sources(html, text):
        for match in EMAIL_RE.finditer(source or ""):
            email = normalize_email(match.group(0))
            if email:
                _append_unique(
                    evidence,
                    seen,
                    email,
                    EvidenceType.DIRECT_EMAIL,
                    method,
                    _snippet(source, match.start(), match.end()),
                )

    for match in OBFUSCATED_EMAIL_RE.finditer(text or ""):
        email = normalize_email(_decode_obfuscated_match(match))
        if email:
            _append_unique(
                evidence,
                seen,
                email,
                EvidenceType.OBFUSCATED_EMAIL,
                "obfuscated_text",
                _snippet(text, match.start(), match.end()),
            )

    return evidence


def _email_regex_sources(html: str, text: str) -> list[tuple[str, str]]:
    sources = [(html, "html_regex"), (text, "visible_regex")]
    decoded_html = _decode_encoded_text(html)
    if decoded_html and decoded_html != html:
        sources.append((decoded_html, "decoded_html_regex"))
    decoded_text = _decode_encoded_text(text)
    if decoded_text and decoded_text != text:
        sources.append((decoded_text, "decoded_visible_regex"))
    return sources


@dataclass
class _HtmlNode:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[_HtmlNode] = field(default_factory=list)
    text_parts: list[str] = field(default_factory=list)
    parent: _HtmlNode | None = None


class _TreeParser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.root = _HtmlNode("document")
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _HtmlNode(tag.lower(), {name.lower(): value or "" for name, value in attrs})
        node.parent = self.stack[-1]
        self.stack[-1].children.append(node)
        if tag.lower() not in {"br", "img", "input", "meta", "link"}:
            self.stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                self.stack = self.stack[:index]
                break

    def handle_data(self, data: str) -> None:
        if data:
            self.stack[-1].text_parts.append(data)


def _parse_html_tree(html: str, source_url: str) -> _HtmlNode:
    parser = _TreeParser(source_url)
    parser.feed(html)
    parser.close()
    return parser.root


def _walk(node: _HtmlNode) -> list[_HtmlNode]:
    nodes: list[_HtmlNode] = []
    stack = [node]
    while stack:
        current = stack.pop()
        nodes.append(current)
        stack.extend(reversed(current.children))
    return nodes


def _direct_text(node: _HtmlNode) -> str:
    return clean_contact_text(" ".join(node.text_parts))


def _node_text(node: _HtmlNode) -> str:
    parts: list[str] = []
    stack = [node]
    while stack:
        current = stack.pop()
        parts.extend(current.text_parts)
        stack.extend(reversed(current.children))
    return clean_contact_text(" ".join(parts))


def _html_text(node: _HtmlNode | None) -> str:
    return _node_text(node) if node is not None else ""


def _node_links(node: _HtmlNode, source_url: str) -> list[tuple[str, str]]:
    links: list[tuple[str, str]] = []
    for current in _walk(node):
        if current.tag == "a" and current.attrs.get("href"):
            links.append(
                (normalize_url(current.attrs["href"], base_url=source_url), _node_text(current))
            )
    return [(href, text) for href, text in links if href]


def _node_hint_text(node: _HtmlNode) -> str:
    return " ".join(
        value
        for key, value in node.attrs.items()
        if key in {"class", "id", "data-testid", "data-component"}
    )


def _extract_html_card_blocks(root: _HtmlNode, source_url: str) -> list[PersonBlock]:
    output: list[PersonBlock] = []
    for node in _walk(root):
        if node.tag not in {"div", "article", "li", "section", "p"}:
            continue
        raw_text = _node_text(node)
        if len(raw_text) < 12 or len(raw_text) > 1800:
            continue
        hint = _node_hint_text(node)
        has_hint = bool(BLOCK_HINT_RE.search(hint))
        if not has_hint and not extract_email(raw_text):
            continue
        block = _block_from_text_and_links(
            raw_text=raw_text,
            html_tag=node.tag,
            source_url=source_url,
            links=_node_links(node, source_url),
            extraction_method="html_card",
            base_confidence=0.72 if has_hint else 0.62,
            evidence_reason="person/contact card block",
        )
        if block:
            output.append(block)
    return output


def _extract_heading_sibling_blocks(root: _HtmlNode, source_url: str) -> list[PersonBlock]:
    output: list[PersonBlock] = []
    for node in _walk(root):
        if node.tag not in {"h2", "h3", "h4"}:
            continue
        heading = _direct_text(node) or _node_text(node)
        heading = _clean_name_candidate(heading) or ""
        if not looks_like_person_name(heading):
            continue
        siblings = node.parent.children if node.parent else []
        index = next((idx for idx, sibling in enumerate(siblings) if sibling is node), -1)
        nearby_nodes = siblings[index + 1 : index + 5] if index >= 0 else []
        raw_text = clean_contact_text(
            " ".join([heading, *(_node_text(item) for item in nearby_nodes)])
        )
        links: list[tuple[str, str]] = []
        for item in nearby_nodes:
            links.extend(_node_links(item, source_url))
        profile_url = _profile_url_from_links(_node_links(node, source_url) + links)
        email = extract_email(raw_text) or _mailto_from_links(links)
        role = _cleanup_role_against_name_email(
            extract_role(raw_text.replace(heading, "", 1)),
            heading,
            email,
        )
        if not (role or email or profile_url):
            continue
        output.append(
            PersonBlock(
                source_url=source_url,
                raw_text=raw_text,
                html_tag=node.tag,
                name=heading,
                role=role,
                email=email,
                phone=extract_phone(raw_text),
                department=extract_department(raw_text),
                profile_url=profile_url,
                confidence=_person_block_confidence(
                    name=heading, role=role, email=email, profile_url=profile_url
                ),
                extraction_method="heading_sibling",
                evidence_reason="person-like heading with nearby contact context",
            )
        )
    return output


def _extract_table_row_blocks(root: _HtmlNode, source_url: str) -> list[PersonBlock]:
    output: list[PersonBlock] = []
    for table in [node for node in _walk(root) if node.tag == "table"]:
        headers: list[str] = []
        for row in [child for child in _walk(table) if child.tag == "tr"]:
            cells = [child for child in row.children if child.tag in {"td", "th"}]
            if not cells:
                continue
            values = [_node_text(cell) for cell in cells]
            if any(cell.tag == "th" for cell in cells) and not headers:
                headers = [value.lower() for value in values]
                continue
            block = _block_from_table_row(values, headers, row, source_url)
            if block:
                output.append(block)
    return output


def _extract_email_context_blocks(text: str, source_url: str) -> list[PersonBlock]:
    output: list[PersonBlock] = []
    for match in EMAIL_RE.finditer(text or ""):
        email = normalize_email(match.group(0))
        if not email:
            continue
        raw_text = _snippet(text, match.start(), match.end(), radius=220)
        name, role = infer_name_and_role_from_context(raw_text, email=email)
        role = _cleanup_role_against_name_email(role or extract_role(raw_text), name, email)
        if not (name or role):
            continue
        output.append(
            PersonBlock(
                source_url=source_url,
                raw_text=raw_text,
                html_tag=None,
                name=name,
                role=role,
                email=email,
                phone=extract_phone(raw_text),
                department=extract_department(raw_text),
                confidence=_person_block_confidence(
                    name=name, role=role, email=email, profile_url=None
                ),
                extraction_method="email_context_window",
                evidence_reason="email with local name/role context",
            )
        )
    return output


def _extract_profile_link_blocks(root: _HtmlNode, source_url: str) -> list[PersonBlock]:
    output: list[PersonBlock] = []
    for node in _walk(root):
        if node.tag != "a" or not node.attrs.get("href"):
            continue
        href = normalize_url(node.attrs["href"], base_url=source_url)
        anchor = _node_text(node)
        if not href or not looks_like_person_name(anchor):
            continue
        surrounding = _node_text(node.parent) if node.parent else anchor
        if not (PROFILE_LINK_RE.search(href) or role_relevance_score(surrounding) > 0):
            continue
        output.append(
            PersonBlock(
                source_url=source_url,
                raw_text=surrounding or anchor,
                html_tag="a",
                name=anchor,
                role=extract_role(surrounding.replace(anchor, "", 1)),
                email=extract_email(surrounding),
                phone=extract_phone(surrounding),
                department=extract_department(surrounding),
                profile_url=href,
                confidence=0.42 + min(role_relevance_score(surrounding), 0.2),
                extraction_method="profile_link",
                evidence_reason="person-like profile link with relevant surrounding text",
            )
        )
    return output


def _block_from_table_row(
    values: list[str],
    headers: list[str],
    row: _HtmlNode,
    source_url: str,
) -> PersonBlock | None:
    raw_text = clean_contact_text(" ".join(values))
    if not raw_text:
        return None
    fields: dict[str, str | None] = {
        "name": None,
        "role": None,
        "email": None,
        "phone": None,
        "department": None,
    }
    for index, value in enumerate(values):
        header = headers[index] if index < len(headers) else ""
        lowered = header.lower()
        if "mail" in lowered:
            fields["email"] = extract_email(value)
        elif "phone" in lowered or "tel" in lowered:
            fields["phone"] = extract_phone(value)
        elif "role" in lowered or "title" in lowered or "position" in lowered:
            fields["role"] = clean_contact_text(value)
        elif (
            "department" in lowered
            or "faculty" in lowered
            or "school" in lowered
            or "area" in lowered
        ):
            fields["department"] = clean_contact_text(value)
        elif "name" in lowered:
            fields["name"] = clean_contact_text(value)

    for value in values:
        fields["email"] = fields["email"] or extract_email(value)
        fields["phone"] = fields["phone"] or extract_phone(value)
        if not fields["name"] and looks_like_person_name(value):
            fields["name"] = clean_contact_text(value)
        if not fields["role"]:
            fields["role"] = extract_role(value)
        if not fields["department"]:
            fields["department"] = extract_department(value)

    name = fields["name"]
    email = fields["email"]
    if name and email and not email_matches_name(email, name):
        name = None
    profile_url = _profile_url_from_links(_node_links(row, source_url))
    if not (name or email) or not (
        fields["role"] or role_relevance_score(raw_text) > 0 or profile_url
    ):
        return None
    return PersonBlock(
        source_url=source_url,
        raw_text=raw_text,
        html_tag="tr",
        name=name,
        role=_cleanup_role_against_name_email(fields["role"], name, email),
        email=email,
        phone=fields["phone"],
        department=fields["department"],
        profile_url=profile_url,
        confidence=_person_block_confidence(
            name=name,
            role=_cleanup_role_against_name_email(fields["role"], name, email),
            email=email,
            profile_url=profile_url,
        ),
        extraction_method="table_row",
        evidence_reason="table row contact record",
    )


def _block_from_text_and_links(
    *,
    raw_text: str,
    html_tag: str | None,
    source_url: str,
    links: list[tuple[str, str]],
    extraction_method: str,
    base_confidence: float,
    evidence_reason: str,
) -> PersonBlock | None:
    raw_text = clean_contact_text(raw_text)
    email = extract_email(raw_text) or _mailto_from_links(links)
    name, role = infer_name_and_role_from_context(raw_text, email=email or "")
    if not name:
        name = _first_name_in_text(raw_text)
    name = _clean_name_candidate(name or "")
    role = _cleanup_role_against_name_email(
        role or extract_role(raw_text) or _role_after_contact_label(raw_text),
        name,
        email,
    )
    role = _recover_role_parenthetical(raw_text, role)
    profile_url = _profile_url_from_links(links)
    if name and email and not email_matches_name(email, name):
        name = None
    if not (name or email) or not (role or profile_url or role_relevance_score(raw_text) > 0):
        return None
    confidence = _person_block_confidence(
        name=name, role=role, email=email, profile_url=profile_url
    )
    if email:
        confidence = max(base_confidence, confidence)
    return PersonBlock(
        source_url=source_url,
        raw_text=raw_text,
        html_tag=html_tag,
        name=name,
        role=role,
        email=email,
        phone=extract_phone(raw_text),
        department=extract_department(raw_text),
        profile_url=profile_url,
        confidence=confidence,
        extraction_method=extraction_method,
        evidence_reason=evidence_reason,
    )


def _contact_from_person_block(institution: Institution, block: PersonBlock) -> Contact | None:
    name = _clean_name_candidate(block.name or "")
    if not (block.email or (name and (block.role or block.profile_url))):
        return None
    evidence_type = EvidenceType.STAFF_PROFILE if name else EvidenceType.DIRECT_EMAIL
    email_source = "direct" if block.email else "missing"
    flags = ["named_block"] if name else []
    if not block.email:
        flags.append("missing_email")
    return Contact(
        institution_id=institution.id,
        name=name,
        role=block.role,
        email=block.email,
        phone=block.phone,
        department=block.department,
        confidence=block.confidence,
        email_source=email_source,
        candidate_status="named_contact" if name else "direct_contact",
        cleanup_flags=flags,
        notes=[block.evidence_reason],
        evidence=[
            ContactEvidence(
                source_url=block.profile_url or block.source_url,
                evidence_type=evidence_type,
                extraction_method=block.extraction_method,
                snippet=block.raw_text[:500],
                confidence=block.confidence,
            )
        ],
    )


def _role_after_contact_label(raw_text: str) -> str | None:
    match = re.search(
        r"(?i)\b(?:email|e-mail|contact)\s*:\s*(.+?)(?:[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|$)",
        raw_text,
    )
    if not match:
        return None
    return extract_role(match.group(1))


def _recover_role_parenthetical(raw_text: str, role: str | None) -> str | None:
    if not role:
        return None
    match = re.search(
        rf"(?i)\b{re.escape(role)}\s*(\([A-Za-z][A-Za-z\s,&/-]{{1,40}}\))",
        raw_text,
    )
    if not match:
        return role
    candidate = normalize_space(f"{role} {match.group(1)}")
    return candidate if _role_shape_is_reasonable(candidate) else role


def _person_block_confidence(
    *,
    name: str | None,
    role: str | None,
    email: str | None,
    profile_url: str | None,
) -> float:
    if name and role and email:
        score = 0.82
    elif name and email:
        score = 0.74
    elif name and role and profile_url:
        score = 0.48
    elif email and role:
        score = 0.68
    else:
        score = 0.38
    if name and email and email_matches_name(email, name):
        score += 0.06
    if role:
        score += min(role_relevance_score(role), 0.08)
    return min(score, 0.93)


def _cleanup_role_against_name_email(
    role: str | None,
    name: str | None,
    email: str | None,
) -> str | None:
    if not role:
        return None
    cleaned = EMAIL_RE.sub("", role)
    if name:
        index = cleaned.lower().find(name.lower())
        if index >= 0:
            left = cleaned[:index]
            right = cleaned[index + len(name) :]
            cleaned = right if role_relevance_score(right) >= role_relevance_score(left) else left
    if email:
        local_tokens = [
            token for token in re.split(r"[^a-z]+", email.split("@", 1)[0].lower()) if token
        ]
        if len(local_tokens) >= 2:
            initial = local_tokens[0]
            surname = local_tokens[-1]
            cleaned = re.sub(
                rf"\b[A-Z][A-Za-z'.-]*\s+[A-Z][A-Za-z'.-]*{re.escape(surname)}\b",
                "",
                cleaned,
                flags=re.IGNORECASE,
            )
            cleaned = re.sub(
                rf"\b[A-Z][A-Za-z'.-]*\s+{re.escape(surname)}\b", "", cleaned, flags=re.IGNORECASE
            )
            cleaned = re.sub(
                rf"\b{re.escape(initial)}\.?\s*{re.escape(surname)}\b",
                "",
                cleaned,
                flags=re.IGNORECASE,
            )
    cleaned = clean_contact_text(cleaned).strip(" ,;:-")
    return cleaned or None


def _dedupe_person_blocks(blocks: list[PersonBlock]) -> list[PersonBlock]:
    by_key: dict[str, PersonBlock] = {}
    for block in blocks:
        key = f"{block.extraction_method}|{block.email or ''}|{block.name}|{block.profile_url}|{block.role}"
        key = key.lower()
        existing = by_key.get(key)
        if existing is None or block.confidence > existing.confidence:
            by_key[key] = block
    return list(by_key.values())


def _mailto_from_links(links: list[tuple[str, str]]) -> str | None:
    for href, _text in links:
        parsed = urlparse(href)
        if parsed.scheme.lower() == "mailto":
            email = normalize_email(unquote(parsed.path))
            if email:
                return email
    return None


def _profile_url_from_links(links: list[tuple[str, str]]) -> str | None:
    for href, anchor in links:
        if href.startswith("mailto:"):
            continue
        if PROFILE_LINK_RE.search(href) or looks_like_person_name(anchor):
            return href
    return None


def _first_name_in_text(text: str) -> str | None:
    titled = re.search(
        r"\b(?P<name>(?:Dr|Prof|Professor|Mr|Ms|Mrs|Miss)\.?\s+"
        r"[A-Z][A-Za-z'.-]+\s+[A-Z][A-Za-z'.-]+)\b",
        text or "",
    )
    if titled:
        candidate = clean_contact_text(titled.group("name"))
        if looks_like_person_name(candidate):
            return candidate
    for line in re.split(r"\n|[|;]", text or ""):
        candidate = clean_contact_text(line)
        if looks_like_person_name(candidate):
            return candidate
    name_pattern = re.compile(
        r"\b(?:Dr|Prof|Professor|Mr|Ms|Mrs|Miss)?\.?\s*"
        r"[A-Z][A-Za-z'.-]+(?:\s+[A-Z][A-Za-z'.-]+){1,3}\b"
    )
    for match in name_pattern.finditer(text or ""):
        candidate = clean_contact_text(match.group(0))
        if looks_like_person_name(candidate):
            return candidate
    return None


def _contact_key(contact: Contact) -> str:
    if contact.email:
        return contact.email.lower()
    return f"{contact.name}|{contact.role}|{contact.best_source_url}".lower()


def _contact_from_email(
    *,
    institution: Institution,
    email: str,
    evidence_type: EvidenceType,
    extraction_method: str,
    source_url: str,
    snippet: str | None,
) -> Contact:
    name, role = infer_name_and_role_from_context(snippet or "", email=email)
    name = _clean_name_candidate(name or "")
    role = role or infer_role_from_context(snippet or "")
    phone = infer_phone_from_context(snippet or "")
    confidence = _base_evidence_confidence(evidence_type)
    flags: list[str] = []
    candidate_status = "direct_contact"
    email_source = "direct"

    localpart = email.split("@", 1)[0]
    if GENERIC_LOCALPART_RE.match(localpart):
        flags.append("generic_inbox")
        candidate_status = "office_contact"
    if evidence_type == EvidenceType.OBFUSCATED_EMAIL:
        flags.append("obfuscation_recovered")
    if not role and GENERIC_LOCALPART_RE.match(localpart):
        role = localpart.replace(".", " ").replace("-", " ")

    return Contact(
        institution_id=institution.id,
        name=name,
        role=role,
        email=email,
        phone=phone,
        confidence=confidence,
        evidence=[
            ContactEvidence(
                source_url=source_url,
                evidence_type=evidence_type,
                extraction_method=extraction_method,
                snippet=snippet,
                confidence=confidence,
            )
        ],
        email_source=email_source,
        candidate_status=candidate_status,
        cleanup_flags=flags,
    )


def _merge_contact(existing: Contact | None, new: Contact) -> Contact:
    if existing is None:
        return new
    evidence = [*existing.evidence, *new.evidence]
    source_urls = [*existing.source_urls, *new.source_urls]
    flags = [*existing.cleanup_flags, *new.cleanup_flags]
    primary = new if new.confidence > existing.confidence else existing
    secondary = existing if primary is new else new
    return existing.model_copy(
        update={
            "name": primary.name or secondary.name,
            "role": _better_contact_role(primary, secondary),
            "phone": primary.phone or secondary.phone,
            "department": primary.department or secondary.department,
            "confidence": max(existing.confidence, new.confidence),
            "evidence": evidence,
            "source_urls": source_urls,
            "cleanup_flags": flags,
        }
    )


def _better_contact_role(left: Contact, right: Contact) -> str | None:
    left_priority = _role_evidence_priority(left)
    right_priority = _role_evidence_priority(right)
    if left_priority > right_priority:
        return _clean_structured_role(left.role) or _sanitize_role_text(left.role)
    if right_priority > left_priority:
        return _clean_structured_role(right.role) or _sanitize_role_text(right.role)
    return _better_role(left.role, right.role)


def _clean_structured_role(role: str | None) -> str | None:
    text = clean_contact_text(role or "").strip(" ,;:-")
    if _role_shape_is_reasonable(text) and not _looks_like_page_text_role(text):
        return text
    return None


def _role_evidence_priority(contact: Contact) -> int:
    if not contact.role:
        return 0
    methods = {item.extraction_method for item in contact.evidence}
    if "table_row" in methods:
        return 5
    if "html_card" in methods:
        return 4
    if "profile_link" in methods or "heading_sibling" in methods:
        return 3
    if "llm_contact_extraction" in methods:
        return 2
    if "email_context_window" in methods:
        return 1
    return 0


def _better_role(left: str | None, right: str | None) -> str | None:
    if not left:
        return _sanitize_role_text(right)
    if not right:
        return _sanitize_role_text(left)
    left_clean = _sanitize_role_text(left)
    right_clean = _sanitize_role_text(right)
    if not left_clean:
        return right_clean
    if not right_clean:
        return left_clean
    if left_clean.lower() in right_clean.lower() and len(right_clean) > len(left_clean):
        extra = right_clean.lower().replace(left_clean.lower(), "", 1)
        return (
            right_clean
            if any(marker in extra for marker in ("(", "/", "-", "region", "asia", "europe"))
            else left_clean
        )
    if right_clean.lower() in left_clean.lower() and len(left_clean) > len(right_clean):
        extra = left_clean.lower().replace(right_clean.lower(), "", 1)
        return (
            left_clean
            if any(marker in extra for marker in ("(", "/", "-", "region", "asia", "europe"))
            else right_clean
        )
    if role_relevance_score(right_clean) > role_relevance_score(left_clean):
        return right_clean
    return left_clean


def _sanitize_role_text(role: str | None) -> str | None:
    if not role:
        return None
    fragments = _role_fragments(role)
    fragments = sorted(fragments, key=lambda value: 0 if ROLE_TITLE_RE.search(value) else 1)
    for fragment in fragments:
        cleaned = re.sub(
            r"(?i)^(dr|prof|professor|mr|ms|mrs|miss)\.?\s+"
            r"(?=(director|head|manager|officer|coordinator|advisor|adviser|international|global))",
            "",
            fragment,
        )
        cleaned = PHONE_RE.sub("", EMAIL_RE.sub("", cleaned))
        compact = _compact_role_fragment(cleaned)
        if compact:
            return compact
    return None


def normalize_email(value: str) -> str:
    candidate = unescape(str(value or "")).strip().lower()
    candidate = candidate.removeprefix("mailto:")
    candidate = re.sub(r"^(?:u00[0-9a-f]{2})+", "", candidate)
    candidate = candidate.split("?", 1)[0].strip(".,;:()[]<>\"'")
    if re.search(r"\.(?:png|jpe?g|gif|svg|webp|ico|css|js|woff2?|ttf|eot)$", candidate):
        return ""
    return candidate if EMAIL_RE.fullmatch(candidate) else ""


def clean_contact_text(text: str) -> str:
    decoded = _decode_encoded_text(unescape(str(text or "")))
    decoded = re.sub(r"<[^>]+>", " ", decoded)
    return normalize_space(decoded)


def extract_email(text: str) -> str | None:
    for match in EMAIL_RE.finditer(_decode_encoded_text(text or "")):
        email = normalize_email(match.group(0))
        if email:
            return email
    return None


def extract_phone(text: str) -> str | None:
    match = PHONE_RE.search(text or "")
    return normalize_space(match.group(0)) if match else None


def extract_role(text: str) -> str | None:
    candidate = infer_role_from_context(text)
    if not candidate:
        return None
    return _sanitize_role_text(candidate)


def extract_department(text: str) -> str | None:
    lines = [clean_contact_text(line) for line in re.split(r"\n|[|]", text or "")]
    for line in lines:
        if DEPARTMENT_RE.search(line) and not EMAIL_RE.search(line):
            return line[:160]
    return None


def role_relevance_score(text: str) -> float:
    lowered = clean_contact_text(text).lower()
    if not lowered:
        return 0.0
    score = 0.0
    strong_terms = (
        "international partnerships",
        "global engagement",
        "global partnerships",
        "international relations",
        "international recruitment",
        "international admissions",
        "study abroad",
    )
    if any(term in lowered for term in strong_terms):
        score += 0.22
    if re.search(
        r"\b(international|global|partnership|partnerships|mobility|exchange|admissions|recruitment)\b",
        lowered,
    ):
        score += 0.10
    if re.search(r"\b(director|head|manager|officer|coordinator|advisor|adviser)\b", lowered):
        score += 0.08
    return min(score, 0.35)


def looks_like_person_name(text: str) -> bool:
    return _looks_like_person_name(clean_contact_text(text))


def email_matches_name(email: str, name: str) -> bool:
    email = normalize_email(email)
    if not email or not name:
        return False
    local_tokens = set(re.split(r"[^a-z]+", email.split("@", 1)[0].lower()))
    local_tokens.discard("")
    return _name_matches_email_tokens(name, local_tokens)


def _decode_encoded_text(value: str) -> str:
    text = unquote(unescape(value or ""))
    text = re.sub(
        r"\\u(?P<code>[0-9a-fA-F]{4})",
        lambda match: chr(int(match.group("code"), 16)),
        text,
    )
    text = re.sub(
        r"\\x(?P<code>[0-9a-fA-F]{2})",
        lambda match: chr(int(match.group("code"), 16)),
        text,
    )
    return text


def infer_name_and_role_from_context(context: str, *, email: str) -> tuple[str | None, str | None]:
    text = normalize_space(context)
    if not text:
        return None, None

    html_tokens = _html_text_tokens(context)
    if html_tokens:
        name = _first_likely_name(html_tokens, email=email)
        role = _first_likely_role(html_tokens)
        if name or role:
            return name, role

    plain = _strip_tags_to_lines(context)
    name = _first_likely_name(plain, email=email)
    role = _first_likely_role(plain)
    if not name:
        name = _name_before_email(text, email=email)
    return name, role


def infer_role_from_context(context: str) -> str | None:
    text = normalize_space(context)
    if not text or not ROLE_HINT_RE.search(text):
        return None
    html_tokens = _html_text_tokens(context)
    if html_tokens:
        role = _first_likely_role(html_tokens)
        if role:
            return role
    lines = _strip_tags_to_lines(context)
    role = _first_likely_role(lines)
    if role:
        return role
    sentences = re.split(r"(?<=[.!?])\s+|\s{2,}", text)
    for sentence in sentences:
        candidate = _clean_role_candidate(sentence)
        if candidate:
            return candidate
    return _clean_role_candidate(text)


class _TextTokenParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tokens: list[str] = []
        self._current: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {
            "br",
            "p",
            "div",
            "li",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "tr",
            "td",
            "th",
            "strong",
        }:
            self._flush()
        for name, value in attrs:
            if name.lower() in {"title", "aria-label"} and value:
                self.tokens.append(normalize_space(value))

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {
            "a",
            "p",
            "div",
            "li",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "td",
            "th",
            "strong",
        }:
            self._flush()

    def handle_data(self, data: str) -> None:
        if data:
            self._current.append(data)

    def close(self) -> None:
        super().close()
        self._flush()

    def _flush(self) -> None:
        text = normalize_space(" ".join(self._current))
        self._current = []
        if text:
            self.tokens.append(text)


def _html_text_tokens(context: str) -> list[str]:
    if "<" not in context or ">" not in context:
        return []
    parser = _TextTokenParser()
    try:
        parser.feed(context)
        parser.close()
    except Exception:
        logging.getLogger(__name__).exception("HTML token extraction failed")
        return []
    return _compact_context_tokens(parser.tokens)


def _strip_tags_to_lines(context: str) -> list[str]:
    text = re.sub(r"(?i)<br\s*/?>", "\n", context)
    text = re.sub(r"(?i)</(?:p|div|li|h[1-6]|tr|td|th|strong)>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    lines = [normalize_space(unescape(line)) for line in text.splitlines()]
    return _compact_context_tokens(lines)


def _compact_context_tokens(values: list[str]) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = normalize_space(value)
        if not text:
            continue
        lowered = text.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        output.append(text)
    return output


def _first_likely_name(tokens: list[str], *, email: str) -> str | None:
    local_tokens = set(re.split(r"[^a-z]+", email.split("@", 1)[0].lower()))
    local_tokens.discard("")
    for token in tokens:
        candidate = _clean_name_candidate(token)
        if not candidate or not _looks_like_person_name(candidate):
            continue
        if local_tokens and not _name_matches_email_tokens(candidate, local_tokens):
            continue
        return candidate
    return None


def _first_likely_role(tokens: list[str]) -> str | None:
    for token in tokens:
        if EMAIL_RE.search(token):
            continue
        candidate = _clean_role_candidate(token)
        if candidate:
            return candidate[:180]
    return None


def _name_before_email(text: str, *, email: str) -> str | None:
    index = text.lower().find(email.lower())
    if index < 0:
        return None
    left = text[max(0, index - 140) : index]
    local_tokens = set(re.split(r"[^a-z]+", email.split("@", 1)[0].lower()))
    local_tokens.discard("")
    name_pattern = re.compile(
        r"\b(?P<name>(?:Dr|Prof|Professor|Mr|Ms|Mrs|Miss)?\.?\s*"
        r"[A-Z][A-Za-z'.-]+(?:\s+[A-Z][A-Za-z'.-]+){1,3})\b",
    )
    matches = list(name_pattern.finditer(left))
    for match in reversed(matches):
        candidate = _clean_name_candidate(match.group("name"))
        if not candidate or not _looks_like_person_name(candidate):
            continue
        if local_tokens and not _name_matches_email_tokens(candidate, local_tokens):
            continue
        return candidate
    return None


def _clean_name_candidate(value: str) -> str | None:
    text = normalize_space(value)
    text = re.sub(
        r"(?i)^(email|telephone|phone|contact|send email|website|who to contact|secretary)\s*:?",
        "",
        text,
    ).strip()
    text = re.sub(r"(?i)\s+(email|telephone|phone)\s*:.*$", "", text).strip()
    text = text.strip(" ,;:|()[]")
    if not text or NAME_PAGE_HEADING_RE.match(text) or NAME_FRAGMENT_RE.match(text):
        return None
    return text or None


def _clean_role_candidate(value: str) -> str | None:
    text = normalize_space(value)
    text = re.sub(r"(?i)^[a-z]{1,8}>\s*", "", text).strip()
    text = re.sub(r"(?i)\b(email|telephone|phone)\s*:.*$", "", text).strip()
    text = text.strip(" ,;:|[]")
    return _sanitize_role_text(text)


def _role_fragments(value: str) -> list[str]:
    text = clean_contact_text(value)
    text = re.sub(r"https?://\S+|www\.\S+", " ", text, flags=re.IGNORECASE)
    text = EMAIL_RE.sub(" ", text)
    text = PHONE_RE.sub(" ", text)
    text = re.sub(
        r"(?i)\b(send e-?mail|e-?mail|telephone|phone|tel|fax|전화|대표번호)\b",
        "\n",
        text,
    )
    text = re.sub(r"(?i)\b(home|menu|notice|notices|faq|copyright|url copy)\b", "\n", text)
    parts = re.split(r"\n|[|•·;]| {2,}|(?<=[.!?])\s+", text)
    output = []
    for part in parts:
        candidate = normalize_space(part).strip(" ,;:-[]▫")
        if candidate:
            output.append(candidate)
    return output or [normalize_space(text)]


def _compact_role_fragment(value: str) -> str | None:
    text = normalize_space(value).strip(" ,;:-▫")
    text = re.sub(r"(?i)^info\s+(?=office\b)", "", text).strip(" ,;:-▫")
    text = re.sub(r"^\([^)]{1,16}\)\s+", "", text).strip(" ,;:-▫")
    if not text or not ROLE_HINT_RE.search(text):
        return None
    if re.search(r"(?i)\bcenter for korean language and culture\b", text):
        return None
    if re.search(
        r"(?i)^(it will be sent|following the|in many instances|the international office of your)\b",
        text,
    ):
        return None
    office_match = re.search(r"(?i)\b(international|global)\s+office\b", text)
    if (
        office_match
        and _looks_like_page_text_role(text)
        and re.search(
            r"(?i)\b(address|floor|highway|hunter street|level\s+\d|office no|united kingdom)\b",
            text,
        )
    ):
        return f"{office_match.group(1).title()} Office"
    title_match = ROLE_TITLE_RE.search(text)
    if not title_match:
        if (
            _looks_like_office_role(text)
            and _role_shape_is_reasonable(text)
            and not _looks_like_page_text_role(text)
        ):
            return text
        return None
    text = _shorten_role_title(text)
    if _role_shape_is_reasonable(text) and not _looks_like_page_text_role(text):
        return text

    words = text.split()
    title_word_index = 0
    for index, word in enumerate(words):
        if ROLE_TITLE_RE.search(word):
            title_word_index = index
            break
    start = max(0, title_word_index - 5)
    end = min(len(words), title_word_index + 10)
    fragment = normalize_space(" ".join(words[start:end])).strip(" ,;:-")
    if _role_shape_is_reasonable(fragment) and not _looks_like_page_text_role(fragment):
        return fragment
    return None


def _shorten_role_title(value: str) -> str:
    text = normalize_space(value)
    title_match = ROLE_TITLE_RE.search(text)
    if not title_match:
        return text
    title_text = _title_text_with_relevant_prefix(text, title_match.start())
    title_text = re.split(
        r"(?i)\b(send e-?mail|telephone|phone|tel|fax|email|e-mail|official contact|"
        r"engaged by|for all queries|there are various ways|with full details)\b",
        title_text,
        maxsplit=1,
    )[0]
    title_text = re.sub(r"(?i)^team\s+(?=head\b)", "", title_text).strip(" ,;:-")
    title_text = re.sub(r"(?i)\s+office of .*$", "", title_text).strip(" ,;:-")
    title_text = re.sub(r"(?i)^info\s+(?=office\b)", "", title_text).strip(" ,;:-")
    compact_match = re.match(
        r"(?i)^("
        r"(?:(?:admission|admissions|engagement|exchange|global|international|"
        r"partnership|partnerships|programs?|recruitment|relations|student|students|team)\s+){0,4}"
        r"(?:(?:assistant|head|team)\s+)?(?:manager|coordinator|officer|assistant|specialist|recruiter)"
        r"(?:\s+[^\x00-\x7F]{1,10})?"
        r"(?:\s*\([^)]+\))?"
        r")\b",
        title_text,
    )
    if compact_match:
        return re.sub(r"(?i),?\s+at$", "", normalize_space(compact_match.group(1))).strip(" ,;:-")
    senior_match = re.match(
        r"(?i)^("
        r"(?:(?:vice\s+)?(?:chancellor|dean|director|head|provost))"
        r"(?:\s*\([^)]+\))?"
        r"(?:\s+(?:of|for|and|&|international|global|programs?|affairs|relations|"
        r"engagement|partnerships?|services|student|students|exchange|admissions?|"
        r"office|operations|recruitment|marketing)){0,8}"
        r"\b"
        r"(?:\s*\([^)]+\))?"
        r")",
        title_text,
    )
    if senior_match:
        return normalize_space(senior_match.group(1)).strip(" ,;:-")
    return normalize_space(" ".join(title_text.split()[:MAX_ROLE_WORDS])).strip(" ,;:-")


def _title_text_with_relevant_prefix(text: str, title_start: int) -> str:
    title_text = text[title_start:]
    prefix = text[:title_start].rsplit(",", 1)[-1]
    prefix_words = [
        word.strip(" ,;:-()[]") for word in prefix.split()[-4:] if word.strip(" ,;:-()[]")
    ]
    relevant_prefix = []
    for word in reversed(prefix_words):
        if word.lower() in ROLE_PREFIX_TERMS:
            relevant_prefix.append(word)
            continue
        break
    if not relevant_prefix:
        return title_text
    prefix_text = " ".join(reversed(relevant_prefix))
    return normalize_space(f"{prefix_text} {title_text}")


def _role_shape_is_reasonable(value: str) -> bool:
    text = normalize_space(value)
    if not text:
        return False
    if len(text) > MAX_ROLE_LENGTH:
        return False
    if len(text.split()) > MAX_ROLE_WORDS:
        return False
    if re.search(r"https?://|www\.|@", text, flags=re.IGNORECASE):
        return False
    if re.search(r"<|/>|\b(?:src|alt|class|href)\s*=|/WEB-INF|fnctId=", text, flags=re.IGNORECASE):
        return False
    return not (_looks_like_page_text_role(text) and not ROLE_TITLE_RE.search(text))


def _looks_like_page_text_role(value: str) -> bool:
    text = normalize_space(value)
    if re.search(
        r"(?i)^(in many instances|it will be sent|the international office of your)\b", text
    ):
        return True
    return bool(ROLE_PAGE_TEXT_RE.search(text)) or len(re.findall(r"\b[A-Z][a-z]{3,}\b", text)) > 12


def _looks_like_office_role(value: str) -> bool:
    lowered = value.lower()
    return "office" in lowered and any(
        term in lowered
        for term in (
            "global",
            "international",
            "admission",
            "admissions",
            "exchange",
            "partnership",
        )
    )


def _looks_like_person_name(value: str) -> bool:
    value = normalize_space(value)
    if not value or NAME_PAGE_HEADING_RE.match(value) or NAME_FRAGMENT_RE.match(value):
        return False
    if EMAIL_RE.search(value) or ROLE_HINT_RE.search(value):
        return False
    lowered = value.lower()
    if any(
        term in lowered
        for term in (
            "team",
            "office",
            "enquiries",
            "enquiry",
            "department",
            "faculty",
            "school",
            "programme",
            "program",
            "committee",
            "service",
            "services",
        )
    ):
        return False
    words = value.replace(".", " ").split()
    titles = {"dr", "prof", "professor", "mr", "ms", "mrs", "miss"}
    name_words = [word for word in words if word.lower().strip(".") not in titles]
    if not 2 <= len(name_words) <= 4:
        return False
    if any(len(word.strip("'.-")) < 2 for word in name_words):
        return False
    if all(word.isupper() for word in name_words):
        return False
    if any(word.isupper() and len(word) <= 4 for word in name_words):
        return False
    return all(word[:1].isupper() for word in name_words)


def _name_matches_email_tokens(name: str, local_tokens: set[str]) -> bool:
    titles = {"dr", "prof", "professor", "mr", "ms", "mrs", "miss"}
    parts = [
        part.lower().strip("'.-")
        for part in name.replace(".", " ").split()
        if part.lower().strip("'.-") not in titles
    ]
    parts = [part for part in parts if part]
    if not parts:
        return False
    if set(parts) & local_tokens:
        return True
    first, last = parts[0], parts[-1]
    return first[:1] in local_tokens and last in local_tokens


def infer_phone_from_context(context: str) -> str | None:
    match = PHONE_RE.search(context or "")
    return normalize_space(match.group(0)) if match else None


def _iter_person_without_email(text: str) -> list[tuple[str, str]]:
    people: list[tuple[str, str]] = []
    pattern = re.compile(
        r"\b(?P<name>[A-Z][A-Za-z'.-]+(?:\s+[A-Z][A-Za-z'.-]+){1,3})\b"
        r".{0,80}?"
        r"(?P<role>(?:Director|Head|Manager|Officer|Coordinator)[^.\n]{0,90}"
        r"(?:International|Global|Partnerships?|Admissions|Mobility|Exchange)[^.\n]{0,90})",
        re.IGNORECASE,
    )
    for match in pattern.finditer(text or ""):
        people.append((normalize_space(match.group("name")), normalize_space(match.group("role"))))
    return people[:10]


def _append_unique(
    evidence: list[tuple[str, EvidenceType, str, str | None]],
    seen: set[tuple[str, str]],
    email: str,
    evidence_type: EvidenceType,
    method: str,
    snippet: str | None,
) -> None:
    key = (email, method)
    if key in seen:
        return
    seen.add(key)
    evidence.append((email, evidence_type, method, normalize_space(snippet or "") or None))


def _decode_obfuscated_match(match: re.Match[str]) -> str:
    tlds = re.sub(
        r"\s*(?:\[\s*dot\s*\]|\(\s*dot\s*\)|\s+dot\s+)\s*",
        ".",
        match.group("tlds"),
        flags=re.IGNORECASE,
    )
    return f"{match.group('local')}@{match.group('domain')}{tlds}"


def _snippet(text: str, start: int, end: int, radius: int = 140) -> str:
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    return normalize_space(text[left:right])


def _base_evidence_confidence(evidence_type: EvidenceType) -> float:
    if evidence_type == EvidenceType.MAILTO:
        return 0.72
    if evidence_type == EvidenceType.DIRECT_EMAIL:
        return 0.68
    if evidence_type == EvidenceType.OBFUSCATED_EMAIL:
        return 0.58
    return 0.4
