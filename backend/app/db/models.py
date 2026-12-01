"""SQLAlchemy models for FreelanceGuard persistence."""

import uuid
from datetime import date, datetime
from typing import Any

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, str_enum
from app.domain.agent_draft import DraftKind, DraftSource, DraftStatus
from app.domain.ai_document import AiDocumentKind, AiDocumentStatus
from app.domain.ai_run import AiRunStatus
from app.domain.assistant import AssistantRunStatus
from app.domain.change_request import ChangeLabel, ChangeRequestStatus
from app.domain.country import Country
from app.domain.deal import DealStatus, MilestoneStatus
from app.domain.ledger import AccountKind, TransactionKind
from app.domain.money import Currency
from app.domain.rescue import InviteStatus, RescueStatus
from app.domain.submission import TextStatus


class User(Base):
    """User account in FreelanceGuard."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(sa.String(320), unique=True)
    display_name: Mapped[str] = mapped_column(sa.String(100))
    password_hash: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    is_admin: Mapped[bool] = mapped_column(default=False, server_default=sa.text("false"))
    email_verified: Mapped[bool] = mapped_column(default=False, server_default=sa.text("false"))
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class Deal(Base):
    """Deal contract between client and freelancer."""

    __tablename__ = "deals"
    __table_args__ = (
        sa.CheckConstraint("client_id <> freelancer_id", name="client_not_freelancer"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    client_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"))
    freelancer_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(sa.String(200))
    country: Mapped[Country] = mapped_column(str_enum(Country, name="country"))
    currency: Mapped[Currency] = mapped_column(str_enum(Currency, name="currency"))
    status: Mapped[DealStatus] = mapped_column(
        str_enum(DealStatus, name="status"),
        default=DealStatus.DRAFT,
        server_default=sa.text("'draft'"),
    )
    locked_version_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("deal_versions.id", use_alter=True),
        nullable=True,
    )
    rescued_from_deal_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("deals.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )

    versions: Mapped[list["DealVersion"]] = relationship(
        primaryjoin="Deal.id == DealVersion.deal_id",
        foreign_keys="[DealVersion.deal_id]",
    )
    milestones: Mapped[list["MilestoneRow"]] = relationship(
        order_by="MilestoneRow.position",
    )


class DealVersion(Base):
    """Proposed or locked version of a deal contract."""

    __tablename__ = "deal_versions"
    __table_args__ = (
        sa.UniqueConstraint("deal_id", "number"),
        sa.CheckConstraint("number >= 1", name="number_min_1"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("deals.id"))
    number: Mapped[int] = mapped_column(sa.Integer)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    content_hash: Mapped[str] = mapped_column(sa.String(64))
    proposed_by_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"))
    proposed_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    client_accepted_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    freelancer_accepted_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )


class MilestoneRow(Base):
    """Live milestone deliverable within a locked deal."""

    __tablename__ = "milestones"
    __table_args__ = (
        sa.UniqueConstraint("deal_id", "position"),
        sa.CheckConstraint("price_amount > 0", name="price_amount_positive"),
        sa.CheckConstraint("revisions_used >= 0", name="revisions_used_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("deals.id"))
    position: Mapped[int] = mapped_column(sa.Integer)
    title: Mapped[str] = mapped_column(sa.String(200))
    done_when: Mapped[list[str]] = mapped_column(JSONB)
    price_amount: Mapped[int] = mapped_column(sa.BigInteger)
    due_date: Mapped[date] = mapped_column(sa.Date)
    status: Mapped[MilestoneStatus] = mapped_column(
        str_enum(MilestoneStatus, name="status"),
        default=MilestoneStatus.DRAFT,
        server_default=sa.text("'draft'"),
    )
    revisions_used: Mapped[int] = mapped_column(sa.Integer, default=0, server_default=sa.text("0"))
    has_submission: Mapped[bool] = mapped_column(default=False, server_default=sa.text("false"))
    ghosted_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)


class LedgerTransactionRow(Base):
    """Ledger transaction grouping balanced postings."""

    __tablename__ = "ledger_transactions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("deals.id"))
    kind: Mapped[TransactionKind] = mapped_column(str_enum(TransactionKind, name="kind"))
    currency: Mapped[Currency] = mapped_column(str_enum(Currency, name="currency"))
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )

    postings: Mapped[list["LedgerPostingRow"]] = relationship()


class LedgerPostingRow(Base):
    """Individual posting within a ledger transaction."""

    __tablename__ = "ledger_postings"
    __table_args__ = (
        sa.CheckConstraint("amount <> 0", name="amount_non_zero"),
        sa.Index(
            "ix_ledger_postings_account_kind_owner_id_milestone_id",
            "account_kind",
            "owner_id",
            "milestone_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    transaction_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("ledger_transactions.id"))
    account_kind: Mapped[AccountKind] = mapped_column(str_enum(AccountKind, name="account_kind"))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("users.id"), nullable=True)
    milestone_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("milestones.id"), nullable=True
    )
    amount: Mapped[int] = mapped_column(sa.BigInteger)


class EventRow(Base):
    """Audit event recorded for a deal."""

    __tablename__ = "events"
    __table_args__ = (
        sa.UniqueConstraint("deal_id", "seq"),
        sa.CheckConstraint("seq >= 1", name="seq_min_1"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("deals.id"))
    seq: Mapped[int] = mapped_column(sa.Integer)
    event_type: Mapped[str] = mapped_column(sa.String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("users.id"), nullable=True)
    prev_hash: Mapped[str] = mapped_column(sa.String(64))
    hash: Mapped[str] = mapped_column(sa.String(64))
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class AiRun(Base):
    """AI execution run record for tracking cost, latency, and status."""

    __tablename__ = "ai_runs"
    __table_args__ = (
        sa.CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        sa.CheckConstraint("input_tokens >= 0", name="input_tokens_non_negative"),
        sa.CheckConstraint("output_tokens >= 0", name="output_tokens_non_negative"),
        sa.CheckConstraint("thought_tokens >= 0", name="thought_tokens_non_negative"),
        sa.CheckConstraint("cost_micro_usd >= 0", name="cost_micro_usd_non_negative"),
        sa.CheckConstraint("latency_ms >= 0", name="latency_ms_non_negative"),
        sa.Index("ix_ai_runs_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    feature: Mapped[str] = mapped_column(sa.String(64))
    prompt_version: Mapped[str] = mapped_column(sa.String(32))
    provider: Mapped[str] = mapped_column(sa.String(32))
    model: Mapped[str] = mapped_column(sa.String(100))
    status: Mapped[AiRunStatus] = mapped_column(str_enum(AiRunStatus, name="status"))
    attempts: Mapped[int] = mapped_column(sa.Integer, default=0, server_default=sa.text("0"))
    input_tokens: Mapped[int] = mapped_column(sa.Integer, default=0, server_default=sa.text("0"))
    output_tokens: Mapped[int] = mapped_column(sa.Integer, default=0, server_default=sa.text("0"))
    thought_tokens: Mapped[int] = mapped_column(sa.Integer, default=0, server_default=sa.text("0"))
    cost_micro_usd: Mapped[int] = mapped_column(
        sa.BigInteger, default=0, server_default=sa.text("0")
    )
    latency_ms: Mapped[int] = mapped_column(sa.Integer, default=0, server_default=sa.text("0"))
    error: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    deal_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("deals.id"), nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class ClarityCheck(Base):
    """Clarity Gate evaluation record for a goal."""

    __tablename__ = "clarity_checks"
    __table_args__ = (
        sa.CheckConstraint("score >= 0 AND score <= 100", name="score_between_0_and_100"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    goal_hash: Mapped[str] = mapped_column(sa.String(64), index=True)
    score: Mapped[int] = mapped_column(sa.Integer)
    passed: Mapped[bool] = mapped_column(sa.Boolean)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("ai_runs.id"), nullable=True)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class ChangeRequestRow(Base):
    """Change request submitted on a live contract milestone."""

    __tablename__ = "change_requests"
    __table_args__ = (
        sa.CheckConstraint(
            "ai_confidence IS NULL OR (ai_confidence >= 0 AND ai_confidence <= 100)",
            name="ai_confidence_between_0_and_100",
        ),
        sa.CheckConstraint(
            "(decided_by_id IS NULL AND decided_at IS NULL) "
            "OR (decided_by_id IS NOT NULL AND decided_at IS NOT NULL)",
            name="decided_both_set_or_null",
        ),
        sa.Index("ix_change_requests_deal_id_created_at", "deal_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("deals.id"))
    milestone_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("milestones.id"))
    requested_by_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(sa.String(2000))
    status: Mapped[ChangeRequestStatus] = mapped_column(
        str_enum(ChangeRequestStatus, name="status"),
        default=ChangeRequestStatus.PENDING,
        server_default=sa.text("'pending'"),
    )
    ai_label: Mapped[ChangeLabel | None] = mapped_column(
        str_enum(ChangeLabel, name="ai_label"), nullable=True
    )
    ai_reason: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    ai_confidence: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("ai_runs.id"), nullable=True)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class AiDocumentRow(Base):
    """Generated AI document (evidence pack or breach notice) for a deal."""

    __tablename__ = "ai_documents"
    __table_args__ = (
        sa.CheckConstraint(
            "(status = 'sent' AND sent_at IS NOT NULL) OR (status <> 'sent' AND sent_at IS NULL)",
            name="status_sent_iff_sent_at",
        ),
        sa.Index("ix_ai_documents_deal_id_created_at", "deal_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("deals.id"))
    milestone_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("milestones.id"), nullable=True
    )
    kind: Mapped[AiDocumentKind] = mapped_column(str_enum(AiDocumentKind, name="kind"))
    status: Mapped[AiDocumentStatus] = mapped_column(
        str_enum(AiDocumentStatus, name="status"),
        default=AiDocumentStatus.DRAFT,
        server_default=sa.text("'draft'"),
    )
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    chain_head_hash: Mapped[str] = mapped_column(sa.String(64))
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("ai_runs.id"), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id"), nullable=True
    )
    sent_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class DocumentRow(Base):
    """Reference document (law, regulation, guideline) chunked for RAG."""

    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(sa.String(100), unique=True)
    title: Mapped[str] = mapped_column(sa.String(300))
    jurisdiction: Mapped[Country] = mapped_column(str_enum(Country, name="country"))
    source_url: Mapped[str] = mapped_column(sa.String(500))
    source_note: Mapped[str] = mapped_column(sa.String(500))
    file_sha256: Mapped[str] = mapped_column(sa.String(64))
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )

    chunks: Mapped[list["ChunkRow"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ChunkRow(Base):
    """Individual chunk of a reference document with vector embedding and full-text search."""

    __tablename__ = "chunks"
    __table_args__ = (
        sa.UniqueConstraint("document_id", "position"),
        sa.CheckConstraint("position >= 1", name="position_min_1"),
        sa.Index(
            "ix_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        sa.Index(
            "ix_chunks_tsv",
            "tsv",
            postgresql_using="gin",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("documents.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column(sa.Integer)
    heading: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)
    text: Mapped[str] = mapped_column(sa.Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(1024))
    embedding_model: Mapped[str] = mapped_column(sa.String(100))
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR,
        sa.Computed(
            "to_tsvector('english', coalesce(heading, '') || ' ' || text)",
            persisted=True,
        ),
        nullable=True,
    )

    document: Mapped["DocumentRow"] = relationship(back_populates="chunks")


class SubmissionRow(Base):
    """Deliverable submission for a deal milestone."""

    __tablename__ = "submissions"
    __table_args__ = (
        sa.UniqueConstraint("milestone_id", "round"),
        sa.CheckConstraint('"round" >= 1', name="round_min_1"),
        sa.Index("ix_submissions_milestone_id_round", "milestone_id", "round"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("deals.id"))
    milestone_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("milestones.id"))
    submitted_by_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"))
    round: Mapped[int] = mapped_column(sa.Integer)
    note: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    links: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=sa.text("'[]'"))
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )

    files: Mapped[list["SubmissionFileRow"]] = relationship(
        back_populates="submission",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class SubmissionFileRow(Base):
    """File attachment delivered with a milestone submission."""

    __tablename__ = "submission_files"
    __table_args__ = (sa.CheckConstraint("size_bytes > 0", name="size_bytes_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    submission_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("submissions.id", ondelete="CASCADE")
    )
    filename: Mapped[str] = mapped_column(sa.String(200))
    content_type: Mapped[str] = mapped_column(sa.String(100))
    size_bytes: Mapped[int] = mapped_column(sa.Integer)
    sha256: Mapped[str] = mapped_column(sa.String(64))
    data: Mapped[bytes] = mapped_column(sa.LargeBinary)
    text: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    text_status: Mapped[TextStatus] = mapped_column(str_enum(TextStatus, name="text_status"))
    page_count: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)

    submission: Mapped["SubmissionRow"] = relationship(back_populates="files")


class AgentDraftRow(Base):
    """Draft created by AI or MCP requiring human approval before action."""

    __tablename__ = "agent_drafts"
    __table_args__ = (
        sa.CheckConstraint(
            "(status = 'pending' AND decided_at IS NULL) "
            "OR (status <> 'pending' AND decided_at IS NOT NULL)",
            name="status_pending_iff_decided_at_null",
        ),
        sa.Index(
            "ix_agent_drafts_deal_id_for_user_id_status",
            "deal_id",
            "for_user_id",
            "status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("deals.id"))
    milestone_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("milestones.id"), nullable=True
    )
    kind: Mapped[DraftKind] = mapped_column(str_enum(DraftKind, name="draft_kind"))
    status: Mapped[DraftStatus] = mapped_column(
        str_enum(DraftStatus, name="draft_status"),
        default=DraftStatus.PENDING,
        server_default=sa.text("'pending'"),
    )
    for_user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"))
    source: Mapped[DraftSource] = mapped_column(str_enum(DraftSource, name="draft_source"))
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("ai_runs.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    result_ref: Mapped[str | None] = mapped_column(sa.String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class AssistantRunRow(Base):
    """Execution run of the AI deal assistant."""

    __tablename__ = "assistant_runs"
    __table_args__ = (
        sa.CheckConstraint(
            "(status IN ('running', 'waiting') AND finished_at IS NULL) "
            "OR (status NOT IN ('running', 'waiting') AND finished_at IS NOT NULL)",
            name="finished_at_iff_terminal",
        ),
        sa.Index(
            "ix_assistant_runs_deal_id_user_id_created_at",
            "deal_id",
            "user_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("deals.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"))
    status: Mapped[AssistantRunStatus] = mapped_column(
        str_enum(AssistantRunStatus, name="assistant_run_status"),
        default=AssistantRunStatus.RUNNING,
        server_default=sa.text("'running'"),
    )
    findings: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=sa.text("'[]'")
    )
    draft_ids: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=sa.text("'[]'")
    )
    outcome: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("ai_runs.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)


class McpTokenRow(Base):
    """Personal access token for authenticating MCP clients."""

    __tablename__ = "mcp_tokens"
    __table_args__ = (sa.Index("ix_mcp_tokens_user_id", "user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(sa.String(60))
    token_hash: Mapped[str] = mapped_column(sa.String(64), unique=True)
    prefix: Mapped[str] = mapped_column(sa.String(12))
    scopes: Mapped[list[str]] = mapped_column(
        JSONB,
        default=lambda: ["deals:read", "drafts:write"],
        server_default=sa.text('\'["deals:read", "drafts:write"]\''),
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)


class FreelancerProfileRow(Base):
    """Freelancer profile for AI rescue matching and discovery."""

    __tablename__ = "freelancer_profiles"
    __table_args__ = (
        sa.CheckConstraint("rate_min > 0", name="rate_min_positive"),
        sa.CheckConstraint("rate_max >= rate_min", name="rate_max_gte_min"),
        sa.CheckConstraint(
            "hours_per_week >= 1 AND hours_per_week <= 60",
            name="hours_per_week_range",
        ),
        sa.CheckConstraint(
            "bio IS NULL OR length(bio) <= 1000",
            name="bio_max_1000",
        ),
        sa.Index(
            "ix_freelancer_profiles_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        sa.Index(
            "ix_freelancer_profiles_open_to_rescue_currency",
            "open_to_rescue",
            "currency",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"), primary_key=True)
    headline: Mapped[str] = mapped_column(sa.String(120))
    skills: Mapped[list[str]] = mapped_column(JSONB)
    languages: Mapped[list[str]] = mapped_column(JSONB)
    currency: Mapped[Currency] = mapped_column(str_enum(Currency, name="currency"))
    rate_min: Mapped[int] = mapped_column(sa.BigInteger)
    rate_max: Mapped[int] = mapped_column(sa.BigInteger)
    available_from: Mapped[date] = mapped_column(sa.Date)
    hours_per_week: Mapped[int] = mapped_column(sa.Integer)
    bio: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    open_to_rescue: Mapped[bool] = mapped_column(default=False, server_default=sa.text("false"))
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1024), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(sa.String(100), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class RescueRequestRow(Base):
    """Rescue request record for finding replacement freelancer."""

    __tablename__ = "rescue_requests"
    __table_args__ = (sa.Index("ix_rescue_requests_deal_id_status", "deal_id", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("deals.id"))
    created_by_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"))
    status: Mapped[RescueStatus] = mapped_column(
        str_enum(RescueStatus, name="rescue_status"),
        default=RescueStatus.DRAFT,
        server_default=sa.text("'draft'"),
    )
    new_deal_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("deals.id"), nullable=True)
    role: Mapped[dict[str, Any]] = mapped_column(JSONB)
    candidates: Mapped[Any | None] = mapped_column(JSONB, nullable=True)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("ai_runs.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now()
    )


class RescueInviteRow(Base):
    """Rescue invitation sent to a matched candidate freelancer."""

    __tablename__ = "rescue_invites"
    __table_args__ = (
        sa.UniqueConstraint(
            "rescue_id", "freelancer_id", name="uq_rescue_invites_rescue_freelancer"
        ),
        sa.CheckConstraint(
            "(status IN ('accepted', 'declined') AND answered_at IS NOT NULL) "
            "OR (status NOT IN ('accepted', 'declined') AND answered_at IS NULL)",
            name="answered_at_iff_accepted_or_declined",
        ),
        sa.Index("ix_rescue_invites_freelancer_id_status", "freelancer_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    rescue_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("rescue_requests.id"))
    deal_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("deals.id"))
    freelancer_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"))
    rank: Mapped[int] = mapped_column(sa.Integer)
    status: Mapped[InviteStatus] = mapped_column(
        str_enum(InviteStatus, name="invite_status"),
        default=InviteStatus.INVITED,
        server_default=sa.text("'invited'"),
    )
    brief: Mapped[dict[str, Any]] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class EmailOutboxRow(Base):
    """Queued outbound email stored in the database outbox."""

    __tablename__ = "email_outbox"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"), index=True)
    to_email: Mapped[str] = mapped_column(sa.String(320))
    kind: Mapped[str] = mapped_column(sa.String(40))
    subject: Mapped[str] = mapped_column(sa.String(200))
    body: Mapped[str] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class AiBudgetUsageRow(Base):
    """Daily AI request budget usage counter per user and UTC day."""

    __tablename__ = "ai_budget_usage"
    __table_args__ = (sa.CheckConstraint("count >= 0", name="count_non_negative"),)

    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"), primary_key=True)
    day: Mapped[date] = mapped_column(sa.Date, primary_key=True)
    count: Mapped[int] = mapped_column(sa.Integer, default=0, server_default=sa.text("0"))
