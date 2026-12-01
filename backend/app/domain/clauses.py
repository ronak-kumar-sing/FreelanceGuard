"""Standard contract clauses and configurable terms for FreelanceGuard deals."""

from dataclasses import dataclass, fields
from enum import StrEnum

from app.domain.country import Country


class ClauseType(StrEnum):
    SCOPE = "scope"
    PAYMENT = "payment"
    REVISIONS = "revisions"
    COMMUNICATION = "communication"
    DEADLINES = "deadlines"
    ABANDONMENT = "abandonment"
    HANDOVER = "handover"
    DISPUTES = "disputes"
    REQUIRED_TERMS_JP = "required_terms_jp"


@dataclass(frozen=True, slots=True)
class ContractTerms:
    revisions_per_milestone: int = 3  # Maximum revisions included per milestone
    auto_release_days: int = 7  # Client silence after submission before payment release
    reply_within_working_days: int = 2  # Maximum working days to reply to messages
    check_in_every_days: int = 7  # Progress check-in frequency on long milestones
    abandonment_grace_days: int = 3  # Days of silence past due date before abandonment
    payment_due_max_days: int = 60  # Japan: maximum days to pay after receiving work

    def __post_init__(self) -> None:
        for field in fields(self):
            name = field.name
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive int")


@dataclass(frozen=True, slots=True)
class Clause:
    number: int
    type: ClauseType
    title: str
    text: str


def default_clauses(country: Country, terms: ContractTerms | None = None) -> tuple[Clause, ...]:
    if terms is None:
        terms = ContractTerms()

    clauses = [
        Clause(
            number=1,
            type=ClauseType.SCOPE,
            title="Scope",
            text='Milestones, each with a "done when" checklist.',
        ),
        Clause(
            number=2,
            type=ClauseType.PAYMENT,
            title="Payment",
            text=(
                "Each milestone is funded before work starts; paid when the client approves, "
                f"or automatically after {terms.auto_release_days} days without a review."
            ),
        ),
        Clause(
            number=3,
            type=ClauseType.REVISIONS,
            title="Revisions",
            text=(
                f"{terms.revisions_per_milestone} revisions per milestone; more is new work "
                "with a new price."
            ),
        ),
        Clause(
            number=4,
            type=ClauseType.COMMUNICATION,
            title="Communication",
            text=(
                f"Reply within {terms.reply_within_working_days} working days; on long milestones, "
                f"a progress check-in every {terms.check_in_every_days} days."
            ),
        ),
        Clause(
            number=5,
            type=ClauseType.DEADLINES,
            title="Deadlines",
            text="A due date for each milestone; extensions only through a new accepted version.",
        ),
        Clause(
            number=6,
            type=ClauseType.ABANDONMENT,
            title="Abandonment",
            text=(
                f"No work and no reply {terms.abandonment_grace_days} days after a due date "
                "counts as abandonment; the client may extend, replace the freelancer, or "
                "cancel and get the held money back."
            ),
        ),
        Clause(
            number=7,
            type=ClauseType.HANDOVER,
            title="Handover",
            text=(
                "Work from paid milestones belongs to the client; unpaid work is shared only if "
                "the freelancer agrees or an admin decides."
            ),
        ),
        Clause(
            number=8,
            type=ClauseType.DISPUTES,
            title="Disputes",
            text=(
                "Either side can open a dispute; the money freezes and an admin decides; both keep "
                "their legal rights outside FreelanceGuard."
            ),
        ),
    ]

    if country is Country.JP:
        clauses.append(
            Clause(
                number=9,
                type=ClauseType.REQUIRED_TERMS_JP,
                title="Required terms (Japan)",
                text=(
                    "The deal states scope, fee, payment method and a payment date within "
                    f"{terms.payment_due_max_days} days of receiving the work."
                ),
            )
        )

    return tuple(clauses)
