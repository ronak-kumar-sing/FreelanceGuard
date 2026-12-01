"""Seed initial users for FreelanceGuard development and testing."""

import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import User
from app.db.session import make_engine, make_session_factory

logger = logging.getLogger(__name__)

CLIENT_ID = UUID("00000000-0000-0000-0000-000000000001")
FREELANCER_ID = UUID("00000000-0000-0000-0000-000000000002")
ADMIN_ID = UUID("00000000-0000-0000-0000-000000000003")


def seed_users(session: Session) -> None:
    """Insert the three fixed seed users if missing and ensure they are email-verified."""
    users = (
        User(
            id=CLIENT_ID,
            email="client@example.test",
            display_name="Asha Client",
            email_verified=True,
        ),
        User(
            id=FREELANCER_ID,
            email="freelancer@example.test",
            display_name="Kenji Freelancer",
            email_verified=True,
        ),
        User(
            id=ADMIN_ID,
            email="admin@example.test",
            display_name="Admin",
            is_admin=True,
            email_verified=True,
        ),
    )
    for user in users:
        existing = session.get(User, user.id)
        if existing is None:
            session.add(user)
        elif not existing.email_verified:
            existing.email_verified = True
    session.flush()


def main() -> None:
    """Open a session, seed users, commit transaction, and log completion."""
    session_factory = make_session_factory(make_engine(get_settings().database_url))
    with session_factory() as session:
        seed_users(session)
        session.commit()
        logger.info("Seed users created successfully.")


if __name__ == "__main__":
    main()
