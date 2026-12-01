"""Evaluation framework for FreelanceGuard golden-set evaluations and result records."""

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

FEATURES: Final[dict[str, str]] = {
    "chat_to_deal": "Chat-to-Deal",
    "clarity_gate": "Clarity Gate",
    "change_classifier": "Change Request Classifier",
    "rulebook_check": "Rulebook Check",
    "evidence_pack": "Dispute Evidence Pack",
    "breach_notice": "Breach Notice",
    "handover_pack": "Handover Pack summary",
    "submission_checker": "Submission Checker",
    "deal_assistant": "Deal Assistant reminders",
    "rescue_role": "Rescue skills",
    "rescue_match": "Rescue Match",
    "rescue_brief_privacy": "Rescue brief privacy",
}

RESULTS_DIR: Final[Path] = Path(__file__).resolve().parent / "results"


@dataclass(frozen=True)
class EvalResult:
    feature: str  # one of FEATURES keys
    metrics: dict[str, float]  # e.g. {"hit@3": 1.0, "mrr": 0.98}
    primary: str  # which metric goes in the summary table
    n_cases: int
    model: str  # "ollama/qwen3:4b"
    prompt_version: str | None
    judge_model: str | None = None
    notes: str = ""
    failures: list[dict] = field(default_factory=list)  # [{"case_id", "reason"}], max 50 kept

    def __post_init__(self) -> None:
        if len(self.failures) > 50:
            object.__setattr__(self, "failures", list(self.failures[:50]))


def _find_git_dir(start: Path) -> Path | None:
    curr = start.resolve()
    for _ in range(10):
        candidate = curr / ".git"
        if candidate.exists():
            if candidate.is_dir():
                return candidate
            if candidate.is_file():
                try:
                    text = candidate.read_text(encoding="utf-8").strip()
                    if text.startswith("gitdir:"):
                        target = Path(text[7:].strip())
                        if not target.is_absolute():
                            target = (curr / target).resolve()
                        if target.is_dir():
                            return target
                except OSError:
                    pass
        if curr == curr.parent:
            break
        curr = curr.parent
    return None


def _get_git_sha(start_dir: Path | None = None) -> str:
    try:
        git_dir: Path | None = None
        if start_dir is not None:
            git_dir = _find_git_dir(start_dir)
        if git_dir is None:
            git_dir = _find_git_dir(Path(__file__).resolve().parent)
        if git_dir is None:
            return "unknown"

        head_file = git_dir / "HEAD"
        if not head_file.is_file():
            return "unknown"

        head_content = head_file.read_text(encoding="utf-8").strip()
        if head_content.startswith("ref:"):
            ref_rel = head_content[4:].strip()
            ref_file = git_dir / ref_rel
            if ref_file.is_file():
                commit_sha = ref_file.read_text(encoding="utf-8").strip()
            else:
                packed_refs_file = git_dir / "packed-refs"
                if packed_refs_file.is_file():
                    commit_sha = ""
                    for line in packed_refs_file.read_text(encoding="utf-8").splitlines():
                        line = line.strip()
                        if line and not line.startswith(("#", "^")):
                            parts = line.split()
                            if len(parts) >= 2 and parts[1] == ref_rel:
                                commit_sha = parts[0]
                                break
                    if not commit_sha:
                        return "unknown"
                else:
                    return "unknown"
        else:
            commit_sha = head_content

        commit_sha = commit_sha.strip()
        if len(commit_sha) >= 7 and all(c in "0123456789abcdefABCDEF" for c in commit_sha):
            return commit_sha[:7]
        return "unknown"
    except Exception:
        return "unknown"


def save_result(result: EvalResult, *, results_dir: Path = RESULTS_DIR) -> Path:
    if result.feature not in FEATURES:
        raise ValueError(
            f"Unknown feature '{result.feature}'. Must be one of: {list(FEATURES.keys())}"
        )
    if result.primary not in result.metrics:
        raise ValueError(
            f"Primary metric '{result.primary}' missing from metrics: {list(result.metrics.keys())}"
        )
    for metric_name, val in result.metrics.items():
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
            raise ValueError(f"Metric '{metric_name}' must be a finite number, got {val!r}")

    results_dir.mkdir(parents=True, exist_ok=True)
    out_file = results_dir / f"{result.feature}.json"

    data = asdict(result)
    data["failures"] = list(result.failures[:50])
    data["run_at"] = datetime.now(UTC).isoformat()
    data["git_sha"] = _get_git_sha(results_dir)

    json_str = json.dumps(data, indent=2, sort_keys=True) + "\n"
    out_file.write_text(json_str, encoding="utf-8")
    return out_file


def load_results(results_dir: Path = RESULTS_DIR) -> dict[str, dict]:
    if not results_dir.exists():
        return {}
    results: dict[str, dict] = {}
    for path in sorted(results_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            feature_name = data.get("feature", path.stem)
            results[feature_name] = data
        except (json.JSONDecodeError, OSError):
            continue
    return results
