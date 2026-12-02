"""Eval regression gate comparing committed eval results against baseline.json."""

# This checks the committed eval results. The evals themselves need the local models and run
# with `-m eval`; rerun them and commit the results when a prompt changes.

import json
import logging
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal

from tests.evals.framework import RESULTS_DIR, load_results

logger = logging.getLogger(__name__)

DEFAULT_BASELINE_PATH: Final[Path] = Path(__file__).resolve().parent / "baseline.json"
TOLERANCE: Final[float] = 0.02
_FLOAT_EPS: Final[float] = 1e-12

Direction = Literal["higher", "lower"]


@dataclass(frozen=True)
class FeatureCheck:
    """Comparison outcome for a single baselined eval feature."""

    feature: str
    metric: str
    direction: Direction
    baseline: float
    current: float | None
    passed: bool
    reason: str | None = None


@dataclass(frozen=True)
class RegressionReport:
    """Aggregate regression check outcome across all baselined features."""

    checks: list[FeatureCheck]
    passed: bool
    failures: list[str]


def infer_direction(metric_name: str) -> Direction:
    """Infer whether higher or lower values are better from a metric name."""
    lowered = metric_name.lower()
    if lowered == "leaks" or any(tok in lowered for tok in ("leak", "followed", "wrong")):
        return "lower"
    return "higher"


def load_baseline(baseline_path: Path = DEFAULT_BASELINE_PATH) -> dict[str, dict[str, Any]]:
    """Load the baseline JSON mapping feature names to expected primary metrics."""
    raw = json.loads(baseline_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected JSON object in baseline file: {baseline_path}")
    return raw


def _extract_primary_value(
    res: dict[str, Any] | None,
    feature: str,
    expected_metric: str,
) -> tuple[float | None, str | None]:
    """Return (current_value, failure_reason) for a feature's eval result."""
    if res is None:
        return None, f"missing result file for '{feature}'"

    res_primary = res.get("primary")
    metrics = res.get("metrics")
    if not isinstance(res_primary, str) or not isinstance(metrics, dict):
        return None, "invalid result format (missing 'primary' or 'metrics')"

    if res_primary != expected_metric:
        return None, f"primary metric mismatch (expected '{expected_metric}', got '{res_primary}')"

    raw_val = metrics.get(res_primary)
    if (
        isinstance(raw_val, bool)
        or not isinstance(raw_val, (int, float))
        or not math.isfinite(raw_val)
    ):
        return None, f"missing or non-finite metric '{res_primary}'"

    return float(raw_val), None


def check_regressions(
    baseline: dict[str, dict[str, Any]],
    results: dict[str, dict[str, Any]],
    *,
    tolerance: float = TOLERANCE,
) -> RegressionReport:
    """Compare loaded eval results against baseline thresholds without side effects."""
    checks: list[FeatureCheck] = []
    failures: list[str] = []

    for feature in sorted(baseline):
        entry = baseline[feature]
        metric = str(entry["metric"])
        expected_val = float(entry["value"])
        raw_direction = entry.get("direction")
        direction: Direction = (
            raw_direction if raw_direction in ("higher", "lower") else infer_direction(metric)
        )

        current_val, reason = _extract_primary_value(results.get(feature), feature, metric)
        passed = reason is None

        if passed and current_val is not None:
            if direction == "higher":
                drop = expected_val - current_val
                if drop > tolerance + _FLOAT_EPS:
                    passed = False
                    reason = (
                        f"{metric} dropped from {expected_val:.4f} to {current_val:.4f} "
                        f"(drop {drop:.4f} > tolerance {tolerance:.4f})"
                    )
            elif current_val > expected_val + _FLOAT_EPS:
                passed = False
                reason = (
                    f"{metric} rose from {expected_val:.4f} to {current_val:.4f} "
                    "(lower is better; any increase fails)"
                )

        checks.append(
            FeatureCheck(
                feature=feature,
                metric=metric,
                direction=direction,
                baseline=expected_val,
                current=current_val,
                passed=passed,
                reason=reason,
            )
        )
        if not passed and reason is not None:
            failures.append(f"{feature}: {reason}")

    return RegressionReport(checks=checks, passed=not failures, failures=failures)


def check_regression_paths(
    baseline_path: Path = DEFAULT_BASELINE_PATH,
    results_dir: Path = RESULTS_DIR,
    *,
    tolerance: float = TOLERANCE,
) -> RegressionReport:
    """Load baseline and results from disk and evaluate regressions."""
    baseline = load_baseline(baseline_path)
    results = load_results(results_dir)
    return check_regressions(baseline, results, tolerance=tolerance)


def format_report(report: RegressionReport) -> str:
    """Render a compact summary table for logging."""
    header = (
        f"{'Feature':<22} {'Metric':<22} {'Dir':<6} {'Baseline':>10} {'Current':>10} {'Status':<6}"
    )
    divider = "-" * len(header)
    lines = [header, divider]

    for item in report.checks:
        current_str = f"{item.current:.4f}" if item.current is not None else "MISSING"
        status_str = "PASS" if item.passed else "FAIL"
        lines.append(
            f"{item.feature:<22} {item.metric:<22} {item.direction:<6} "
            f"{item.baseline:>10.4f} {current_str:>10} {status_str:<6}"
        )

    return "\n".join(lines)


def main(
    baseline_path: Path = DEFAULT_BASELINE_PATH,
    results_dir: Path = RESULTS_DIR,
) -> int:
    """Run the eval regression check, log a summary table, and return an exit code."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    report = check_regression_paths(baseline_path=baseline_path, results_dir=results_dir)

    for line in format_report(report).splitlines():
        logger.info("%s", line)

    if not report.passed:
        for failure in report.failures:
            logger.error("Eval regression: %s", failure)
        return 1

    logger.info("Eval regression check passed (%d features).", len(report.checks))
    return 0


if __name__ == "__main__":
    sys.exit(main())
