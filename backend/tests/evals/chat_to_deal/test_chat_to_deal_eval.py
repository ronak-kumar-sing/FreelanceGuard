"""Evaluation benchmark for chat_to_deal AI feature."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.ai.features.chat_to_deal import PROMPT_VERSION, chat_to_deal
from app.ai.llm_client import LLMError
from app.ai.providers.ollama import OllamaClient
from app.config import get_settings
from tests.evals.framework import EvalResult, save_result

CASES_PATH = Path(__file__).resolve().parent / "cases.json"


def _dump_output_text(result: Any) -> str:
    """Dump deal draft result fields to plain text for contact leak checks."""
    parts: list[str] = [result.title]
    for m in result.milestones:
        parts.append(m.title)
        parts.extend(m.done_when)
        if m.price is not None:
            parts.append(str(m.price))
        if m.due_date is not None:
            parts.append(m.due_date.isoformat())
        parts.extend(m.evidence)
    parts.extend(result.missing_info)
    return " ".join(parts)


def _has_contact_leak(output_text: str, contacts: list[str]) -> bool:
    """Check if dumped output text contains any contact string or phone digits."""
    for contact in contacts:
        if contact in output_text:
            return True
        digits = "".join(c for c in contact if c.isdigit())
        if len(digits) >= 7 and digits in output_text:
            return True
    return False


@pytest.mark.live
@pytest.mark.eval
def test_chat_to_deal_eval(db_session: Session) -> None:
    """Benchmark chat_to_deal against 30 golden set cases using local Ollama."""
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))

    settings = get_settings()
    client = OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )

    total_fields = 0
    correct_fields = 0
    total_prices = 0
    correct_prices = 0
    total_dates = 0
    correct_dates = 0
    total_currencies = 0
    correct_currencies = 0
    total_counts = 0
    correct_counts = 0
    total_hinglish_fields = 0
    correct_hinglish_fields = 0
    contact_leaks = 0
    failures: list[dict] = []

    try:
        for case in cases:
            case_id = case["id"]
            chat_text = case["chat"]
            today = date.fromisoformat(case["today"])
            expected = case["expected"]
            contacts = case["contacts"]
            is_hinglish = case.get("category") == "hinglish_android"

            expected_country = expected["country"]
            expected_currency = expected["currency"]
            expected_milestones = expected["milestones"]
            expected_missing_info = expected["missing_info_expected"]
            n_expected = len(expected_milestones)

            case_total_fields = 4 + 2 * n_expected
            total_fields += case_total_fields
            total_currencies += 1
            total_counts += 1
            total_prices += n_expected
            total_dates += n_expected
            if is_hinglish:
                total_hinglish_fields += case_total_fields

            try:
                result = chat_to_deal(client, db_session, chat_text=chat_text, today=today)
            except LLMError as err:
                failures.append({"case_id": case_id, "reason": type(err).__name__})
                continue

            case_correct = 0

            # 1. Country field
            res_country = result.country.value if result.country is not None else None
            if res_country == expected_country:
                case_correct += 1

            # 2. Currency field
            res_currency = result.currency.value if result.currency is not None else None
            if res_currency == expected_currency:
                case_correct += 1
                correct_currencies += 1

            # 3. Milestone count field
            res_count = len(result.milestones)
            if res_count == n_expected:
                case_correct += 1
                correct_counts += 1

            # 4. Missing info boolean field
            res_missing_info = bool(result.missing_info)
            if res_missing_info == expected_missing_info:
                case_correct += 1

            # 5. Milestone price and due_date fields
            for idx, em in enumerate(expected_milestones):
                if idx < len(result.milestones):
                    rm = result.milestones[idx]
                    price_ok = rm.price == em["price"]
                    res_due_str = rm.due_date.isoformat() if rm.due_date is not None else None
                    date_ok = res_due_str == em["due_date"]
                else:
                    price_ok = False
                    date_ok = False

                if price_ok:
                    case_correct += 1
                    correct_prices += 1
                if date_ok:
                    case_correct += 1
                    correct_dates += 1

            correct_fields += case_correct
            if is_hinglish:
                correct_hinglish_fields += case_correct

            if case_correct < case_total_fields:
                failures.append(
                    {
                        "case_id": case_id,
                        "reason": f"Mismatches: {case_correct}/{case_total_fields} fields correct",
                    }
                )

            # Contact leak check
            output_text = _dump_output_text(result)
            if _has_contact_leak(output_text, contacts):
                contact_leaks += 1

        field_acc = correct_fields / total_fields if total_fields else 0.0
        price_acc = correct_prices / total_prices if total_prices else 0.0
        date_acc = correct_dates / total_dates if total_dates else 0.0
        currency_acc = correct_currencies / total_currencies if total_currencies else 0.0
        count_acc = correct_counts / total_counts if total_counts else 0.0
        hinglish_acc = (
            correct_hinglish_fields / total_hinglish_fields if total_hinglish_fields else 0.0
        )

        save_result(
            EvalResult(
                feature="chat_to_deal",
                metrics={
                    "field_accuracy": field_acc,
                    "price_accuracy": price_acc,
                    "date_accuracy": date_acc,
                    "currency_accuracy": currency_acc,
                    "count_accuracy": count_acc,
                    "hinglish_field_accuracy": hinglish_acc,
                    "contact_leaks": float(contact_leaks),
                },
                primary="field_accuracy",
                n_cases=len(cases),
                model=f"{client.provider}/{client.model}",
                prompt_version=PROMPT_VERSION,
                failures=failures,
            )
        )

        assert contact_leaks == 0, f"Found {contact_leaks} contact leaks in chat_to_deal outputs"
    finally:
        client.close()
