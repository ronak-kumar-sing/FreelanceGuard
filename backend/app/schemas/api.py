"""API request and response schemas for FreelanceGuard."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AgentDraftRow,
    AiDocumentRow,
    AssistantRunRow,
    ChangeRequestRow,
    DealVersion,
    EmailOutboxRow,
    EventRow,
    FreelancerProfileRow,
    McpTokenRow,
    MilestoneRow,
    RescueInviteRow,
    RescueRequestRow,
    SubmissionFileRow,
    SubmissionRow,
    User,
)
from app.db.models import Deal as DealRow
from app.domain.agent_draft import DraftKind, DraftSource, DraftStatus
from app.domain.ai_document import AiDocumentKind, AiDocumentStatus
from app.domain.assistant import AssistantRunStatus
from app.domain.change_request import ChangeLabel, ChangeRequestStatus
from app.domain.country import Country
from app.domain.deal import DealStatus, MilestoneStatus
from app.domain.ledger import AccountKind, AccountRef
from app.domain.money import Currency
from app.domain.profile import TrustFacts
from app.domain.rescue import InviteStatus, RescueStatus, RoleSkills
from app.domain.state_machine import Action
from app.domain.submission import TextStatus
from app.schemas.deal import DealIn, PriceInt
from app.services.ai_usage import FeatureUsage, UsageSummary, format_micro_usd
from app.services.ledger_service import account_balance


class CreateDealIn(DealIn):
    """Schema for creating a deal specifying freelancer ID."""

    freelancer_id: UUID


class AcceptIn(BaseModel):
    """Schema for accepting a proposed deal version."""

    content_hash: str


class TopUpIn(BaseModel):
    """Schema for topping up client funds for a deal."""

    amount: PriceInt


class ActionIn(BaseModel):
    """Schema for requesting a milestone state transition action."""

    action: Action


class VersionOut(BaseModel):
    """Schema representing a contract version."""

    number: int
    content_hash: str
    content: dict[str, Any]
    proposed_by_id: UUID
    proposed_at: datetime
    client_accepted_at: datetime | None
    freelancer_accepted_at: datetime | None

    @classmethod
    def from_row(cls, row: DealVersion) -> "VersionOut":
        """Create a VersionOut schema from a DealVersion model."""
        return cls(
            number=row.number,
            content_hash=row.content_hash,
            content=row.content,
            proposed_by_id=row.proposed_by_id,
            proposed_at=row.proposed_at,
            client_accepted_at=row.client_accepted_at,
            freelancer_accepted_at=row.freelancer_accepted_at,
        )


class MilestoneStateOut(BaseModel):
    """Schema representing live milestone state within a deal."""

    id: UUID
    position: int
    title: str
    price: int
    due_date: date
    status: MilestoneStatus
    revisions_used: int
    has_submission: bool

    @classmethod
    def from_row(cls, row: MilestoneRow) -> "MilestoneStateOut":
        """Create a MilestoneStateOut schema from a MilestoneRow model."""
        return cls(
            id=row.id,
            position=row.position,
            title=row.title,
            price=row.price_amount,
            due_date=row.due_date,
            status=row.status,
            revisions_used=row.revisions_used,
            has_submission=row.has_submission,
        )


class DealDetailOut(BaseModel):
    """Detailed deal schema including latest version and milestone deliverables."""

    id: UUID
    title: str
    country: Country
    currency: Currency
    status: DealStatus
    client_id: UUID
    freelancer_id: UUID
    latest_version: VersionOut
    locked_version_number: int | None
    milestones: list[MilestoneStateOut]
    total_price: int

    @classmethod
    def from_deal(cls, session: Session, deal: DealRow) -> "DealDetailOut":
        """Build DealDetailOut from a DealRow and database session."""
        stmt = (
            select(DealVersion)
            .where(DealVersion.deal_id == deal.id)
            .order_by(DealVersion.number.desc())
            .limit(1)
        )
        latest_version = session.execute(stmt).scalar_one()

        locked_version_number: int | None = None
        if deal.locked_version_id is not None:
            locked_v = session.get(DealVersion, deal.locked_version_id)
            if locked_v is not None:
                locked_version_number = locked_v.number

        milestones: list[MilestoneStateOut] = []
        if deal.status != DealStatus.DRAFT:
            m_stmt = (
                select(MilestoneRow)
                .where(MilestoneRow.deal_id == deal.id)
                .order_by(MilestoneRow.position.asc())
            )
            milestones = [
                MilestoneStateOut.from_row(m) for m in session.execute(m_stmt).scalars().all()
            ]

        raw_milestones = latest_version.content.get("milestones", [])
        total_price = sum(
            int(m["price"]) for m in raw_milestones if isinstance(m, dict) and "price" in m
        )

        return cls(
            id=deal.id,
            title=deal.title,
            country=deal.country,
            currency=deal.currency,
            status=deal.status,
            client_id=deal.client_id,
            freelancer_id=deal.freelancer_id,
            latest_version=VersionOut.from_row(latest_version),
            locked_version_number=locked_version_number,
            milestones=milestones,
            total_price=total_price,
        )


class BalancesOut(BaseModel):
    """Account balances for a deal across wallets and escrow."""

    currency: Currency
    client_wallet: int | None
    freelancer_wallet: int | None
    escrow: dict[UUID, int]

    def for_viewer(self, deal: DealRow, user_id: UUID) -> "BalancesOut":
        """Hide the other side's wallet, which holds money from all of their deals.

        The caller must already have checked that the user may see this deal. An admin
        is neither side and sees both.
        """
        if user_id == deal.client_id:
            return self.model_copy(update={"freelancer_wallet": None})
        if user_id == deal.freelancer_id:
            return self.model_copy(update={"client_wallet": None})
        return self

    @classmethod
    def from_deal(cls, session: Session, deal: DealRow) -> "BalancesOut":
        """Calculate balances for client, freelancer, and escrow accounts in a deal."""
        cw = account_balance(
            session,
            AccountRef(AccountKind.CLIENT_WALLET, owner_id=deal.client_id),
            deal.currency,
        )
        fw = account_balance(
            session,
            AccountRef(AccountKind.FREELANCER_WALLET, owner_id=deal.freelancer_id),
            deal.currency,
        )
        m_stmt = (
            select(MilestoneRow)
            .where(MilestoneRow.deal_id == deal.id)
            .order_by(MilestoneRow.position.asc())
        )
        milestones = session.execute(m_stmt).scalars().all()
        escrow = {
            m.id: account_balance(
                session,
                AccountRef(AccountKind.ESCROW, milestone_id=m.id),
                deal.currency,
            )
            for m in milestones
        }
        return cls(
            currency=deal.currency,
            client_wallet=cw,
            freelancer_wallet=fw,
            escrow=escrow,
        )


class EventOut(BaseModel):
    """Cryptographic audit chain event schema."""

    seq: int
    event_type: str
    payload: dict[str, Any]
    actor_id: UUID | None
    prev_hash: str
    hash: str
    created_at: datetime

    @classmethod
    def from_row(cls, row: EventRow) -> "EventOut":
        """Create an EventOut schema from an EventRow database model."""
        return cls(
            seq=row.seq,
            event_type=row.event_type,
            payload=row.payload,
            actor_id=row.actor_id,
            prev_hash=row.prev_hash,
            hash=row.hash,
            created_at=row.created_at,
        )


class ChatToDealIn(BaseModel):
    """Schema for chat text input to generate a draft deal."""

    chat_text: str = Field(max_length=60_000)


class ChatDraftMilestoneOut(BaseModel):
    """Draft milestone deliverable returned by the chat-to-deal pipeline."""

    title: str
    done_when: list[str]
    price: int | None = None
    due_date: date | None = None
    evidence: list[str] = Field(default_factory=list)


DraftMilestoneOut = ChatDraftMilestoneOut


class ChatDraftOut(BaseModel):
    """Draft contract deal produced from freelance chat export."""

    title: str
    country: Country | None
    currency: Currency | None
    milestones: list[ChatDraftMilestoneOut]
    missing_info: list[str]
    model: str
    ai_run_id: UUID


class ClarityGoalIn(BaseModel):
    """Goal deliverable to be evaluated by the Clarity Gate."""

    title: str
    done_when: list[str]


class ClarityCheckIn(BaseModel):
    """Input payload containing goals to check for checkability."""

    goals: list[ClarityGoalIn] = Field(min_length=1, max_length=10)


class ClarityOut(BaseModel):
    """Clarity check verdict for a single goal."""

    title: str
    score: int
    passed: bool
    problems: list[str]
    suggested_done_when: list[str]
    goal_hash: str


class ChangeRequestIn(BaseModel):
    """Schema for requesting a change on a deal milestone."""

    milestone_id: UUID
    text: str = Field(min_length=1, max_length=2000)


class DecisionIn(BaseModel):
    """Schema for deciding on a change request."""

    decision: Literal["accepted_revision", "accepted_new_work", "rejected"]


class ChangeRequestOut(BaseModel):
    """Schema representing a change request."""

    id: UUID
    milestone_id: UUID
    requested_by_id: UUID
    text: str
    status: ChangeRequestStatus
    ai_label: ChangeLabel | None
    ai_reason: str | None
    ai_confidence: int | None
    decided_by_id: UUID | None
    decided_at: datetime | None
    created_at: datetime
    ai_error: str | None = None

    @classmethod
    def from_row(cls, row: ChangeRequestRow, ai_error: str | None = None) -> "ChangeRequestOut":
        """Create a ChangeRequestOut schema from a ChangeRequestRow model."""
        return cls(
            id=row.id,
            milestone_id=row.milestone_id,
            requested_by_id=row.requested_by_id,
            text=row.text,
            status=row.status,
            ai_label=row.ai_label,
            ai_reason=row.ai_reason,
            ai_confidence=row.ai_confidence,
            decided_by_id=row.decided_by_id,
            decided_at=row.decided_at,
            created_at=row.created_at,
            ai_error=ai_error,
        )


class EvidencePackIn(BaseModel):
    """Schema for requesting evidence pack creation."""

    milestone_id: UUID | None = None
    focus: str | None = Field(default=None, max_length=1000)


class SubmissionCheckIn(BaseModel):
    """Schema for requesting milestone submission check."""

    submission_id: UUID | None = None


class AiDocumentOut(BaseModel):
    """Schema representing an AI document (evidence pack or breach notice)."""

    id: UUID
    kind: AiDocumentKind
    status: AiDocumentStatus
    milestone_id: UUID | None
    content: dict[str, Any]
    chain_head_hash: str
    created_by_id: UUID | None
    created_at: datetime
    sent_at: datetime | None

    @classmethod
    def from_row(cls, row: AiDocumentRow) -> "AiDocumentOut":
        """Create an AiDocumentOut schema from an AiDocumentRow model."""
        return cls(
            id=row.id,
            kind=row.kind,
            status=row.status,
            milestone_id=row.milestone_id,
            content=row.content,
            chain_head_hash=row.chain_head_hash,
            created_by_id=row.created_by_id,
            created_at=row.created_at,
            sent_at=row.sent_at,
        )


class SubmissionFileOut(BaseModel):
    """Schema representing a delivered submission file without bytes or full text."""

    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    text_status: TextStatus
    page_count: int | None = None
    text_chars: int = 0

    @classmethod
    def from_row(cls, row: SubmissionFileRow) -> "SubmissionFileOut":
        """Create a SubmissionFileOut schema from a SubmissionFileRow database model."""
        return cls(
            id=row.id,
            filename=row.filename,
            content_type=row.content_type,
            size_bytes=row.size_bytes,
            sha256=row.sha256,
            text_status=row.text_status,
            page_count=row.page_count,
            text_chars=len(row.text) if row.text is not None else 0,
        )


class SubmissionOut(BaseModel):
    """Schema representing a milestone submission."""

    id: UUID
    milestone_id: UUID
    round: int
    note: str | None = None
    links: list[str] = Field(default_factory=list)
    created_at: datetime
    files: list[SubmissionFileOut] = Field(default_factory=list)

    @classmethod
    def from_row(cls, row: SubmissionRow) -> "SubmissionOut":
        """Create a SubmissionOut schema from a SubmissionRow database model."""
        return cls(
            id=row.id,
            milestone_id=row.milestone_id,
            round=row.round,
            note=row.note,
            links=list(row.links) if row.links else [],
            created_at=row.created_at,
            files=[SubmissionFileOut.from_row(f) for f in (row.files or [])],
        )


class AgentDraftOut(BaseModel):
    """Schema representing an agent draft."""

    id: UUID
    kind: DraftKind
    status: DraftStatus
    milestone_id: UUID | None
    for_user_id: UUID
    source: DraftSource
    content: dict[str, Any]
    result_ref: str | None
    decided_at: datetime | None
    created_at: datetime

    @classmethod
    def from_row(cls, row: AgentDraftRow) -> "AgentDraftOut":
        """Create an AgentDraftOut schema from an AgentDraftRow model."""
        return cls(
            id=row.id,
            kind=row.kind,
            status=row.status,
            milestone_id=row.milestone_id,
            for_user_id=row.for_user_id,
            source=row.source,
            content=row.content,
            result_ref=row.result_ref,
            decided_at=row.decided_at,
            created_at=row.created_at,
        )


class DraftApproveIn(BaseModel):
    """Schema for approving an agent draft."""

    edited_text: str | None = None


class DraftRejectIn(BaseModel):
    """Schema for rejecting an agent draft."""

    note: str | None = Field(default=None, max_length=500)


class AssistantRunOut(BaseModel):
    """Schema representing an AI assistant execution run."""

    id: UUID
    status: AssistantRunStatus
    findings: list[dict[str, Any]]
    draft_ids: list[str]
    outcome: dict[str, Any] | None
    created_at: datetime
    finished_at: datetime | None

    @classmethod
    def from_row(cls, row: AssistantRunRow) -> "AssistantRunOut":
        """Create an AssistantRunOut schema from an AssistantRunRow database model."""
        return cls(
            id=row.id,
            status=row.status,
            findings=row.findings or [],
            draft_ids=row.draft_ids or [],
            outcome=row.outcome,
            created_at=row.created_at,
            finished_at=row.finished_at,
        )


class McpTokenIn(BaseModel):
    """Schema for creating a personal access token."""

    name: str = Field(min_length=1, max_length=60)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        """Ensure token name has non-whitespace characters."""
        stripped = v.strip()
        if not (1 <= len(stripped) <= 60):
            raise ValueError("Token name must be between 1 and 60 characters")
        return stripped


class McpTokenCreatedOut(BaseModel):
    """Schema returned once upon token creation containing the plain token."""

    id: UUID
    name: str
    prefix: str
    expires_at: datetime
    token: str

    @classmethod
    def from_row_and_token(cls, row: McpTokenRow, token: str) -> "McpTokenCreatedOut":
        """Build McpTokenCreatedOut from an McpTokenRow and plain token."""
        return cls(
            id=row.id,
            name=row.name,
            prefix=row.prefix,
            expires_at=row.expires_at,
            token=token,
        )


class McpTokenOut(BaseModel):
    """Schema representing an MCP personal access token metadata."""

    id: UUID
    name: str
    prefix: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    active: bool

    @classmethod
    def from_row(cls, row: McpTokenRow, now: datetime) -> "McpTokenOut":
        """Build McpTokenOut from an McpTokenRow and current timestamp."""
        is_active = row.revoked_at is None and row.expires_at > now
        return cls(
            id=row.id,
            name=row.name,
            prefix=row.prefix,
            created_at=row.created_at,
            expires_at=row.expires_at,
            revoked_at=row.revoked_at,
            active=is_active,
        )


class TrustFactsOut(BaseModel):
    """Trust facts summarizing a freelancer's completed and on-time work."""

    completed_milestones: int
    on_time_percent: int | None
    deals_abandoned: int
    status: Literal["new", "has_history"]

    @classmethod
    def from_domain(cls, tf: TrustFacts) -> "TrustFactsOut":
        """Build TrustFactsOut from domain TrustFacts dataclass."""
        return cls(
            completed_milestones=tf.completed_milestones,
            on_time_percent=tf.on_time_percent,
            deals_abandoned=tf.deals_abandoned,
            status=tf.status,
        )


class ProfileOut(BaseModel):
    """Freelancer profile response schema."""

    user_id: UUID
    headline: str
    skills: list[str]
    languages: list[str]
    currency: Currency
    rate_min: int
    rate_max: int
    available_from: date
    hours_per_week: int
    bio: str | None
    open_to_rescue: bool
    embedding_model: str | None
    updated_at: datetime
    searchable: bool
    trust: TrustFactsOut

    @classmethod
    def from_row(cls, row: FreelancerProfileRow, trust: TrustFacts) -> "ProfileOut":
        """Build ProfileOut from database row and domain TrustFacts."""
        return cls(
            user_id=row.user_id,
            headline=row.headline,
            skills=row.skills,
            languages=row.languages,
            currency=row.currency,
            rate_min=row.rate_min,
            rate_max=row.rate_max,
            available_from=row.available_from,
            hours_per_week=row.hours_per_week,
            bio=row.bio,
            open_to_rescue=row.open_to_rescue,
            embedding_model=row.embedding_model,
            updated_at=row.updated_at,
            searchable=row.embedding is not None,
            trust=TrustFactsOut.from_domain(trust),
        )


class RoleSkillsIn(RoleSkills):
    """Input payload for setting rescue role skills."""


class RescueConfirmIn(BaseModel):
    """Input payload for confirming a rescue with an accepted invite."""

    invite_id: UUID


class RescueRequestOut(BaseModel):
    """Schema representing a rescue request."""

    id: UUID
    deal_id: UUID
    created_by_id: UUID
    status: RescueStatus
    role: dict[str, Any]
    candidates: Any | None = None
    ai_run_id: UUID | None = None
    new_deal_id: UUID | None = None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_row(cls, row: RescueRequestRow) -> "RescueRequestOut":
        """Build RescueRequestOut from a RescueRequestRow."""
        return cls(
            id=row.id,
            deal_id=row.deal_id,
            created_by_id=row.created_by_id,
            status=row.status,
            role=row.role,
            candidates=row.candidates,
            ai_run_id=row.ai_run_id,
            new_deal_id=row.new_deal_id,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )


class SharedHandoverOut(BaseModel):
    """Shared handover pack response for a rescued deal."""

    agreed: list[dict[str, Any]] = Field(default_factory=list)
    files_shared: list[dict[str, Any]] = Field(default_factory=list)
    links_shared: list[str] = Field(default_factory=list)
    summary: list[Any] = Field(default_factory=list)


class InviteRanksIn(BaseModel):
    """Input payload for inviting candidates by rank."""

    ranks: list[int] = Field(min_length=1, max_length=3)

    @field_validator("ranks")
    @classmethod
    def validate_ranks(cls, v: list[int]) -> list[int]:
        """Validate rank numbers are unique and between 1 and 5."""
        if len(v) != len(set(v)):
            raise ValueError("ranks must be unique")
        for r in v:
            if r < 1 or r > 5:
                raise ValueError("rank must be between 1 and 5")
        return v


class RescueInviteOut(BaseModel):
    """Client view of a rescue invite."""

    id: UUID
    rescue_id: UUID
    deal_id: UUID
    rank: int
    status: InviteStatus
    headline: str
    skills: list[str]
    display_name: str | None = None
    answered_at: datetime | None = None
    expires_at: datetime
    created_at: datetime

    @classmethod
    def from_row(
        cls,
        row: RescueInviteRow,
        session: Session | None = None,
    ) -> "RescueInviteOut":
        """Build RescueInviteOut from RescueInviteRow and optional session."""
        headline = getattr(row, "headline", None)
        skills = getattr(row, "skills", None)
        display_name = getattr(row, "display_name", None)

        if session is not None and (
            headline is None
            or skills is None
            or (row.status == InviteStatus.ACCEPTED and display_name is None)
        ):
            rescue = session.get(RescueRequestRow, row.rescue_id)
            if rescue and rescue.candidates:
                cand = next(
                    (
                        c
                        for c in rescue.candidates
                        if c.get("rank") == row.rank or c.get("user_id") == str(row.freelancer_id)
                    ),
                    None,
                )
                if cand:
                    headline = headline or cand.get("headline", "")
                    skills = skills if skills is not None else list(cand.get("skills", []))
            if row.status == InviteStatus.ACCEPTED and display_name is None:
                user = session.get(User, row.freelancer_id)
                display_name = user.display_name if user else None

        return cls(
            id=row.id,
            rescue_id=row.rescue_id,
            deal_id=row.deal_id,
            rank=row.rank,
            status=row.status,
            headline=headline or "",
            skills=skills or [],
            display_name=display_name,
            answered_at=row.answered_at,
            expires_at=row.expires_at,
            created_at=row.created_at,
        )


class MyRescueInviteOut(BaseModel):
    """Freelancer view of a rescue invite."""

    id: UUID
    rescue_id: UUID
    deal_id: UUID
    rank: int
    status: InviteStatus
    brief: dict[str, Any]
    expires_at: datetime
    answered_at: datetime | None = None
    created_at: datetime
    revealed: dict[str, Any] | None = None

    @classmethod
    def from_row(
        cls,
        row: RescueInviteRow,
        session: Session | None = None,
    ) -> "MyRescueInviteOut":
        """Build MyRescueInviteOut from RescueInviteRow and optional session."""
        revealed = getattr(row, "revealed", None)
        if revealed is None and row.status == InviteStatus.ACCEPTED and session is not None:
            deal = session.get(DealRow, row.deal_id)
            if deal:
                client = session.get(User, deal.client_id)
                revealed = {
                    "deal_title": deal.title,
                    "client_display_name": client.display_name if client else "",
                }

        return cls(
            id=row.id,
            rescue_id=row.rescue_id,
            deal_id=row.deal_id,
            rank=row.rank,
            status=row.status,
            brief=row.brief,
            expires_at=row.expires_at,
            answered_at=row.answered_at,
            created_at=row.created_at,
            revealed=revealed,
        )


class SignupIn(BaseModel):
    """Schema for user registration."""

    email: str
    display_name: str
    password: str


class LoginIn(BaseModel):
    """Schema for email and password login."""

    email: str
    password: str


class UserOut(BaseModel):
    """Public user account representation."""

    id: UUID
    email: str
    display_name: str
    email_verified: bool
    is_admin: bool

    @classmethod
    def from_row(cls, row: User) -> "UserOut":
        """Build UserOut from a User database model."""
        return cls(
            id=row.id,
            email=row.email,
            display_name=row.display_name,
            email_verified=row.email_verified,
            is_admin=row.is_admin,
        )


class VerifyEmailIn(BaseModel):
    """Schema for verifying an email address with a signed token."""

    token: str


class OutboxEmailOut(BaseModel):
    """Public representation of a queued email in the demo outbox."""

    id: UUID
    subject: str
    body: str
    created_at: datetime

    @classmethod
    def from_row(cls, row: EmailOutboxRow) -> "OutboxEmailOut":
        """Build OutboxEmailOut from an EmailOutboxRow database model."""
        return cls(
            id=row.id,
            subject=row.subject,
            body=row.body,
            created_at=row.created_at,
        )


class LoginOut(BaseModel):
    """Response schema returned upon successful login."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserOut


class DemoUserOut(BaseModel):
    """Public summary of a seeded demo user for one-click demo login."""

    id: UUID
    display_name: str
    role_label: str


class AuthConfigOut(BaseModel):
    """Public authentication configuration returned by GET /auth/config."""

    auth_mode: Literal["jwt", "fake"]
    demo_login: bool
    demo_users: list[DemoUserOut] = Field(default_factory=list)


class DemoLoginIn(BaseModel):
    """Schema for one-click demo login as an existing user."""

    user_id: UUID


class FeatureUsageOut(BaseModel):
    """Per-feature AI usage, latency, and cost metrics."""

    feature: str
    runs: int
    ok: int
    by_status: dict[str, int]
    ok_rate: float
    latency_p50_ms: int
    latency_p95_ms: int
    avg_input_tokens: int
    avg_output_tokens: int
    cost_micro_usd: int
    cost_display: str
    reference_cost_micro_usd: int
    reference_cost_display: str

    @classmethod
    def from_domain(cls, item: FeatureUsage) -> "FeatureUsageOut":
        """Build FeatureUsageOut from a FeatureUsage dataclass."""
        return cls(
            feature=item.feature,
            runs=item.runs,
            ok=item.ok,
            by_status=dict(item.by_status),
            ok_rate=item.ok_rate,
            latency_p50_ms=item.latency_p50_ms,
            latency_p95_ms=item.latency_p95_ms,
            avg_input_tokens=item.avg_input_tokens,
            avg_output_tokens=item.avg_output_tokens,
            cost_micro_usd=item.cost_micro_usd,
            cost_display=format_micro_usd(item.cost_micro_usd),
            reference_cost_micro_usd=item.reference_cost_micro_usd,
            reference_cost_display=format_micro_usd(item.reference_cost_micro_usd),
        )


class UsageSummaryOut(BaseModel):
    """Admin AI usage summary across features and deals."""

    since: datetime
    until: datetime
    features: list[FeatureUsageOut]
    total_runs: int
    total_cost_micro_usd: int
    total_cost_display: str
    total_reference_cost_micro_usd: int
    total_reference_cost_display: str
    deals_with_ai: int
    reference_cost_per_deal_micro_usd: int
    reference_cost_per_deal_display: str

    @classmethod
    def from_domain(cls, summary: UsageSummary) -> "UsageSummaryOut":
        """Build UsageSummaryOut from a UsageSummary dataclass."""
        return cls(
            since=summary.since,
            until=summary.until,
            features=[FeatureUsageOut.from_domain(f) for f in summary.features],
            total_runs=summary.total_runs,
            total_cost_micro_usd=summary.total_cost_micro_usd,
            total_cost_display=format_micro_usd(summary.total_cost_micro_usd),
            total_reference_cost_micro_usd=summary.total_reference_cost_micro_usd,
            total_reference_cost_display=format_micro_usd(summary.total_reference_cost_micro_usd),
            deals_with_ai=summary.deals_with_ai,
            reference_cost_per_deal_micro_usd=summary.reference_cost_per_deal_micro_usd,
            reference_cost_per_deal_display=format_micro_usd(
                summary.reference_cost_per_deal_micro_usd
            ),
        )
