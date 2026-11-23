"""SQLAlchemy models for DealGuard persistence."""

import uuid
from datetime import date, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, str_enum
from app.domain.country import Country
from app.domain.deal import DealStatus, MilestoneStatus
from app.domain.ledger import AccountKind, TransactionKind
from app.domain.money import Currency


class User(Base):
    """User account in DealGuard."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(sa.String(320), unique=True)
    display_name: Mapped[str] = mapped_column(sa.String(100))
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
