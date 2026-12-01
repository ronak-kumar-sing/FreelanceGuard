"""Script to build docs/EVALS.md from test eval result records."""

import logging
from pathlib import Path
from typing import Final

from tests.evals.framework import FEATURES, RESULTS_DIR, load_results

REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[3]
DEFAULT_OUT_PATH: Final[Path] = REPO_ROOT / "docs" / "EVALS.md"


def generate_report(results: dict[str, dict]) -> str:
    lines: list[str] = [
        "# FreelanceGuard evals",
        "",
        "Built by `tests/evals/build_report.py` from `backend/tests/evals/results/*.json`.",
        "Do not edit by hand. Measured on fake data only (D14).",
        "",
        "| Feature | Main metric | Score | Cases | Model | Prompt | Measured |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]

    measured_count = 0
    measured_features: list[tuple[str, str, dict]] = []

    for key, display_name in FEATURES.items():
        if key in results:
            res = results[key]
            measured_count += 1
            measured_features.append((key, display_name, res))
            primary = res.get("primary", "")
            metrics = res.get("metrics", {})
            score_val = metrics.get(primary)
            if isinstance(score_val, (int, float)):
                score_str = f"{score_val:.3f}"
            else:
                score_str = str(score_val)
            cases_str = str(res.get("n_cases", "—"))
            model_str = str(res.get("model", "—"))
            prompt_str = str(res.get("prompt_version")) if res.get("prompt_version") else "—"
            run_at = res.get("run_at", "")[:10]
            git_sha = res.get("git_sha", "unknown")
            if run_at:
                measured_str = f"{run_at} ({git_sha})"
            elif git_sha != "unknown":
                measured_str = f"({git_sha})"
            else:
                measured_str = "—"
            lines.append(
                f"| {display_name} | {primary} | {score_str} | {cases_str} | "
                f"{model_str} | {prompt_str} | {measured_str} |"
            )
        else:
            lines.append(f"| {display_name} | — | not measured yet | — | — | — | — |")

    lines.append("")
    lines.append("## Details")

    for _key, display_name, res in measured_features:
        lines.append(f"### {display_name}")
        metrics = res.get("metrics", {})
        for m_name, m_val in metrics.items():
            if isinstance(m_val, (int, float)):
                lines.append(f"- {m_name}: {m_val:.3f}")
            else:
                lines.append(f"- {m_name}: {m_val}")
        if res.get("judge_model"):
            lines.append(f"- Judge model: {res['judge_model']}")
        notes = res.get("notes")
        if notes:
            lines.append(f"- Notes: {notes}")
        else:
            lines.append("- Notes: none")
        failures = res.get("failures", [])
        if not failures:
            lines.append("- Failures (first 10): none")
        else:
            failure_items = []
            for f in failures[:10]:
                case_id = f.get("case_id", "unknown")
                reason = f.get("reason")
                if reason:
                    failure_items.append(f"{case_id}: {reason}")
                else:
                    failure_items.append(str(case_id))
            lines.append(f"- Failures (first 10): {'; '.join(failure_items)}")
        lines.append("")

    if not measured_features:
        lines.append("")

    lines.append(f"Gate 2: {measured_count} of {len(FEATURES)} features measured.")
    return "\n".join(lines) + "\n"


def main(
    results_dir: Path = RESULTS_DIR,
    out_path: Path = DEFAULT_OUT_PATH,
) -> Path:
    results = load_results(results_dir)
    report_text = generate_report(results)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report_text, encoding="utf-8")
    return out_path


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logger = logging.getLogger(__name__)
    written_path = main()
    logger.info("Report written to %s", written_path)
