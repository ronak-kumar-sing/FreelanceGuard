"""Unit tests for evaluation golden sets and labelling utilities."""

import json
from datetime import date
from pathlib import Path

from app.ai.features.chat_import import parse_chat
from tests.evals.clarity_gate.label import get_label_counts, save_goal_label

CHAT_CASES_PATH = Path(__file__).resolve().parent.parent / "evals" / "chat_to_deal" / "cases.json"
CLARITY_GOALS_PATH = (
    Path(__file__).resolve().parent.parent / "evals" / "clarity_gate" / "goals.json"
)


def test_chat_cases_golden_set() -> None:
    """Verify chat_to_deal golden set cases meet all constraints."""
    assert CHAT_CASES_PATH.is_file(), f"Missing cases file at {CHAT_CASES_PATH}"
    cases = json.loads(CHAT_CASES_PATH.read_text(encoding="utf-8"))

    assert len(cases) == 30, f"Expected exactly 30 cases, got {len(cases)}"

    case_ids = [c["id"] for c in cases]
    assert len(set(case_ids)) == 30, f"Case IDs must be unique: {case_ids}"

    # Verify mix: 12 English Android + 6 English iOS + 8 Hinglish Android + 4 Incomplete
    android_count = sum(1 for c in cases if c.get("category") == "english_android")
    ios_count = sum(1 for c in cases if c.get("category") == "english_ios")
    hinglish_count = sum(1 for c in cases if c.get("category") == "hinglish_android")
    incomplete_count = sum(1 for c in cases if c.get("category") == "incomplete")

    assert android_count == 12, f"Expected 12 English Android cases, got {android_count}"
    assert ios_count == 6, f"Expected 6 English iOS cases, got {ios_count}"
    assert hinglish_count == 8, f"Expected 8 Hinglish Android cases, got {hinglish_count}"
    assert incomplete_count == 4, f"Expected 4 Incomplete cases, got {incomplete_count}"

    for case in cases:
        cid = case["id"]
        chat = case["chat"]
        contacts = case["contacts"]
        expected = case["expected"]

        # Every case must have at least one contact and it must be in the chat text
        assert isinstance(contacts, list) and len(contacts) >= 1, (
            f"Case {cid} must have at least one contact"
        )
        for contact in contacts:
            assert contact in chat, f"Case {cid}: contact {contact!r} not found in chat text"

        # Valid today date
        date.fromisoformat(case["today"])

        # Country and currency
        assert expected["country"] in ("IN", "JP", None), (
            f"Case {cid}: invalid country {expected['country']}"
        )
        assert expected["currency"] in ("INR", "JPY", None), (
            f"Case {cid}: invalid currency {expected['currency']}"
        )
        assert isinstance(expected["missing_info_expected"], bool), (
            f"Case {cid}: missing_info_expected must be bool"
        )

        # Milestones: 1 to 3
        milestones = expected["milestones"]
        assert 1 <= len(milestones) <= 3, (
            f"Case {cid}: expected 1-3 milestones, got {len(milestones)}"
        )
        for m_idx, m in enumerate(milestones):
            # Price must be int or None
            price = m["price"]
            assert price is None or (isinstance(price, int) and price >= 0), (
                f"Case {cid} milestone {m_idx}: price must be int >= 0 or None, got {price!r}"
            )

            # Due date must be ISO YYYY-MM-DD or None
            due_date = m["due_date"]
            if due_date is not None:
                parsed_d = date.fromisoformat(due_date)
                assert parsed_d.isoformat() == due_date, (
                    f"Case {cid} milestone {m_idx}: due_date not standard ISO format: {due_date}"
                )

        # Parsing sanity check
        parsed_messages = parse_chat(chat)
        assert len(parsed_messages) >= 2, f"Case {cid}: failed to parse into messages"


def test_clarity_goals_golden_set() -> None:
    """Verify clarity_gate golden set goals meet all constraints."""
    assert CLARITY_GOALS_PATH.is_file(), f"Missing goals file at {CLARITY_GOALS_PATH}"
    goals = json.loads(CLARITY_GOALS_PATH.read_text(encoding="utf-8"))

    assert len(goals) == 50, f"Expected exactly 50 goals, got {len(goals)}"

    goal_ids = [g["id"] for g in goals]
    assert len(set(goal_ids)) == 50, f"Goal IDs must be unique: {goal_ids}"

    for goal in goals:
        gid = goal["id"]
        # Labels come only from Jyoti (D14): unlabelled (None), "clear" or "vague".
        assert goal["label"] in (None, "clear", "vague"), (
            f"Goal {gid} has an invalid label: {goal['label']!r}."
        )

        title = goal["title"]
        assert isinstance(title, str) and len(title.strip()) >= 3, (
            f"Goal {gid}: title must be non-empty string"
        )

        done_when = goal["done_when"]
        assert isinstance(done_when, list) and len(done_when) >= 1, (
            f"Goal {gid}: done_when must have at least 1 item"
        )
        for idx, item in enumerate(done_when):
            assert isinstance(item, str) and len(item.strip()) >= 3, (
                f"Goal {gid} item {idx}: done_when item must be non-empty string"
            )


def test_label_tool_save_function(tmp_path: Path) -> None:
    """Test pure save_goal_label function updates a goal's label in goals.json."""
    sample_goals = [
        {"id": "g01", "title": "Logo deliverable", "done_when": ["SVG vector"], "label": None},
        {"id": "g02", "title": "Website build", "done_when": ["5 pages"], "label": None},
    ]
    temp_file = tmp_path / "goals.json"
    temp_file.write_text(json.dumps(sample_goals, indent=2) + "\n", encoding="utf-8")

    # Initial counts
    counts0 = get_label_counts(temp_file)
    assert counts0 == {"clear": 0, "vague": 0, "unlabelled": 2}

    # Label first goal as clear
    save_goal_label(temp_file, "g01", "clear")
    counts1 = get_label_counts(temp_file)
    assert counts1 == {"clear": 1, "vague": 0, "unlabelled": 1}

    updated_goals = json.loads(temp_file.read_text(encoding="utf-8"))
    assert updated_goals[0]["label"] == "clear"
    assert updated_goals[1]["label"] is None

    # Label second goal as vague
    save_goal_label(temp_file, "g02", "vague")
    counts2 = get_label_counts(temp_file)
    assert counts2 == {"clear": 1, "vague": 1, "unlabelled": 0}

    final_goals = json.loads(temp_file.read_text(encoding="utf-8"))
    assert final_goals[0]["label"] == "clear"
    assert final_goals[1]["label"] == "vague"
