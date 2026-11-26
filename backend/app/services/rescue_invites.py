"""Rescue invites service for DealGuard candidates."""

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any, Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AiDocumentRow,
    FreelancerProfileRow,
    MilestoneRow,
    RescueInviteRow,
    RescueRequestRow,
    User,
)
from app.db.models import Deal as DealRow
from app.domain.ai_document import AiDocumentKind
from app.domain.deal import MilestoneStatus
from app.domain.injection import scan_injection
from app.domain.rescue import InviteStatus, RescueStatus
from app.services.contracts import AccessDenied, ContractError
from app.services.events import append_event
from app.services.handover import (
    assert_no_private_details,
    build_handover_facts,
    name_parts,
)

logger = logging.getLogger(__name__)

INVITE_DAYS: Final = 3
MAX_INVITES: Final = 3


def build_private_brief(session: Session, rescue: RescueRequestRow) -> dict[str, Any]:
    """Build private brief for candidate freelancers without revealing client identity."""
    skills = list(rescue.role.get("skills", []))

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == rescue.deal_id)
        .order_by(MilestoneRow.position.asc())
    )
    db_milestones = {m.position: m for m in session.execute(stmt).scalars().all()}

    milestones: list[dict[str, Any]] = []
    for m in rescue.role.get("milestones", []):
        if not m.get("movable", True):
            continue
        clean_title_lines = [
            line for line in str(m.get("title", "")).splitlines() if not scan_injection(line)
        ]
        clean_title = "\n".join(clean_title_lines)

        clean_done_when: list[str] = []
        for dw in m.get("done_when", []):
            for line in str(dw).splitlines():
                if not scan_injection(line):
                    clean_done_when.append(line)

        m_row = db_milestones.get(m.get("position"))
        if m_row is None or m_row.status in (MilestoneStatus.DRAFT, MilestoneStatus.REFUNDED):
            status_str = "not started"
        elif m_row.status == MilestoneStatus.SUBMITTED:
            status_str = "delivered, not paid"
        else:
            status_str = "started"

        milestones.append(
            {
                "position": m.get("position"),
                "title": clean_title,
                "done_when": clean_done_when,
                "status": status_str,
            }
        )

    facts = build_handover_facts(session, rescue.deal_id)
    paid_count = sum(1 for d in facts.delivered if d.get("paid"))
    files_after_confirm = len(facts.files_shared)

    doc_stmt = (
        select(AiDocumentRow)
        .where(
            AiDocumentRow.deal_id == rescue.deal_id,
            AiDocumentRow.kind == AiDocumentKind.HANDOVER_PACK,
        )
        .order_by(AiDocumentRow.created_at.desc())
        .limit(1)
    )
    doc = session.execute(doc_stmt).scalar_one_or_none()

    summary_lines: list[str] = []
    if doc is not None and isinstance(doc.content, dict):
        if doc.content.get("summary_available") is True:
            for item in doc.content.get("summary", []):
                if isinstance(item, dict) and "text" in item:
                    summary_lines.append(str(item["text"]))
                elif isinstance(item, str):
                    summary_lines.append(item)

    brief: dict[str, Any] = {
        "skills": skills,
        "milestones": milestones,
        "budget_left": int(rescue.role.get("budget_left", 0)),
        "currency": str(rescue.role.get("currency", "JPY")),
        "deadline": str(rescue.role.get("deadline", "")),
        "delivered": {
            "paid_milestones": paid_count,
            "files_after_confirm": files_after_confirm,
        },
        "summary": summary_lines,
        "note": (
            "The client's name, contact details and files are shared only "
            "after you accept and the client confirms."
        ),
    }

    deal = session.get(DealRow, rescue.deal_id)
    names_to_check: list[str] = []
    if deal is not None:
        client_user = session.get(User, deal.client_id)
        if client_user is not None and client_user.display_name:
            names_to_check.extend(name_parts(client_user.display_name))
        freelancer_user = session.get(User, deal.freelancer_id)
        if freelancer_user is not None and freelancer_user.display_name:
            names_to_check.extend(name_parts(freelancer_user.display_name))

    assert_no_private_details(brief, names=names_to_check)
    return brief


def create_invites(
    session: Session,
    deal_id: UUID,
    rescue_id: UUID,
    *,
    user_id: UUID,
    ranks: list[int],
    now: datetime,
) -> list[RescueInviteRow]:
    """Create rescue invites for selected candidate ranks."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")

    if user_id != deal.client_id:
        raise AccessDenied("Only the client can send invites")

    rescue = session.get(RescueRequestRow, rescue_id)
    if rescue is None or rescue.deal_id != deal_id:
        raise LookupError("Rescue request not found")

    if rescue.status != RescueStatus.MATCHED:
        raise ContractError("Rescue request must be matched to send invites")

    if not ranks:
        raise ContractError("At least one rank must be invited")

    if len(ranks) != len(set(ranks)):
        raise ContractError("Ranks must be unique")

    if len(ranks) > MAX_INVITES:
        raise ContractError("Cannot invite more than 3 candidates at once")

    stmt = select(RescueInviteRow).where(RescueInviteRow.rescue_id == rescue_id)
    existing_invites = list(session.execute(stmt).scalars().all())

    for inv in existing_invites:
        if inv.status == InviteStatus.INVITED and inv.expires_at <= now:
            inv.status = InviteStatus.EXPIRED

    session.flush()

    active_invites = [
        inv
        for inv in existing_invites
        if inv.status not in (InviteStatus.DECLINED, InviteStatus.EXPIRED, InviteStatus.WITHDRAWN)
    ]
    if len(active_invites) + len(ranks) > MAX_INVITES:
        raise ContractError("Maximum of 3 active invites per rescue allowed")

    candidates_by_rank = {c["rank"]: c for c in (rescue.candidates or [])}
    candidates_to_invite: list[tuple[int, dict[str, Any], UUID]] = []

    for rank in ranks:
        cand = candidates_by_rank.get(rank)
        if cand is None:
            raise ContractError(f"Candidate with rank {rank} not found in rescue")

        cand_user_id = UUID(str(cand["user_id"]))

        profile = session.get(FreelancerProfileRow, cand_user_id)
        if profile is None or not profile.open_to_rescue:
            raise ContractError(f"Candidate rank {rank} is no longer open to rescue")

        if cand_user_id in (deal.client_id, deal.freelancer_id):
            raise ContractError(f"Candidate rank {rank} is a party to the deal")

        if any(inv.freelancer_id == cand_user_id for inv in existing_invites):
            raise ContractError(f"Candidate rank {rank} has already been invited to this rescue")

        candidates_to_invite.append((rank, cand, cand_user_id))

    brief = build_private_brief(session, rescue)
    expires_at = now + timedelta(days=INVITE_DAYS)

    new_invites: list[RescueInviteRow] = []
    for rank, cand, cand_user_id in candidates_to_invite:
        invite = RescueInviteRow(
            id=uuid.uuid4(),
            rescue_id=rescue.id,
            deal_id=deal.id,
            freelancer_id=cand_user_id,
            rank=rank,
            status=InviteStatus.INVITED,
            brief=dict(brief),
            expires_at=expires_at,
            answered_at=None,
            created_at=now,
        )
        invite.headline = cand.get("headline", "")
        invite.skills = list(cand.get("skills", []))
        invite.display_name = None
        session.add(invite)
        new_invites.append(invite)

    session.flush()

    append_event(
        session,
        deal.id,
        "rescue_invited",
        {
            "rescue_id": str(rescue.id),
            "invites": len(new_invites),
        },
        actor_id=user_id,
    )
    return new_invites


def list_my_invites(
    session: Session,
    *,
    user_id: UUID,
    now: datetime,
) -> list[RescueInviteRow]:
    """Retrieve all invites for the authenticated freelancer, newest first."""
    stmt = (
        select(RescueInviteRow)
        .where(RescueInviteRow.freelancer_id == user_id)
        .order_by(RescueInviteRow.created_at.desc())
    )
    invites = list(session.execute(stmt).scalars().all())

    for inv in invites:
        if inv.status == InviteStatus.INVITED and inv.expires_at <= now:
            inv.status = InviteStatus.EXPIRED

    session.flush()

    for inv in invites:
        if inv.status == InviteStatus.ACCEPTED:
            deal = session.get(DealRow, inv.deal_id)
            client_name = ""
            if deal is not None:
                client = session.get(User, deal.client_id)
                client_name = client.display_name if client else ""
            inv.revealed = {
                "deal_title": deal.title if deal else "",
                "client_display_name": client_name,
            }
        else:
            inv.revealed = None

    return invites


def answer_invite(
    session: Session,
    invite_id: UUID,
    *,
    user_id: UUID,
    accept: bool,
    now: datetime,
) -> RescueInviteRow:
    """Answer a rescue invite by accepting or declining it."""
    invite = session.get(RescueInviteRow, invite_id)
    if invite is None or invite.freelancer_id != user_id:
        raise LookupError("Invite not found")

    if invite.status == InviteStatus.INVITED and invite.expires_at <= now:
        invite.status = InviteStatus.EXPIRED
        session.flush()
        raise ContractError("This invite can no longer be answered")

    if invite.status != InviteStatus.INVITED:
        raise ContractError("This invite can no longer be answered")

    invite.status = InviteStatus.ACCEPTED if accept else InviteStatus.DECLINED
    invite.answered_at = now

    append_event(
        session,
        invite.deal_id,
        "rescue_invite_answered",
        {
            "invite_id": str(invite.id),
            "accepted": accept,
        },
        actor_id=user_id,
    )

    if accept:
        deal = session.get(DealRow, invite.deal_id)
        client_name = ""
        if deal is not None:
            client = session.get(User, deal.client_id)
            client_name = client.display_name if client else ""
        invite.revealed = {
            "deal_title": deal.title if deal else "",
            "client_display_name": client_name,
        }
    else:
        invite.revealed = None

    session.flush()
    return invite


def withdraw_invite(
    session: Session,
    deal_id: UUID,
    invite_id: UUID,
    *,
    user_id: UUID,
    now: datetime,
) -> RescueInviteRow:
    """Withdraw an invited rescue invite by the client."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")

    if user_id != deal.client_id:
        raise AccessDenied("Only the client can withdraw an invite")

    invite = session.get(RescueInviteRow, invite_id)
    if invite is None or invite.deal_id != deal_id:
        raise LookupError("Invite not found")

    if invite.status == InviteStatus.INVITED and invite.expires_at <= now:
        invite.status = InviteStatus.EXPIRED
        session.flush()
        raise ContractError("Only invited invites can be withdrawn")

    if invite.status != InviteStatus.INVITED:
        raise ContractError("Only invited invites can be withdrawn")

    invite.status = InviteStatus.WITHDRAWN

    rescue = session.get(RescueRequestRow, invite.rescue_id)
    cand = None
    if rescue is not None and rescue.candidates:
        cand = next(
            (
                c
                for c in rescue.candidates
                if c.get("rank") == invite.rank or c.get("user_id") == str(invite.freelancer_id)
            ),
            None,
        )
    invite.headline = cand.get("headline", "") if cand else ""
    invite.skills = list(cand.get("skills", [])) if cand else []
    invite.display_name = None

    session.flush()
    return invite


def list_rescue_invites(
    session: Session,
    deal_id: UUID,
    rescue_id: UUID,
    *,
    user_id: UUID,
    now: datetime,
) -> list[RescueInviteRow]:
    """List all invites for a rescue request from the client's perspective."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")

    if user_id != deal.client_id:
        raise AccessDenied("Only the client can view rescue invites")

    rescue = session.get(RescueRequestRow, rescue_id)
    if rescue is None or rescue.deal_id != deal_id:
        raise LookupError("Rescue request not found")

    stmt = (
        select(RescueInviteRow)
        .where(RescueInviteRow.rescue_id == rescue_id)
        .order_by(RescueInviteRow.rank.asc())
    )
    invites = list(session.execute(stmt).scalars().all())

    for inv in invites:
        if inv.status == InviteStatus.INVITED and inv.expires_at <= now:
            inv.status = InviteStatus.EXPIRED

    session.flush()

    candidates_by_rank = {c["rank"]: c for c in (rescue.candidates or [])}
    candidates_by_uid = {str(c["user_id"]): c for c in (rescue.candidates or [])}

    for inv in invites:
        cand = candidates_by_rank.get(inv.rank) or candidates_by_uid.get(str(inv.freelancer_id))
        inv.headline = cand.get("headline", "") if cand else ""
        inv.skills = list(cand.get("skills", [])) if cand else []
        if inv.status == InviteStatus.ACCEPTED:
            user = session.get(User, inv.freelancer_id)
            inv.display_name = user.display_name if user else None
        else:
            inv.display_name = None

    return invites
