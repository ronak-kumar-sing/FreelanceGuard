"""Unit tests for decide_proposals logic and ranking."""

import uuid

from app.ai.agent.findings import Finding, decide_proposals
from app.domain.state_machine import Actor


def make_finding(code: str, milestone_id: str | None = None, position: int = 1) -> Finding:
    """Helper to create test Finding instance."""
    return Finding(
        code=code,
        milestone_id=milestone_id or str(uuid.uuid4()),
        position=position,
        title=f"Milestone {position}",
        numbers={},
    )


def test_priority_and_one_per_milestone_rules() -> None:
    """Priority order overdue > checkin_missed > due_soon yields exactly one
    proposal per milestone."""
    m1_id = str(uuid.uuid4())
    m2_id = str(uuid.uuid4())

    findings = [
        make_finding("due_soon", milestone_id=m1_id, position=1),
        make_finding("overdue", milestone_id=m1_id, position=1),
        make_finding("checkin_missed", milestone_id=m1_id, position=1),
        make_finding("due_soon", milestone_id=m2_id, position=2),
        make_finding("checkin_missed", milestone_id=m2_id, position=2),
    ]

    proposals = decide_proposals(findings, Actor.CLIENT)
    assert len(proposals) == 2

    p1 = next(p for p in proposals if p["milestone_id"] == m1_id)
    assert p1["finding_code"] == "overdue"
    assert p1["to"] == "freelancer"

    p2 = next(p for p in proposals if p["milestone_id"] == m2_id)
    assert p2["finding_code"] == "checkin_missed"
    assert p2["to"] == "freelancer"


def test_max_of_3_proposals() -> None:
    """At most 3 proposals are returned even if more milestones have findings."""
    findings = [make_finding("due_soon", position=i) for i in range(1, 6)]

    proposals = decide_proposals(findings, "client")
    assert len(proposals) == 3
    assert [p["id"] for p in proposals] == ["P1", "P2", "P3"]


def test_abandonment_gives_no_reminder() -> None:
    """Abandonment findings are excluded and never produce a reminder proposal."""
    findings = [
        make_finding("abandonment", position=1),
        make_finding("abandonment", position=2),
    ]

    proposals = decide_proposals(findings, Actor.CLIENT)
    assert len(proposals) == 0


def test_abandoned_milestone_gets_no_checkin_reminder() -> None:
    """Milestone with abandonment gets no reminder, even if checkin_missed is present."""
    m1_id = str(uuid.uuid4())
    m2_id = str(uuid.uuid4())

    findings = [
        make_finding("abandonment", milestone_id=m1_id, position=1),
        make_finding("checkin_missed", milestone_id=m1_id, position=1),
        make_finding("due_soon", milestone_id=m2_id, position=2),
    ]

    proposals = decide_proposals(findings, Actor.CLIENT)
    assert len(proposals) == 1
    assert proposals[0]["milestone_id"] == m2_id
    assert proposals[0]["finding_code"] == "due_soon"


def test_freelancer_role_only_gets_review_waiting() -> None:
    """Freelancer role only receives review_waiting reminders targeted to the client."""
    m1_id = str(uuid.uuid4())
    m2_id = str(uuid.uuid4())

    findings = [
        make_finding("overdue", milestone_id=m1_id, position=1),
        make_finding("checkin_missed", milestone_id=m1_id, position=1),
        make_finding("review_waiting", milestone_id=m2_id, position=2),
    ]

    proposals = decide_proposals(findings, Actor.FREELANCER)
    assert len(proposals) == 1
    assert proposals[0]["finding_code"] == "review_waiting"
    assert proposals[0]["milestone_id"] == m2_id
    assert proposals[0]["to"] == "client"
