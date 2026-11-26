"""Handover facts extraction, privacy sanitization, and facts formatting."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.ai.features.chat_import import (
    _DATE_RE,
    _EMAIL_RE,
    _PHONE_CANDIDATE_RE,
    redact_contacts,
)
from app.db.models import Deal as DealRow
from app.db.models import DealVersion, EventRow, MilestoneRow, SubmissionRow, User
from app.domain.contract import deal_from_content
from app.domain.deal import MilestoneStatus
from app.domain.money import Currency
from app.services.contracts import ContractError
from app.services.evidence import format_money


@dataclass(frozen=True, slots=True)
class HandoverFacts:
    """Facts about milestone agreements, deliveries, and withheld materials."""

    agreed: list[dict[str, Any]]
    delivered: list[dict[str, Any]]
    left: list[dict[str, Any]]
    files_shared: list[dict[str, Any]]
    files_withheld: list[dict[str, Any]]
    links_shared: list[str]
    held_total: int
    currency: str


def _walk_strings(obj: Any) -> list[str]:
    """Recursively collect all string values from nested dicts, lists, and tuples."""
    strings: list[str] = []
    if isinstance(obj, str):
        strings.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            strings.extend(_walk_strings(v))
    elif isinstance(obj, (list, tuple, set)):
        for item in obj:
            strings.extend(_walk_strings(item))
    return strings


CLIENT_LABEL: Final = "the client"
FREELANCER_LABEL: Final = "the previous freelancer"
ADMIN_LABEL: Final = "an admin"
SHARED_LABEL: Final = "a person in this deal"

_LABEL_WORDS: frozenset[str] = frozenset(
    word.lower()
    for label in (CLIENT_LABEL, FREELANCER_LABEL, ADMIN_LABEL, SHARED_LABEL)
    for word in label.split()
)


def name_parts(display_name: str | None) -> list[str]:
    """Return the full name and every part split on whitespace, hyphens, and dots.

    Only parts with 3 or more characters are kept. Words from role labels are
    skipped. Parts are de-duplicated case-insensitively while preserving order.
    """
    if not display_name:
        return []
    cleaned = display_name.strip()
    if not cleaned:
        return []

    candidates: list[str] = []
    if len(cleaned) >= 3:
        candidates.append(cleaned)

    tokens = [t.strip() for t in re.split(r"[\s\-\.]+", cleaned) if t.strip()]
    for token in tokens:
        if len(token) >= 3:
            candidates.append(token)

    seen: set[str] = set()
    result: list[str] = []
    for cand in candidates:
        cand_lower = cand.lower()
        if cand_lower not in _LABEL_WORDS and cand_lower not in seen:
            seen.add(cand_lower)
            result.append(cand)

    return result


def assert_no_private_details(
    content: dict[str, Any],
    display_names: Sequence[str] | None = None,
    *,
    names: Sequence[str] | None = None,
) -> None:
    """Walk every string in stored content and ensure no emails, phones, or display names exist."""
    check_names = (
        display_names if display_names is not None else (names if names is not None else ())
    )
    all_parts: list[str] = []
    seen: set[str] = set()
    for n in check_names:
        if not n:
            continue
        for p in name_parts(n):
            p_lower = p.lower()
            if p_lower not in seen and len(p) >= 3:
                seen.add(p_lower)
                all_parts.append(p)

    name_patterns: list[str] = []
    for part in all_parts:
        start_b = r"\b" if part[0].isalnum() or part[0] == "_" else ""
        end_b = r"\b" if part[-1].isalnum() or part[-1] == "_" else ""
        name_patterns.append(f"{start_b}{re.escape(part)}{end_b}")

    name_re = re.compile("|".join(name_patterns), flags=re.IGNORECASE) if name_patterns else None

    for s in _walk_strings(content):
        # 1. Email check
        if _EMAIL_RE.search(s):
            raise ValueError("Content contains private email address")

        # 2. Phone check (reusing chat_import candidate regex and phone verification)
        for match in _PHONE_CANDIDATE_RE.finditer(s):
            m_str = match.group(0)
            digits = [c for c in m_str if c.isdigit()]
            num_digits = len(digits)
            starts_with_plus = m_str.strip().startswith("+")
            is_phone = (starts_with_plus and 8 <= num_digits <= 15) or (10 <= num_digits <= 15)
            if is_phone and not _DATE_RE.match(m_str.strip()):
                raise ValueError("Content contains private phone number")

        # 3. Display name check (case-insensitive, whole word, names/parts of 3+ chars)
        if name_re is not None and name_re.search(s):
            raise ValueError("Content contains private display name")


def role_labels(session: Session, deal: DealRow | UUID) -> dict[str, str]:
    """Build mapping of user display names and name parts to role labels for a deal.

    Maps client to 'the client', freelancer to 'the previous freelancer',
    and any admin user who appears as an event actor in this deal to 'an admin'.
    Every name part (3+ characters) is mapped to that person's role label.
    If a part belongs to multiple people, it is mapped to 'a person in this deal'.
    """
    deal_row = session.get(DealRow, deal) if isinstance(deal, UUID) else deal
    if deal_row is None:
        raise LookupError(f"Deal {deal} not found")

    participants: list[tuple[Any, str, str]] = []
    seen_person_ids: set[Any] = set()

    client_user = session.get(User, deal_row.client_id)
    if client_user is not None and client_user.display_name:
        participants.append(
            (("client", deal_row.client_id), CLIENT_LABEL, client_user.display_name)
        )
        seen_person_ids.add(deal_row.client_id)

    freelancer_user = session.get(User, deal_row.freelancer_id)
    if freelancer_user is not None and freelancer_user.display_name:
        participants.append(
            (
                ("freelancer", deal_row.freelancer_id),
                FREELANCER_LABEL,
                freelancer_user.display_name,
            )
        )
        seen_person_ids.add(deal_row.freelancer_id)

    actor_ids_stmt = (
        select(EventRow.actor_id)
        .where(
            EventRow.deal_id == deal_row.id,
            EventRow.actor_id.is_not(None),
        )
        .distinct()
    )
    actor_ids = list(session.execute(actor_ids_stmt).scalars().all())
    if actor_ids:
        admin_stmt = select(User).where(User.id.in_(actor_ids), User.is_admin.is_(True))
        admin_users = list(session.execute(admin_stmt).scalars().all())
        for admin in admin_users:
            if admin.display_name and admin.id not in seen_person_ids:
                participants.append((("admin", admin.id), ADMIN_LABEL, admin.display_name))
                seen_person_ids.add(admin.id)

    part_persons: dict[str, set[Any]] = {}
    part_roles: dict[str, str] = {}
    part_casing: dict[str, str] = {}

    for person_id, role, display_name in participants:
        for part in name_parts(display_name):
            key = part.lower()
            if key not in part_persons:
                part_persons[key] = set()
                part_roles[key] = role
                part_casing[key] = part
            part_persons[key].add(person_id)

    labels: dict[str, str] = {}
    for key, persons in part_persons.items():
        original_part = part_casing[key]
        if len(persons) > 1:
            labels[original_part] = SHARED_LABEL
        else:
            labels[original_part] = part_roles[key]

    return labels


def pseudonymise(text: str, labels: dict[str, str]) -> str:
    """Replace each name (case-insensitive, whole words, longest name first) with its label."""
    if not text or not labels:
        return text

    valid_labels: dict[str, str] = {}
    for name, label in labels.items():
        cleaned = name.strip()
        if len(cleaned) >= 3:
            valid_labels[cleaned.lower()] = label

    if not valid_labels:
        return text

    sorted_names = sorted(valid_labels.keys(), key=len, reverse=True)
    patterns: list[str] = []
    for name in sorted_names:
        escaped = re.escape(name)
        start_b = r"\b" if name[0].isalnum() or name[0] == "_" else ""
        end_b = r"\b" if name[-1].isalnum() or name[-1] == "_" else ""
        patterns.append(f"{start_b}{escaped}{end_b}")

    pattern = re.compile("|".join(f"({p})" for p in patterns), flags=re.IGNORECASE)

    def _replace(match: re.Match[str]) -> str:
        return valid_labels[match.group(0).lower()]

    return pattern.sub(_replace, text)


def _clean_shared_link(raw_link: str, labels: dict[str, str] | None = None) -> str | None:
    """Sanitize a shared link keeping only scheme, host, and path."""
    link = raw_link.strip()
    if not link:
        return None
    parsed = urlparse(link)
    if parsed.scheme not in ("http", "https"):
        return None
    host = parsed.netloc
    if "@" in host:
        host = host.split("@", 1)[1]
    if not host:
        return None
    cleaned = f"{parsed.scheme}://{host}{parsed.path}"
    if labels:
        cleaned = pseudonymise(cleaned, labels)
    if redact_contacts(cleaned) != cleaned:
        return None
    return cleaned


def build_handover_facts(
    session: Session,
    deal_id: UUID,
    labels: dict[str, str] | None = None,
) -> HandoverFacts:
    """Extract facts for a deal handover pack from locked contract and milestone rows."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")

    if deal.locked_version_id is None:
        raise ContractError("There is no unfinished work to hand over")

    locked_version = session.get(DealVersion, deal.locked_version_id)
    if locked_version is None:
        raise ContractError("There is no unfinished work to hand over")

    if labels is None:
        labels = role_labels(session, deal)

    contract_deal = deal_from_content(locked_version.content)
    contract_milestones = {pos: cm for pos, cm in enumerate(contract_deal.milestones, start=1)}

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_id)
        .order_by(MilestoneRow.position.asc())
    )
    milestones = list(session.execute(stmt).scalars().all())

    agreed: list[dict[str, Any]] = []
    delivered: list[dict[str, Any]] = []
    left: list[dict[str, Any]] = []
    files_shared: list[dict[str, Any]] = []
    files_withheld: list[dict[str, Any]] = []
    links_shared: list[str] = []

    currency_str = deal.currency.value if hasattr(deal.currency, "value") else str(deal.currency)
    withheld_note = "Shared only if the freelancer agrees or an admin decides (clause 7)."

    for m in milestones:
        cm = contract_milestones.get(m.position)
        cm_title = cm.title if cm is not None else m.title
        cm_done_when = list(cm.done_when) if cm is not None else list(m.done_when)
        due_date_str = (
            m.due_date.isoformat() if hasattr(m.due_date, "isoformat") else str(m.due_date)
        )

        agreed.append(
            {
                "position": m.position,
                "title": redact_contacts(pseudonymise(cm_title, labels)),
                "done_when": [redact_contacts(pseudonymise(dw, labels)) for dw in cm_done_when],
                "price": m.price_amount,
                "currency": currency_str,
                "due_date": due_date_str,
            }
        )

        sub_stmt = (
            select(SubmissionRow)
            .options(selectinload(SubmissionRow.files))
            .where(
                SubmissionRow.deal_id == deal_id,
                SubmissionRow.milestone_id == m.id,
            )
            .order_by(SubmissionRow.round.desc())
            .limit(1)
        )
        latest_sub = session.execute(sub_stmt).scalar_one_or_none()

        status_str = m.status.value if hasattr(m.status, "value") else str(m.status)
        is_paid = status_str == "paid" or m.status == MilestoneStatus.PAID
        is_refunded = status_str == "refunded" or m.status == MilestoneStatus.REFUNDED

        delivered.append(
            {
                "position": m.position,
                "status": status_str,
                "latest_round": latest_sub.round if latest_sub is not None else None,
                "paid": is_paid,
            }
        )

        if not is_paid and not is_refunded:
            is_held = m.status in (
                MilestoneStatus.FUNDED,
                MilestoneStatus.SUBMITTED,
                MilestoneStatus.REVISION,
                MilestoneStatus.DISPUTED,
                MilestoneStatus.GHOSTED,
            ) or status_str in ("funded", "submitted", "revision", "disputed", "ghosted")
            held_amount = m.price_amount if is_held else 0
            left.append(
                {
                    "position": m.position,
                    "title": redact_contacts(pseudonymise(m.title, labels)),
                    "status": status_str,
                    "held_amount": held_amount,
                }
            )

        if is_paid and latest_sub is not None:
            for f in latest_sub.files:
                text_status_str = (
                    f.text_status.value if hasattr(f.text_status, "value") else str(f.text_status)
                )
                files_shared.append(
                    {
                        "position": m.position,
                        "filename": redact_contacts(pseudonymise(f.filename, labels)),
                        "sha256": f.sha256,
                        "size_bytes": f.size_bytes,
                        "text_status": text_status_str,
                    }
                )

        if not is_paid and latest_sub is not None:
            files_withheld.append(
                {
                    "position": m.position,
                    "file_count": len(latest_sub.files),
                    "note": withheld_note,
                }
            )

        if is_paid and latest_sub is not None and latest_sub.links:
            for raw_link in latest_sub.links:
                cleaned = _clean_shared_link(raw_link, labels=labels)
                if cleaned is not None:
                    links_shared.append(cleaned)

    held_total = sum(item["held_amount"] for item in left)

    return HandoverFacts(
        agreed=agreed,
        delivered=delivered,
        left=left,
        files_shared=files_shared,
        files_withheld=files_withheld,
        links_shared=links_shared,
        held_total=held_total,
        currency=currency_str,
    )


def format_handover_facts(facts: HandoverFacts) -> str:
    """Format handover facts into a <facts> XML block for the AI model."""
    lines: list[str] = []

    withheld_map = {fw["position"]: fw["file_count"] for fw in facts.files_withheld}
    shared_map: dict[int, int] = {}
    for fs in facts.files_shared:
        pos = fs["position"]
        shared_map[pos] = shared_map.get(pos, 0) + 1

    for d in facts.delivered:
        pos = d["position"]
        status = d["status"]
        latest_round = d.get("latest_round")
        paid = d.get("paid", False)

        round_part = f", round {latest_round}" if latest_round is not None else ""
        paid_part = ", paid" if paid else ", not paid"

        files_part = ""
        if pos in withheld_map:
            cnt = withheld_map[pos]
            files_part = f"; {cnt} {'file' if cnt == 1 else 'files'} withheld"
        elif pos in shared_map:
            cnt = shared_map[pos]
            files_part = f"; {cnt} {'file' if cnt == 1 else 'files'} shared"

        lines.append(f"M{pos}: {status}{round_part}{paid_part}{files_part}")

    formatted_held = format_money(facts.held_total, Currency(facts.currency))
    lines.append(f"Total amount still held: {formatted_held}.")

    content = "\n".join(lines)
    neutralized = re.sub(r"</facts>", "</facts_>", content, flags=re.IGNORECASE)
    return f"<facts>\n{neutralized}\n</facts>"
