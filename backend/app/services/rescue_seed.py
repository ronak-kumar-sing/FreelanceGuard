"""Seed fake freelancer profiles for AI rescue matching pool."""

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient
from app.ai.factory import make_embedding_client
from app.config import Settings, get_settings
from app.db.models import FreelancerProfileRow, User
from app.db.session import make_engine, make_session_factory
from app.domain.money import Currency
from app.domain.profile import ProfileIn, profile_text

logger = logging.getLogger(__name__)

FIXTURE_PATH = (
    Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "rescue" / "profiles.json"
)


def seed_rescue_profiles(
    session: Session,
    embedder: EmbeddingClient,
    settings: Settings | None = None,
    *,
    now: datetime | None = None,
) -> int:
    """Seed fake freelancer profiles into the database idempotently.

    Refuses to execute if the application environment is production.
    Embeds all profiles in a single batched call.
    """
    settings = settings or get_settings()
    if settings.app_env in ("production", "prod"):
        raise RuntimeError("Refusing to seed fake rescue profiles in production environment")

    with open(FIXTURE_PATH, encoding="utf-8") as f:
        profiles_raw = json.load(f)

    current_time = now or datetime.now(UTC)
    today = current_time.date()

    profile_inputs: list[tuple[User, ProfileIn]] = []
    for item in profiles_raw:
        key = item["key"]
        email = f"fake.{key}@example.test"
        user_id = uuid.uuid5(uuid.NAMESPACE_DNS, email)

        user = session.get(User, user_id)
        if user is None:
            user = session.execute(sa.select(User).where(User.email == email)).scalar_one_or_none()

        if user is None:
            user = User(
                id=user_id,
                email=email,
                display_name=item["display_name"],
                email_verified=True,
            )
            session.add(user)
            session.flush()
        else:
            user.display_name = item["display_name"]
            user.email_verified = True
            session.flush()

        avail_from = today + timedelta(days=item["available_in_days"])
        p_in = ProfileIn(
            headline=item["headline"],
            skills=item["skills"],
            languages=item["languages"],
            currency=Currency(item["currency"]),
            rate_min=item["rate_min"],
            rate_max=item["rate_max"],
            available_from=avail_from,
            hours_per_week=item["hours_per_week"],
            bio=item.get("bio"),
            open_to_rescue=item["open_to_rescue"],
        )
        profile_inputs.append((user, p_in))

    texts_to_embed = [profile_text(p_in) for _, p_in in profile_inputs]
    embeddings: list[list[float]] = []
    try:
        embeddings = embedder.embed(texts_to_embed)
    except Exception:
        logger.warning("Batch embedding failed during rescue seed")

    model_name = getattr(embedder, "model", None) or "unknown"

    for i, (user, p_in) in enumerate(profile_inputs):
        emb = embeddings[i] if (i < len(embeddings) and len(embeddings[i]) == 1024) else None
        emb_model = model_name if emb is not None else None

        row = session.get(FreelancerProfileRow, user.id)
        if row is None:
            row = FreelancerProfileRow(
                user_id=user.id,
                headline=p_in.headline,
                skills=p_in.skills,
                languages=p_in.languages,
                currency=p_in.currency,
                rate_min=p_in.rate_min,
                rate_max=p_in.rate_max,
                available_from=p_in.available_from,
                hours_per_week=p_in.hours_per_week,
                bio=p_in.bio,
                open_to_rescue=p_in.open_to_rescue,
                embedding=emb,
                embedding_model=emb_model,
                updated_at=current_time,
            )
            session.add(row)
        else:
            row.headline = p_in.headline
            row.skills = p_in.skills
            row.languages = p_in.languages
            row.currency = p_in.currency
            row.rate_min = p_in.rate_min
            row.rate_max = p_in.rate_max
            row.available_from = p_in.available_from
            row.hours_per_week = p_in.hours_per_week
            row.bio = p_in.bio
            row.open_to_rescue = p_in.open_to_rescue
            row.embedding = emb
            row.embedding_model = emb_model
            row.updated_at = current_time

    session.flush()
    logger.info("Seeded %d fake rescue profiles", len(profile_inputs))
    return len(profile_inputs)


def main() -> None:
    """Run rescue seed script from CLI."""
    settings = get_settings()
    if settings.app_env in ("production", "prod"):
        raise RuntimeError("Refusing to seed fake rescue profiles in production environment")
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    embedder = make_embedding_client(settings)
    with session_factory() as session:
        count = seed_rescue_profiles(session, embedder, settings)
        session.commit()
        logger.info("Seeded %d rescue profiles", count)


if __name__ == "__main__":
    main()
