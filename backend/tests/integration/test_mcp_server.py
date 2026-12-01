"""Integration tests for in-memory FreelanceGuard MCPServer without HTTP."""

import asyncio

from mcp import Client
from sqlalchemy.orm import Session, sessionmaker

from app.ai.testing import FakeEmbeddingClient
from app.config import Settings
from app.mcp_server.server import build_mcp_server


def test_mcp_server_tools_list_and_safety(db_session: Session) -> None:
    """list_tools gives exactly the 6 tools and none contains forbidden mutations."""

    async def _run() -> None:
        session_factory = sessionmaker(bind=db_session.get_bind())
        server = build_mcp_server(
            session_factory=session_factory,
            embedder_factory=lambda: FakeEmbeddingClient(),
            settings=Settings(_env_file=None, app_env="test", mcp_enabled=True),
        )
        async with Client(server) as client:
            tools_list = (await client.list_tools()).tools
            names = {t.name for t in tools_list}
            assert names == {
                "list_my_deals",
                "get_deal",
                "get_findings",
                "search_rulebook",
                "draft_reminder",
                "draft_change_request",
            }
            forbidden = ["send", "approve", "pay", "lock", "delete"]
            for name in names:
                for word in forbidden:
                    assert word not in name.lower()

    asyncio.run(_run())


def test_mcp_server_calling_tools_without_token_fails(db_session: Session) -> None:
    """Calling any tool without an authenticated access token gives is_error True."""

    async def _run() -> None:
        session_factory = sessionmaker(bind=db_session.get_bind())
        server = build_mcp_server(
            session_factory=session_factory,
            embedder_factory=lambda: FakeEmbeddingClient(),
            settings=Settings(_env_file=None, app_env="test", mcp_enabled=True),
        )
        dummy_payloads = {
            "list_my_deals": {},
            "get_deal": {"deal_id": "00000000-0000-0000-0000-000000000001"},
            "get_findings": {"deal_id": "00000000-0000-0000-0000-000000000001"},
            "search_rulebook": {"query": "sample query"},
            "draft_reminder": {
                "deal_id": "00000000-0000-0000-0000-000000000001",
                "milestone_id": "00000000-0000-0000-0000-000000000002",
                "text": "Reminder text",
            },
            "draft_change_request": {
                "deal_id": "00000000-0000-0000-0000-000000000001",
                "milestone_id": "00000000-0000-0000-0000-000000000002",
                "text": "Change request text",
            },
        }
        async with Client(server) as client:
            for tool_name, payload in dummy_payloads.items():
                r = await client.call_tool(tool_name, payload)
                assert r.is_error is True, f"Expected {tool_name} to fail without token"
                assert "Not authenticated" in r.content[0].text

    asyncio.run(_run())


def test_mcp_server_bad_deal_id_without_token_says_not_authenticated(
    db_session: Session,
) -> None:
    """A tool called with a bad deal id string still says 'Not authenticated'."""

    async def _run() -> None:
        session_factory = sessionmaker(bind=db_session.get_bind())
        server = build_mcp_server(
            session_factory=session_factory,
            embedder_factory=lambda: FakeEmbeddingClient(),
            settings=Settings(_env_file=None, app_env="test", mcp_enabled=True),
        )
        async with Client(server) as client:
            r = await client.call_tool("get_deal", {"deal_id": "not-a-valid-uuid"})
            assert r.is_error is True
            assert "Not authenticated" in r.content[0].text

    asyncio.run(_run())
