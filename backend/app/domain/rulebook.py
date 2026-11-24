"""Rulebook domain models and contract compliance checks for DealGuard."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from app.domain.country import Country
from app.domain.deal import Deal
from app.domain.money import Currency, Money

JP_MAX_PAYMENT_DAYS: Final = 60


class CheckStatus(StrEnum):
    PASS = "pass"
    MISSING = "missing"  # a required term is absent or breaks the rule
    WARNING = "warning"  # DealGuard cannot fully check this


@dataclass(frozen=True, slots=True)
class RuleCheck:
    id: str  # "JP-PAYMENT-DATE"
    title: str  # "Payment date within 60 days"
    status: CheckStatus
    detail: str  # written by code, plain English, with the deal's numbers
    query: str  # retrieval query (English)
    expected_heading: str  # regex the right citation's heading must match (for evals)


def _format_fee(money: Money) -> str:
    """Format money for rule check details."""
    if hasattr(money, "format"):
        return str(money.format())  # type: ignore[no-any-return]
    if money.currency == Currency.JPY:
        return f"¥{money.amount:,}"
    if money.currency == Currency.INR:
        if money.amount % 100 == 0:
            return f"₹{money.amount // 100:,}"
        return f"₹{money.amount / 100:,.2f}"
    return f"{money.amount} {money.currency}"


def _run_jp_checks(deal: Deal) -> list[RuleCheck]:
    milestone_count = len(deal.milestones)
    plural_m = "milestones" if milestone_count != 1 else "milestone"

    # 1. JP-SCOPE
    has_scope = all(len(m.done_when) >= 1 for m in deal.milestones)
    scope_detail = (
        f"{milestone_count} {plural_m}, each with a 'done when' checklist."
        if has_scope
        else "Some milestones are missing a 'done when' checklist."
    )
    jp_scope = RuleCheck(
        id="JP-SCOPE",
        title="Details of the work in writing",
        status=CheckStatus.PASS if has_scope else CheckStatus.MISSING,
        detail=scope_detail,
        query="clearly indicate the details of the work to be performed in writing",
        expected_heading=r"^(Article 3\b|第3条)",
    )

    # 2. JP-FEE
    has_positive_fees = all(m.price.amount > 0 for m in deal.milestones)
    total_fee = deal.total_price()
    fee_detail = (
        f"Total {_format_fee(total_fee)} over {milestone_count} {plural_m}."
        if has_positive_fees
        else "Some milestones have zero or negative remuneration."
    )
    jp_fee = RuleCheck(
        id="JP-FEE",
        title="Remuneration amount",
        status=CheckStatus.PASS if has_positive_fees else CheckStatus.MISSING,
        detail=fee_detail,
        query="remuneration amount clearly indicated",
        expected_heading=r"^(Article 3\b|第3条)",
    )

    # 3. JP-PAYMENT-METHOD
    jp_payment_method = RuleCheck(
        id="JP-PAYMENT-METHOD",
        title="Payment method",
        status=CheckStatus.PASS,
        detail=(
            "Paid through DealGuard's held payment (clause 2): money is held before work starts."
        ),
        query="date of payment and other matters indicated in writing",
        expected_heading=r"^(Article 3\b|第3条)",
    )

    # 4. JP-PAYMENT-DATE
    due_days = deal.terms.payment_due_max_days
    auto_days = deal.terms.auto_release_days
    payment_date_ok = (due_days <= JP_MAX_PAYMENT_DAYS) and (auto_days <= due_days)

    if payment_date_ok:
        payment_date_detail = (
            f"Paid on approval, or automatically {auto_days} days after submission; "
            f"the contract limit is {due_days} days."
        )
    elif due_days > JP_MAX_PAYMENT_DAYS:
        payment_date_detail = (
            f"The contract allows {due_days} days to pay; "
            f"the Act allows at most {JP_MAX_PAYMENT_DAYS} days after receiving the work."
        )
    else:
        payment_date_detail = (
            f"Auto-release period ({auto_days} days) exceeds payment limit ({due_days} days); "
            f"the Act allows at most {JP_MAX_PAYMENT_DAYS} days."
        )

    jp_payment_date = RuleCheck(
        id="JP-PAYMENT-DATE",
        title="Payment date within 60 days",
        status=CheckStatus.PASS if payment_date_ok else CheckStatus.MISSING,
        detail=payment_date_detail,
        query="date of remuneration payment no later than 60 days from receiving the work",
        expected_heading=r"^(Article 4\b|第4条)",
    )

    # 5. JP-DELIVERY-DATE
    has_due_dates = all(m.due_date is not None for m in deal.milestones)
    due_dates_str = ", ".join(m.due_date.isoformat() for m in deal.milestones)
    delivery_detail = (
        f"Due dates: {due_dates_str}."
        if has_due_dates
        else "Some milestones are missing a due date."
    )
    jp_delivery_date = RuleCheck(
        id="JP-DELIVERY-DATE",
        title="Delivery date",
        status=CheckStatus.PASS if has_due_dates else CheckStatus.MISSING,
        detail=delivery_detail,
        query="date of delivery of the work",
        expected_heading=r"^(Article 3\b|第3条)",
    )

    # 6. JP-FTC-RULES
    jp_ftc_rules = RuleCheck(
        id="JP-FTC-RULES",
        title="Other matters in the Fair Trade Commission Rules",
        status=CheckStatus.WARNING,
        detail=(
            "Article 3 also requires 'other matters' set by the Rules of the Fair Trade "
            "Commission. DealGuard has not loaded those Rules yet, so check them yourself."
        ),
        query="other matters pursuant to the Rules of the Fair Trade Commission",
        expected_heading=r"^(Article 3\b|第3条)",
    )

    return [
        jp_scope,
        jp_fee,
        jp_payment_method,
        jp_payment_date,
        jp_delivery_date,
        jp_ftc_rules,
    ]


def _run_in_checks(deal: Deal) -> list[RuleCheck]:
    milestone_count = len(deal.milestones)
    plural_m = "milestones" if milestone_count != 1 else "milestone"

    # 1. IN-SCOPE
    has_scope = all(len(m.done_when) >= 1 for m in deal.milestones)
    scope_detail = (
        f"{milestone_count} {plural_m}, each with a 'done when' checklist."
        if has_scope
        else "Some milestones lack a 'done when' checklist."
    )
    in_scope = RuleCheck(
        id="IN-SCOPE",
        title="Certain scope",
        status=CheckStatus.PASS if has_scope else CheckStatus.MISSING,
        detail=scope_detail,
        query="agreement meaning not certain is void scope",
        expected_heading=r"^IN-1 ",
    )

    # 2. IN-FEE
    has_positive_fees = all(m.price.amount > 0 for m in deal.milestones)
    total_fee = deal.total_price()
    fee_detail = (
        f"Total {_format_fee(total_fee)} over {milestone_count} {plural_m}."
        if has_positive_fees
        else "Some milestones have zero or unagreed fee."
    )
    in_fee = RuleCheck(
        id="IN-FEE",
        title="Agreed fee",
        status=CheckStatus.PASS if has_positive_fees else CheckStatus.MISSING,
        detail=fee_detail,
        query="lawful consideration fee for the work",
        expected_heading=r"^IN-2 ",
    )

    # 3. IN-DUE-DATES
    has_due_dates = all(m.due_date is not None for m in deal.milestones)
    grace_days = deal.terms.abandonment_grace_days
    due_dates_ok = has_due_dates and (grace_days >= 1)
    due_dates_str = ", ".join(m.due_date.isoformat() for m in deal.milestones)
    plural_days = "days" if grace_days != 1 else "day"
    due_detail = (
        f"Due dates: {due_dates_str}; "
        f"clause 6 abandonment grace period is {grace_days} {plural_days}."
        if due_dates_ok
        else "Some milestones lack due dates or abandonment grace days are not set."
    )
    in_due_dates = RuleCheck(
        id="IN-DUE-DATES",
        title="Due dates and missed deadlines",
        status=CheckStatus.PASS if due_dates_ok else CheckStatus.MISSING,
        detail=due_detail,
        query="failure to perform at the specified time time of the essence",
        expected_heading=r"^IN-3 ",
    )

    # 4. IN-CHANGES
    in_changes = RuleCheck(
        id="IN-CHANGES",
        title="Changes only by agreement",
        status=CheckStatus.PASS,
        detail="A locked contract changes only through a new accepted version.",
        query="alter the contract by agreement new contract",
        expected_heading=r"^IN-4 ",
    )

    # 5. IN-REMEDIES
    in_remedies = RuleCheck(
        id="IN-REMEDIES",
        title="Agreed remedies for a breach",
        status=CheckStatus.PASS,
        detail=(
            "Remedies for abandonment are agreed in clause 6; DealGuard adds no penalty amounts."
        ),
        query="compensation for breach of contract penalty",
        expected_heading=r"^IN-5 ",
    )

    return [
        in_scope,
        in_fee,
        in_due_dates,
        in_changes,
        in_remedies,
    ]


def run_rule_checks(deal: Deal) -> list[RuleCheck]:
    """Run legal and good practice rule checks on a deal according to its jurisdiction."""
    match deal.country:
        case Country.JP:
            return _run_jp_checks(deal)
        case Country.IN:
            return _run_in_checks(deal)
        case _:
            raise ValueError(f"Unsupported country for rule checks: {deal.country}")
