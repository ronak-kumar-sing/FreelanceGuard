"""Interactive CLI tool to label Clarity Gate goals."""

import json
from pathlib import Path


def save_goal_label(goals_path: Path, goal_id: str, label: str) -> None:
    """Save a label ('clear' or 'vague') for a given goal ID to goals_path."""
    goals = json.loads(goals_path.read_text(encoding="utf-8"))
    for goal in goals:
        if goal["id"] == goal_id:
            goal["label"] = label
            break
    goals_path.write_text(json.dumps(goals, indent=2) + "\n", encoding="utf-8")


def get_label_counts(goals_path: Path) -> dict[str, int]:
    """Return counts of clear, vague, and unlabelled goals in goals_path."""
    goals = json.loads(goals_path.read_text(encoding="utf-8"))
    clear_count = sum(1 for g in goals if g.get("label") == "clear")
    vague_count = sum(1 for g in goals if g.get("label") == "vague")
    unlabelled_count = sum(1 for g in goals if g.get("label") is None)
    return {
        "clear": clear_count,
        "vague": vague_count,
        "unlabelled": unlabelled_count,
    }


def run_labelling(goals_path: Path) -> None:
    """Run interactive terminal labelling session for unlabelled goals."""
    goals = json.loads(goals_path.read_text(encoding="utf-8"))
    for goal in goals:
        if goal.get("label") is not None:
            continue

        print(f"\n[{goal['id']}] {goal['title']}")
        print("Done when:")
        for item in goal.get("done_when", []):
            print(f"  - {item}")

        while True:
            try:
                ans = input("Clear (c) / Vague (v) / Skip (s) / Quit (q)? ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                ans = "q"

            if ans in ("c", "clear"):
                save_goal_label(goals_path, goal["id"], "clear")
                break
            if ans in ("v", "vague"):
                save_goal_label(goals_path, goal["id"], "vague")
                break
            if ans in ("s", "skip"):
                break
            if ans in ("q", "quit"):
                counts = get_label_counts(goals_path)
                print(
                    f"\nStopped. Clear: {counts['clear']}, Vague: {counts['vague']}, "
                    f"Unlabelled: {counts['unlabelled']}"
                )
                return
            print("Invalid input. Please enter c, v, s, or q.")

    counts = get_label_counts(goals_path)
    print(
        f"\nDone. Clear: {counts['clear']}, Vague: {counts['vague']}, "
        f"Unlabelled: {counts['unlabelled']}"
    )


if __name__ == "__main__":
    goals_file = Path(__file__).resolve().parent / "goals.json"
    run_labelling(goals_file)
