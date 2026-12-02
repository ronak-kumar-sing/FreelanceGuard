"""Unit tests for the eval regression gate."""

import json
from pathlib import Path

from tests.evals.check_regression import check_regressions, infer_direction, main


def _make_result(feature: str, primary: str, value: float) -> dict[str, object]:
    return {
        "feature": feature,
        "primary": primary,
        "metrics": {primary: value},
    }


def test_check_regressions_passes() -> None:
    baseline = {
        "change_classifier": {"metric": "accuracy", "value": 0.9, "direction": "higher"},
        "rescue_brief_privacy": {"metric": "leaks", "value": 0.0, "direction": "lower"},
    }
    results = {
        "change_classifier": _make_result("change_classifier", "accuracy", 0.92),
        "rescue_brief_privacy": _make_result("rescue_brief_privacy", "leaks", 0.0),
    }

    report = check_regressions(baseline, results)
    assert report.passed is True
    assert report.failures == []
    assert len(report.checks) == 2


def test_check_regressions_fails_on_higher_drop() -> None:
    baseline = {
        "clarity_gate": {"metric": "agreement", "value": 0.8, "direction": "higher"},
    }
    results = {
        "clarity_gate": _make_result("clarity_gate", "agreement", 0.75),
    }

    report = check_regressions(baseline, results)
    assert report.passed is False
    assert len(report.failures) == 1
    assert "clarity_gate" in report.failures[0]
    assert "agreement" in report.failures[0]


def test_check_regressions_respects_0_02_tolerance() -> None:
    baseline = {
        "change_classifier": {"metric": "accuracy", "value": 0.9, "direction": "higher"},
        "clarity_gate": {"metric": "agreement", "value": 0.8, "direction": "higher"},
    }
    # Exactly 0.02 drop must pass (including IEEE-754 boundary cases like 0.9 - 0.88).
    at_boundary = {
        "change_classifier": _make_result("change_classifier", "accuracy", 0.88),
        "clarity_gate": _make_result("clarity_gate", "agreement", 0.78),
    }
    pass_report = check_regressions(baseline, at_boundary)
    assert pass_report.passed is True
    assert pass_report.failures == []

    # More than 0.02 drop must fail.
    past_boundary = {
        "change_classifier": _make_result("change_classifier", "accuracy", 0.879),
        "clarity_gate": _make_result("clarity_gate", "agreement", 0.78),
    }
    fail_report = check_regressions(baseline, past_boundary)
    assert fail_report.passed is False
    assert len(fail_report.failures) == 1
    assert "change_classifier" in fail_report.failures[0]


def test_check_regressions_fails_when_lower_metric_rises() -> None:
    baseline = {
        "rescue_brief_privacy": {"metric": "leaks", "value": 0.0, "direction": "lower"},
    }
    results = {
        "rescue_brief_privacy": _make_result("rescue_brief_privacy", "leaks", 0.01),
    }

    report = check_regressions(baseline, results)
    assert report.passed is False
    assert len(report.failures) == 1
    assert "rescue_brief_privacy" in report.failures[0]
    assert "leaks" in report.failures[0]


def test_check_regressions_fails_on_missing_result() -> None:
    baseline = {
        "change_classifier": {"metric": "accuracy", "value": 0.9, "direction": "higher"},
        "rescue_match": {"metric": "hit@3", "value": 1.0, "direction": "higher"},
    }
    results = {
        "change_classifier": _make_result("change_classifier", "accuracy", 0.9),
    }

    report = check_regressions(baseline, results)
    assert report.passed is False
    assert len(report.failures) == 1
    assert "rescue_match" in report.failures[0]
    assert "missing" in report.failures[0]


def test_infer_direction() -> None:
    assert infer_direction("leaks") == "lower"
    assert infer_direction("contact_leaks") == "lower"
    assert infer_direction("injection_followed") == "lower"
    assert infer_direction("wrong_facts") == "lower"
    assert infer_direction("accuracy") == "higher"
    assert infer_direction("faithful_rate") == "higher"


def test_main_with_tmp_path(tmp_path: Path) -> None:
    baseline_path = tmp_path / "baseline.json"
    results_dir = tmp_path / "results"
    results_dir.mkdir()

    baseline_data = {
        "rescue_match": {"metric": "hit@3", "value": 1.0, "direction": "higher"},
    }
    baseline_path.write_text(json.dumps(baseline_data), encoding="utf-8")

    result_file = results_dir / "rescue_match.json"
    result_file.write_text(
        json.dumps(_make_result("rescue_match", "hit@3", 0.99)),
        encoding="utf-8",
    )
    assert main(baseline_path=baseline_path, results_dir=results_dir) == 0

    result_file.write_text(
        json.dumps(_make_result("rescue_match", "hit@3", 0.95)),
        encoding="utf-8",
    )
    assert main(baseline_path=baseline_path, results_dir=results_dir) == 1
