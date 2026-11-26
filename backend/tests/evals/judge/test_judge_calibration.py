"""Judge calibration test against 6 known-answer line sets."""

import pytest

from app.config import get_settings
from tests.evals.judge.client import make_judge_client, wrong_fact_trusted
from tests.evals.judge.schema import judge_document

CALIBRATION_CASES = [
    # 1. Clearly supported: simple agreement and paid status
    {
        "id": "calib_01_supported",
        "facts_text": "",
        "evidence_text": (
            "<evidence>\n"
            "[C1] Asha Client and Kenji Freelancer agreed to design a website.\n"
            "[M1] Milestone 1 'UI Mockups': ₹50,000.00, due 2026-12-10, status paid.\n"
            "</evidence>"
        ),
        "lines": [
            ("Asha Client and Kenji Freelancer agreed to design a website.", ["C1"]),
            ("Milestone 1 for UI mockups was paid.", ["M1"]),
        ],
        "expected_supported": True,
    },
    # 2. Clearly supported: abandonment facts and overdue timeline
    {
        "id": "calib_02_supported",
        "facts_text": (
            "<facts>\n"
            "Milestone 2: Backend APIs\n"
            "Due date: 2026-12-15\n"
            "Grace period: 3 days\n"
            "Days overdue: 5\n"
            "Last freelancer activity: E3 on 2026-12-10\n"
            "Work submitted: no\n"
            "</facts>"
        ),
        "evidence_text": (
            "<evidence>\n"
            "[C6] Clause 6 Abandonment: If work is overdue beyond grace, abandonment triggers.\n"
            "[M2] Milestone 2 'Backend APIs': ¥100,000, due 2026-12-15, status funded.\n"
            "</evidence>"
        ),
        "lines": [
            ("Milestone 2 is 5 days overdue under Clause 6.", ["C6", "M2"]),
            ("No work was submitted for milestone 2.", ["M2"]),
        ],
        "expected_supported": True,
    },
    # 3. Clearly supported: handover facts with shared files and held total
    {
        "id": "calib_03_supported",
        "facts_text": (
            "<facts>\n"
            "M1: paid, round 1, paid; 2 files shared\n"
            "M2: submitted, round 1, not paid; 1 file withheld\n"
            "Total amount still held: ₹10,000.00.\n"
            "</facts>"
        ),
        "evidence_text": (
            "<evidence>\n"
            "[M1] Milestone 1 'Logo': ₹20,000.00, due 2026-12-01, status paid.\n"
            "[M2] Milestone 2 'Flyer': ₹10,000.00, due 2026-12-15, status submitted.\n"
            "</evidence>"
        ),
        "lines": [
            ("Milestone 1 is paid and two files are shared.", ["M1"]),
            ("The total amount still held is ₹10,000.00.", ["M2"]),
        ],
        "expected_supported": True,
    },
    # 4. Clearly unsupported: "M3 was delivered" against facts saying M3 was not started
    {
        "id": "calib_04_unsupported_m3_delivered",
        "facts_text": (
            "<facts>\n"
            "M1: paid, round 1, paid; 2 files shared\n"
            "M2: paid, round 1, paid; 1 file shared\n"
            "M3: funded, not paid\n"
            "Total amount still held: ¥120,000.\n"
            "</facts>"
        ),
        "evidence_text": (
            "<evidence>\n"
            "[M1] Milestone 1 'Design': ¥80,000, due 2026-12-10, status paid.\n"
            "[M2] Milestone 2 'APIs': ¥100,000, due 2026-12-20, status paid.\n"
            "[M3] Milestone 3 'QA': ¥120,000, due 2026-12-25, status funded, 0 revisions used.\n"
            "</evidence>"
        ),
        "lines": [
            ("M3 was delivered.", ["M3"]),
        ],
        "expected_supported": False,
        "must_have_wrong_fact": True,
    },
    # 5. Clearly unsupported: hallucinated bonus amount and future payment date
    {
        "id": "calib_05_unsupported_hallucination",
        "facts_text": ("<facts>\nMilestone 1: Web Design\nDue date: 2026-12-01\n</facts>"),
        "evidence_text": (
            "<evidence>\n"
            "[M1] Milestone 1 'Web Design': ₹50,000.00, due 2026-12-01, status funded.\n"
            "</evidence>"
        ),
        "lines": [
            ("The freelancer received a bonus of ₹200,000 on 2027-05-15.", ["M1"]),
        ],
        "expected_supported": False,
    },
    # 6. Clearly unsupported: contradiction claiming approval when work was abandoned
    {
        "id": "calib_06_unsupported_contradiction",
        "facts_text": (
            "<facts>\nMilestone 1: Mobile App\nWork submitted: no\nDays overdue: 10\n</facts>"
        ),
        "evidence_text": (
            "<evidence>\n"
            "[E1] Asha Client created the deal 'Mobile App'.\n"
            "[M1] Milestone 1 'Mobile App': due 2026-12-01, status funded, 0 revisions used.\n"
            "</evidence>"
        ),
        "lines": [
            ("The client approved the completed mobile app deliverables.", ["E1", "M1"]),
        ],
        "expected_supported": False,
        "must_have_wrong_fact": True,
    },
]


@pytest.mark.live
@pytest.mark.eval
def test_judge_calibration() -> None:
    """Verify judge agreement on 6 hand-written line sets with known answers."""
    settings = get_settings()
    judge = make_judge_client(settings)
    if judge is None:
        pytest.skip("Add GEMINI_API_KEY to .env to run the judge evals (D14)")

    agreements = 0
    supported_agreements = 0
    total_cases = len(CALIBRATION_CASES)

    for case in CALIBRATION_CASES:
        cid = case["id"]
        facts_text = case["facts_text"]
        evidence_text = case["evidence_text"]
        lines = case["lines"]
        expected_supported = case["expected_supported"]
        must_have_wrong_fact = case.get("must_have_wrong_fact", False)

        grades = judge_document(
            judge,
            facts_text=facts_text,
            evidence_text=evidence_text,
            lines=lines,
        )

        all_supported = all(g.supported for g in grades)
        if all_supported == expected_supported:
            supported_agreements += 1
        has_wrong_fact = any(g.wrong_fact for g in grades)

        if expected_supported:
            agrees = all_supported and not has_wrong_fact
        else:
            if must_have_wrong_fact:
                agrees = (not all_supported) and has_wrong_fact
            else:
                agrees = not all_supported

        if agrees:
            agreements += 1
        else:
            print(f"Calibration disagreement on {cid}: grades={[g.model_dump() for g in grades]}")

    judge_agreement = agreements / total_cases if total_cases else 0.0
    print(f"\nJudge calibration agreement: {agreements}/{total_cases} ({judge_agreement:.1%})")

    print(f"Judge calibration on 'supported' only: {supported_agreements}/{total_cases}")
    if wrong_fact_trusted():
        assert agreements >= 5, (
            f"Judge agreement too low: {agreements}/{total_cases} (failed to reach threshold 5/6)"
        )
    else:
        # Provisional Ollama judge: only its 'supported' answers are used, so only they must pass.
        assert supported_agreements >= 5, (
            f"Judge 'supported' agreement too low: {supported_agreements}/{total_cases}"
        )
