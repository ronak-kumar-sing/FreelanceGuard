"""Idempotent cloud database seed for FreelanceGuard."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient
from app.ai.factory import make_embedding_client
from app.ai.rag.ingest import SOURCES, LawSource, MarkdownSource, ingest_law, ingest_markdown
from app.config import Settings, get_settings
from app.db.models import Deal as DealRow
from app.db.models import DocumentRow, FreelancerProfileRow, User
from app.db.seed import seed_users
from app.db.session import make_engine, make_session_factory
from app.services.demo_seed import seed_abandoned_demo_deal
from app.services.rescue_seed import seed_rescue_profiles

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SeedReport:
    """Summary of records created during cloud seeding."""

    users: int
    profiles: int
    documents: int
    demo_deal_created: bool

    @property
    def users_created(self) -> int:
        """Alias for count of users created."""
        return self.users

    @property
    def profiles_created(self) -> int:
        """Alias for count of profiles created."""
        return self.profiles

    @property
    def documents_created(self) -> int:
        """Alias for count of documents created."""
        return self.documents


def _document_exists(session: Session, key: str, source: LawSource | MarkdownSource) -> bool:
    """Check if a document with the source's key or derivative slugs already exists."""
    slugs = [key]
    if isinstance(source, LawSource):
        slugs.extend([f"{key}-en", f"{key}-ja"])
    stmt = sa.select(sa.func.count(DocumentRow.id)).where(DocumentRow.slug.in_(slugs))
    return bool((session.scalar(stmt) or 0) > 0)


def run_cloud_seed(
    session: Session,
    settings: Settings,
    embedder: EmbeddingClient,
    *,
    now: datetime | None = None,
) -> SeedReport:
    """Run idempotent cloud seeding steps and return counts of newly created entities."""
    if settings.app_env in ("production", "prod"):
        raise RuntimeError("The cloud seed never runs in production")

    current_now = now or datetime.now(UTC)

    users_before = session.scalar(sa.select(sa.func.count(User.id))) or 0
    profiles_before = session.scalar(sa.select(sa.func.count(FreelancerProfileRow.user_id))) or 0
    docs_before = session.scalar(sa.select(sa.func.count(DocumentRow.id))) or 0

    # 2. seed_users
    seed_users(session)

    # 3. seed_rescue_profiles with embedder
    seed_rescue_profiles(session, embedder, settings, now=current_now)

    # 4. rulebook ingestion
    for key, source in SOURCES.items():
        if _document_exists(session, key, source):
            continue
        if isinstance(source, LawSource):
            ingest_law(session, embedder, source)
        elif isinstance(source, MarkdownSource):
            ingest_markdown(session, embedder, source)

    # 5. demo deal
    deal_stmt = sa.select(DealRow).where(DealRow.title == "Sakura Ramen order app")
    existing_deal = session.scalars(deal_stmt).first()
    demo_deal_created = False
    if existing_deal is None:
        seed_abandoned_demo_deal(session, settings, now=current_now)
        demo_deal_created = True

    session.flush()

    users_after = session.scalar(sa.select(sa.func.count(User.id))) or 0
    profiles_after = session.scalar(sa.select(sa.func.count(FreelancerProfileRow.user_id))) or 0
    docs_after = session.scalar(sa.select(sa.func.count(DocumentRow.id))) or 0

    return SeedReport(
        users=users_after - users_before,
        profiles=profiles_after - profiles_before,
        documents=docs_after - docs_before,
        demo_deal_created=demo_deal_created,
    )


def main() -> None:
    """CLI entrypoint for cloud database seeding."""
    settings = get_settings()
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    embedder = make_embedding_client(settings)
    with session_factory() as session:
        report = run_cloud_seed(session, settings, embedder, now=datetime.now(UTC))
        session.commit()
        deal_str = "yes" if report.demo_deal_created else "no"
        logger.info(
            "Cloud seed complete: %d users, %d profiles, %d rulebook documents, "
            "demo deal created: %s",
            report.users,
            report.profiles,
            report.documents,
            deal_str,
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
