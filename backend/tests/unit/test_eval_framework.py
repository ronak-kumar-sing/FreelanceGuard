"""Unit tests for the eval framework and report generator."""

import json
from pathlib import Path

import pytest

from tests.evals.build_report import generate_report, main
from tests.evals.framework import FEATURES, EvalResult, load_results, save_result


def test_save_result_writes_valid_json_with_every_field(tmp_path: Path) -> None:
    result = EvalResult(
        feature="rescue_match",
        metrics={"hit@3": 1.0, "mrr": 0.98},
        primary="hit@3",
        n_cases=30,
        model="ollama/qwen3:4b",
        prompt_version="v1",
        judge_model="gemini-2.0-flash",
        notes="test run notes",
        failures=[{"case_id": "case_1", "reason": "filter eliminated valid candidate"}],
    )

    out_file = save_result(result, results_dir=tmp_path)
    assert out_file == tmp_path / "rescue_match.json"
    assert out_file.exists()

    raw_text = out_file.read_text(encoding="utf-8")
    assert raw_text.endswith("\n")

    data = json.loads(raw_text)
    expected_fields = {
        "feature",
        "metrics",
        "primary",
        "n_cases",
        "model",
        "prompt_version",
        "judge_model",
        "notes",
        "failures",
        "run_at",
        "git_sha",
    }
    assert set(data.keys()) == expected_fields
    assert data["feature"] == "rescue_match"
    assert data["metrics"] == {"hit@3": 1.0, "mrr": 0.98}
    assert data["primary"] == "hit@3"
    assert data["n_cases"] == 30
    assert data["model"] == "ollama/qwen3:4b"
    assert data["prompt_version"] == "v1"
    assert data["judge_model"] == "gemini-2.0-flash"
    assert data["notes"] == "test run notes"
    assert data["failures"] == [
        {"case_id": "case_1", "reason": "filter eliminated valid candidate"}
    ]
    assert isinstance(data["run_at"], str) and len(data["run_at"]) > 10
    assert isinstance(data["git_sha"], str) and len(data["git_sha"]) > 0


def test_unknown_feature_raises_value_error(tmp_path: Path) -> None:
    result = EvalResult(
        feature="unsupported_feature_key",
        metrics={"acc": 0.95},
        primary="acc",
        n_cases=10,
        model="test-model",
        prompt_version=None,
    )
    with pytest.raises(ValueError, match="Unknown feature"):
        save_result(result, results_dir=tmp_path)


def test_primary_not_in_metrics_raises_value_error(tmp_path: Path) -> None:
    result = EvalResult(
        feature="rescue_match",
        metrics={"mrr": 0.8},
        primary="hit@3",
        n_cases=10,
        model="test-model",
        prompt_version=None,
    )
    with pytest.raises(ValueError, match="Primary metric"):
        save_result(result, results_dir=tmp_path)


def test_nan_or_non_finite_metric_raises_value_error(tmp_path: Path) -> None:
    for bad_val in [float("nan"), float("inf"), float("-inf"), True]:
        result = EvalResult(
            feature="rescue_match",
            metrics={"hit@3": bad_val},  # type: ignore[dict-item]
            primary="hit@3",
            n_cases=10,
            model="test-model",
            prompt_version=None,
        )
        with pytest.raises(ValueError, match="finite number"):
            save_result(result, results_dir=tmp_path)


def test_failures_is_cut_to_50(tmp_path: Path) -> None:
    many_failures = [{"case_id": f"case_{i}", "reason": f"error {i}"} for i in range(80)]
    result = EvalResult(
        feature="rescue_match",
        metrics={"hit@3": 0.2},
        primary="hit@3",
        n_cases=80,
        model="test-model",
        prompt_version=None,
        failures=many_failures,
    )
    assert len(result.failures) == 50
    assert result.failures[0]["case_id"] == "case_0"
    assert result.failures[49]["case_id"] == "case_49"

    out_file = save_result(result, results_dir=tmp_path)
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert len(data["failures"]) == 50
    assert data["failures"][0]["case_id"] == "case_0"
    assert data["failures"][49]["case_id"] == "case_49"


def test_load_results_handles_missing_dir_and_entries(tmp_path: Path) -> None:
    missing_dir = tmp_path / "does_not_exist"
    assert load_results(missing_dir) == {}

    result = EvalResult(
        feature="deal_assistant",
        metrics={"precision": 0.9},
        primary="precision",
        n_cases=15,
        model="ollama/qwen3:4b",
        prompt_version="v1",
    )
    save_result(result, results_dir=tmp_path)
    loaded = load_results(tmp_path)
    assert "deal_assistant" in loaded
    assert loaded["deal_assistant"]["n_cases"] == 15


def test_report_builder_lists_all_12_features_and_counts_measured(tmp_path: Path) -> None:
    results_dir = tmp_path / "results"
    out_path = tmp_path / "docs" / "EVALS.md"

    # Step 1: 0 measured features
    written_path = main(results_dir=results_dir, out_path=out_path)
    assert written_path == out_path
    assert out_path.exists()

    report_text = out_path.read_text(encoding="utf-8")
    for display_name in FEATURES.values():
        assert display_name in report_text
    assert report_text.count("not measured yet") == len(FEATURES)
    assert len(FEATURES) == 12

    last_line = report_text.strip().splitlines()[-1]
    assert last_line == "Gate 2: 0 of 12 features measured."

    # Step 2: 2 measured features
    save_result(
        EvalResult(
            feature="rescue_match",
            metrics={"hit@3": 1.0, "mrr": 0.95},
            primary="hit@3",
            n_cases=30,
            model="ollama/qwen3-embedding:0.6b",
            prompt_version=None,
            notes="ranking only; no LLM. Easy set: filters leave 1-2 profiles in 16 cases.",
            failures=[],
        ),
        results_dir=results_dir,
    )
    save_result(
        EvalResult(
            feature="clarity_gate",
            metrics={"f1": 0.9234},
            primary="f1",
            n_cases=50,
            model="ollama/qwen3:4b",
            prompt_version="v2",
            judge_model="gemini-2.0-flash",
            failures=[{"case_id": "case_9", "reason": "vague wording missed"}],
        ),
        results_dir=results_dir,
    )

    main(results_dir=results_dir, out_path=out_path)
    updated_report = out_path.read_text(encoding="utf-8")

    assert updated_report.count("not measured yet") == 10
    updated_last_line = updated_report.strip().splitlines()[-1]
    assert updated_last_line == "Gate 2: 2 of 12 features measured."

    # Scores formatted to 3 decimals
    assert "1.000" in updated_report
    assert "0.923" in updated_report

    # Table rows
    assert "| Rescue Match | hit@3 | 1.000 | 30 | ollama/qwen3-embedding:0.6b | — |" in (
        updated_report
    )
    assert "| Clarity Gate | f1 | 0.923 | 50 | ollama/qwen3:4b | v2 |" in updated_report

    # Details section
    assert "## Details" in updated_report
    assert "### Rescue Match" in updated_report
    assert "- hit@3: 1.000" in updated_report
    assert "- mrr: 0.950" in updated_report
    assert (
        "- Notes: ranking only; no LLM. Easy set: filters leave 1-2 profiles in 16 cases."
        in updated_report
    )
    assert "- Failures (first 10): none" in updated_report

    assert "### Clarity Gate" in updated_report
    assert "- f1: 0.923" in updated_report
    assert "- Judge model: gemini-2.0-flash" in updated_report
    assert "- Failures (first 10): case_9: vague wording missed" in updated_report


def test_generate_report_directly() -> None:
    results: dict[str, dict] = {}
    content = generate_report(results)
    assert content.startswith("# FreelanceGuard evals\n")
    assert "Gate 2: 0 of 12 features measured.\n" in content
