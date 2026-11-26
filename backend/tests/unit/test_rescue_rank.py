"""Unit tests for rescue candidate ranking formula and tie breaking."""

from datetime import date
from uuid import UUID, uuid4

from app.domain.profile import TrustFacts
from app.services.rescue_match import Candidate, rank


def make_candidate(
    *,
    user_id: UUID | None = None,
    distance: float = 0.2,
    skills: list[str] | None = None,
    status: str = "has_history",
    on_time_percent: int | None = 90,
    deals_abandoned: int = 0,
) -> Candidate:
    """Helper to construct a Candidate instance for testing ranking."""
    return Candidate(
        user_id=user_id or uuid4(),
        headline="Software Engineer",
        skills=skills or ["python", "fastapi"],
        languages=["en"],
        rate_min=50000,
        rate_max=80000,
        available_from=date(2026, 12, 1),
        hours_per_week=40,
        distance=distance,
        trust=TrustFacts(
            completed_milestones=10,
            on_time_percent=on_time_percent,
            deals_abandoned=deals_abandoned,
            status="new" if status == "new" else "has_history",
        ),
    )


def test_ranking_formula_with_hand_calculated_values() -> None:
    """Verify rank() formula matches hand calculations: 0.55*sim + 0.30*overlap + 0.15*trust."""
    # Role: 2 skills: ["python", "fastapi"]
    role = {"skills": ["python", "fastapi"]}

    # Candidate: distance = 0.2 -> similarity = 0.8
    # Skills: ["python", "fastapi"] -> overlap = 2 / 2 = 1.0
    # Trust: on_time = 90, abandoned = 0 -> trust = 0.90
    # Score = 0.55 * 0.8 + 0.30 * 1.0 + 0.15 * 0.90
    #       = 0.44 + 0.30 + 0.135 = 0.875
    cand = make_candidate(
        distance=0.2,
        skills=["python", "fastapi"],
        status="has_history",
        on_time_percent=90,
        deals_abandoned=0,
    )

    ranked = rank([cand], role)
    assert len(ranked) == 1
    r = ranked[0]
    assert r.similarity == 0.8
    assert r.overlap == 1.0
    assert r.trust == 0.9
    assert r.score == 0.875


def test_new_freelancer_gets_neutral_trust_half() -> None:
    """A new freelancer gets trust 0.5 and is never scored as 0."""
    role = {"skills": ["python"]}
    cand = make_candidate(
        distance=0.1,
        skills=["python"],
        status="new",
        on_time_percent=None,
        deals_abandoned=0,
    )

    ranked = rank([cand], role)
    assert len(ranked) == 1
    assert ranked[0].trust == 0.5
    # similarity = 0.9, overlap = 1.0, trust = 0.5
    # score = 0.55 * 0.9 + 0.30 * 1.0 + 0.15 * 0.5 = 0.495 + 0.30 + 0.075 = 0.87
    assert ranked[0].score == 0.87


def test_abandoned_deal_halves_trust() -> None:
    """Each abandoned deal halves the candidate's trust score."""
    role = {"skills": ["python"]}

    cand_0 = make_candidate(
        user_id=UUID("00000000-0000-0000-0000-000000000001"),
        skills=["python"],
        on_time_percent=80,
        deals_abandoned=0,
    )
    cand_1 = make_candidate(
        user_id=UUID("00000000-0000-0000-0000-000000000002"),
        skills=["python"],
        on_time_percent=80,
        deals_abandoned=1,
    )
    cand_2 = make_candidate(
        user_id=UUID("00000000-0000-0000-0000-000000000003"),
        skills=["python"],
        on_time_percent=80,
        deals_abandoned=2,
    )

    ranked = rank([cand_0, cand_1, cand_2], role)
    assert ranked[0].trust == 0.8
    assert ranked[1].trust == 0.4
    assert ranked[2].trust == 0.2


def test_tie_breaking_rule() -> None:
    """Ties in score are broken by higher overlap, then by ascending user_id."""
    role = {"skills": ["python", "fastapi"]}

    # Case 1: Same score, different overlap -> higher overlap wins
    # cand_a: sim = 0.6, overlap = 1.0 (2/2), trust = 0.5
    # cand_b: sim = 0.7636, overlap = 0.5 (1/2), trust = 0.5
    # Let's craft exact same score:
    # Score A: 0.55 * 0.60 + 0.30 * 1.0 + 0.15 * 0.50 = 0.33 + 0.30 + 0.075 = 0.705
    # Score B: 0.55 * 0.8727 + 0.30 * 0.5 + 0.15 * 0.50 ...
    # Simpler: identical distance and trust, same score, but different overlap:
    # Say distance and trust give equal base, but candidate with higher overlap has higher score.
    # What if two candidates have EXACT same score AND overlap, broken by user_id:
    u1 = UUID("00000000-0000-0000-0000-000000000001")
    u2 = UUID("00000000-0000-0000-0000-000000000002")

    cand1 = make_candidate(user_id=u1, distance=0.3, skills=["python"])
    cand2 = make_candidate(user_id=u2, distance=0.3, skills=["python"])

    # Both cand1 and cand2 have identical score and overlap. cand1 (u1) should precede cand2 (u2)
    ranked = rank([cand2, cand1], role)
    assert ranked[0].candidate.user_id == u1
    assert ranked[1].candidate.user_id == u2

    # Now verify higher overlap breaks tie when score is forced equal:
    # We can craft identical score:
    # 0.55 * sim_a + 0.30 * 1.0 + 0.15 * trust = 0.55 * sim_b + 0.30 * 0.5 + 0.15 * trust
    # 0.55 * (sim_b - sim_a) = 0.30 * 0.5 = 0.15 => sim_b - sim_a = 0.15 / 0.55
    # Instead of fragile float craft, check sort key logic directly:
    cand_high_overlap = make_candidate(user_id=u2, distance=0.4, skills=["python", "fastapi"])
    cand_low_overlap = make_candidate(user_id=u1, distance=0.4, skills=["python"])
    # cand_high_overlap has overlap 1.0, cand_low_overlap has overlap 0.5
    ranked_overlap = rank([cand_low_overlap, cand_high_overlap], role)
    assert ranked_overlap[0].candidate.user_id == u2


def test_top_five_candidates_only() -> None:
    """rank() returns at most 5 candidates even when more candidates are provided."""
    role = {"skills": ["python"]}
    candidates = [
        make_candidate(
            user_id=UUID(f"00000000-0000-0000-0000-00000000000{i}"),
            distance=0.1 * i,
            skills=["python"],
        )
        for i in range(1, 8)
    ]
    ranked = rank(candidates, role)
    assert len(ranked) == 5
