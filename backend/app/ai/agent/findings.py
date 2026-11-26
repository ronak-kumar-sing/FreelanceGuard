"""Finding computation and proposal decision logic for deal assistant."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Deal as DealRow
from app.db.models import DealVersion, EventRow, MilestoneRow, SubmissionRow
from app.domain.contract import deal_from_content
from app.domain.deal import DealStatus, MilestoneStatus
from app.domain.state_machine import Actor
from app.services.breach import detect_abandonment
from app.services.contracts import role_in_deal


@dataclass(frozen=True, slots=True)
class Finding:
    """An individual actionable condition detected on a deal milestone."""

    code: str
    milestone_id: UUID | str
    position: int
    title: str
    numbers: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """Convert finding to JSON-safe dictionary for graph state and persistence."""
        return {
            "code": self.code,
            "milestone_id": str(self.milestone_id),
            "position": self.position,
            "title": self.title,
            "numbers": dict(self.numbers),
        }


def gather_findings(
    session: Session,
    deal_id: UUID | str,
    user_id: UUID | str,
    now: datetime,
) -> list[Finding]:
    """Gather actionable findings for a deal and user.

    Runs only for a locked deal; any other status gives [].
    """
    if isinstance(deal_id, str):
        deal_id = UUID(deal_id)
    if isinstance(user_id, str):
        user_id = UUID(user_id)

    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")

    if deal.status != DealStatus.LOCKED:
        return []

    if deal.locked_version_id is None:
        return []

    locked_version = session.get(DealVersion, deal.locked_version_id)
    if locked_version is None:
        return []

    contract_deal = deal_from_content(locked_version.content)
    terms = contract_deal.terms

    role = role_in_deal(session, deal, user_id)
    if role not in (Actor.CLIENT, Actor.FREELANCER):
        return []

    m_stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_id)
        .order_by(MilestoneRow.position.asc())
    )
    milestones = list(session.execute(m_stmt).scalars().all())

    today = now.astimezone(UTC).date() if now.tzinfo is not None else now.date()

    findings: list[Finding] = []

    if role == Actor.CLIENT:
        freelancer_event_stmt = (
            select(EventRow)
            .where(
                EventRow.deal_id == deal_id,
                EventRow.actor_id == deal.freelancer_id,
            )
            .order_by(EventRow.seq.desc())
            .limit(1)
        )
        last_ev = session.execute(freelancer_event_stmt).scalar_one_or_none()
        if last_ev is not None:
            ev_dt = (
                last_ev.created_at.astimezone(UTC)
                if last_ev.created_at.tzinfo is not None
                else last_ev.created_at.replace(tzinfo=UTC)
            )
            last_activity_date: date = ev_dt.date()
        else:
            deal_dt = (
                deal.created_at.astimezone(UTC)
                if deal.created_at.tzinfo is not None
                else deal.created_at.replace(tzinfo=UTC)
            )
            last_activity_date = deal_dt.date()

        days_silent = (today - last_activity_date).days

        for m in milestones:
            if m.status not in (MilestoneStatus.FUNDED, MilestoneStatus.REVISION):
                continue

            abandonment_facts = detect_abandonment(session, deal_id, m.id, now)
            if abandonment_facts is not None:
                findings.append(
                    Finding(
                        code="abandonment",
                        milestone_id=m.id,
                        position=m.position,
                        title=m.title,
                        numbers={"days_overdue": abandonment_facts.days_overdue},
                    )
                )

            if today > m.due_date and abandonment_facts is None:
                days_late = (today - m.due_date).days
                findings.append(
                    Finding(
                        code="overdue",
                        milestone_id=m.id,
                        position=m.position,
                        title=m.title,
                        numbers={
                            "days_late": days_late,
                            "due_date": m.due_date.isoformat(),
                        },
                    )
                )

            days_until_due = (m.due_date - today).days
            if 0 <= days_until_due <= 2:
                findings.append(
                    Finding(
                        code="due_soon",
                        milestone_id=m.id,
                        position=m.position,
                        title=m.title,
                        numbers={
                            "days_left": days_until_due,
                            "due_date": m.due_date.isoformat(),
                        },
                    )
                )

            if days_silent >= terms.check_in_every_days:
                findings.append(
                    Finding(
                        code="checkin_missed",
                        milestone_id=m.id,
                        position=m.position,
                        title=m.title,
                        numbers={
                            "days_silent": days_silent,
                            "check_in_every_days": terms.check_in_every_days,
                        },
                    )
                )

    elif role == Actor.FREELANCER:
        for m in milestones:
            if m.status != MilestoneStatus.SUBMITTED:
                continue

            sub_stmt = (
                select(SubmissionRow)
                .where(SubmissionRow.milestone_id == m.id)
                .order_by(SubmissionRow.round.desc(), SubmissionRow.created_at.desc())
                .limit(1)
            )
            sub = session.execute(sub_stmt).scalar_one_or_none()
            if sub is None:
                continue

            sub_dt = (
                sub.created_at.astimezone(UTC)
                if sub.created_at.tzinfo is not None
                else sub.created_at.replace(tzinfo=UTC)
            )
            sub_date = sub_dt.date()
            days_waiting = (today - sub_date).days

            if days_waiting >= 2:
                auto_release_date = sub_date + timedelta(days=terms.auto_release_days)
                findings.append(
                    Finding(
                        code="review_waiting",
                        milestone_id=m.id,
                        position=m.position,
                        title=m.title,
                        numbers={
                            "days_waiting": days_waiting,
                            "auto_release_on": auto_release_date.isoformat(),
                        },
                    )
                )

    return findings


class Proposal(dict[str, Any]):
    """A proposal for action generated from findings."""


def decide_proposals(
    findings: list[Finding | dict[str, Any]],
    role: Actor | str,
) -> list[Proposal]:
    """Decide proposals from findings based on role and priority rules.

    - A reminder for due_soon, overdue, checkin_missed (client role) and
      review_waiting (freelancer role).
    - At most one reminder per milestone, by priority overdue > checkin_missed > due_soon.
    - At most 3 proposals.
    - abandonment never gets a reminder.
    - Each proposal: {"id": "P1", "kind": "reminder", "finding_code",
      "milestone_id", "to": "freelancer"|"client"}
    """
    role_str = role.value if hasattr(role, "value") else str(role).lower()
    if role_str not in ("client", "freelancer"):
        return []

    client_priority = {
        "overdue": 1,
        "checkin_missed": 2,
        "due_soon": 3,
    }

    abandoned_milestone_ids = {
        str(item.milestone_id if hasattr(item, "milestone_id") else item["milestone_id"])
        for item in findings
        if (item.code if hasattr(item, "code") else item["code"]) == "abandonment"
    }

    milestone_findings: dict[str, list[tuple[str, int, str]]] = {}

    for item in findings:
        code = item.code if hasattr(item, "code") else item["code"]
        m_id = str(item.milestone_id if hasattr(item, "milestone_id") else item["milestone_id"])
        pos = item.position if hasattr(item, "position") else item.get("position", 0)
        title = item.title if hasattr(item, "title") else item.get("title", "")

        if m_id in abandoned_milestone_ids or code == "abandonment":
            continue

        if role_str == "client":
            if code in client_priority:
                milestone_findings.setdefault(m_id, []).append((code, pos, title))
        elif role_str == "freelancer":
            if code == "review_waiting":
                milestone_findings.setdefault(m_id, []).append((code, pos, title))

    selected_per_milestone: list[tuple[int, int, str, str]] = []

    for m_id, f_list in milestone_findings.items():
        if role_str == "client":
            best = min(f_list, key=lambda x: client_priority[x[0]])
            priority_rank = client_priority[best[0]]
            pos = best[1]
            code = best[0]
            selected_per_milestone.append((priority_rank, pos, m_id, code))
        else:
            best = f_list[0]
            pos = best[1]
            code = best[0]
            selected_per_milestone.append((1, pos, m_id, code))

    # Priority rank first, then milestone position
    selected_per_milestone.sort(key=lambda x: (x[0], x[1]))

    top_3 = selected_per_milestone[:3]
    to_target = "freelancer" if role_str == "client" else "client"

    proposals: list[Proposal] = []
    for idx, (_, _, m_id, code) in enumerate(top_3, start=1):
        proposals.append(
            Proposal(
                id=f"P{idx}",
                kind="reminder",
                finding_code=code,
                milestone_id=m_id,
                to=to_target,
            )
        )

    return proposals
