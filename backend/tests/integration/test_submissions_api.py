"""Integration tests for milestone submissions API endpoints."""

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import User
from app.db.seed import CLIENT_ID, FREELANCER_ID
from tests.integration.conftest import as_user

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "submissions"


def setup_deal_and_funded_milestone(client: TestClient) -> tuple[str, str]:
    """Helper to create a locked deal and funded milestone via API."""
    payload: dict[str, object] = {
        "title": "Tokyo cafe branding",
        "country": "JP",
        "currency": "JPY",
        "freelancer_id": str(FREELANCER_ID),
        "milestones": [
            {
                "title": "Logo design",
                "done_when": ["Concept sketches", "Final vector logo"],
                "price": 50000,
                "due_date": "2026-12-15",
            }
        ],
    }
    create_res = client.post("/deals", json=payload, headers=as_user(CLIENT_ID))
    assert create_res.status_code == 201
    deal = create_res.json()
    deal_id = deal["id"]
    content_hash = deal["latest_version"]["content_hash"]

    # Freelancer accepts version 1
    accept_res = client.post(
        f"/deals/{deal_id}/versions/1/accept",
        json={"content_hash": content_hash},
        headers=as_user(FREELANCER_ID),
    )
    assert accept_res.status_code == 200
    milestone_id = accept_res.json()["milestones"][0]["id"]

    # Client tops up
    topup_res = client.post(
        f"/deals/{deal_id}/top-up",
        json={"amount": 100000},
        headers=as_user(CLIENT_ID),
    )
    assert topup_res.status_code == 200

    # Client funds milestone 1
    fund_res = client.post(
        f"/deals/{deal_id}/milestones/{milestone_id}/actions",
        json={"action": "fund"},
        headers=as_user(CLIENT_ID),
    )
    assert fund_res.status_code == 200

    return deal_id, milestone_id


def test_multipart_201_with_fake_pdf_and_link(client: TestClient) -> None:
    """Test multipart form submission with a fake PDF and link returns 201."""
    deal_id, m1_id = setup_deal_and_funded_milestone(client)
    pdf_bytes = (FIXTURES_DIR / "fake_text.pdf").read_bytes()

    res = client.post(
        f"/deals/{deal_id}/milestones/{m1_id}/submissions",
        headers=as_user(FREELANCER_ID),
        data={
            "note": "Here is the delivered brand logo.",
            "links": ["https://example.com/preview"],
        },
        files=[("files", ("logo.pdf", pdf_bytes, "application/pdf"))],
    )
    assert res.status_code == 201
    data = res.json()
    assert data["round"] == 1
    assert data["note"] == "Here is the delivered brand logo."
    assert data["links"] == ["https://example.com/preview"]
    assert len(data["files"]) == 1

    f_out = data["files"][0]
    assert f_out["filename"] == "logo.pdf"
    assert f_out["content_type"] == "application/pdf"
    assert f_out["size_bytes"] == len(pdf_bytes)
    assert f_out["text_status"] == "ok"
    assert f_out["page_count"] == 1
    assert f_out["text_chars"] > 0
    assert "data" not in f_out
    assert "text" not in f_out


def test_file_over_5mb_returns_422(client: TestClient) -> None:
    """Test that uploading a file larger than 5 MB returns 422."""
    deal_id, m1_id = setup_deal_and_funded_milestone(client)
    big_bytes = b"%PDF-" + b"0" * (5 * 1024 * 1024)

    res = client.post(
        f"/deals/{deal_id}/milestones/{m1_id}/submissions",
        headers=as_user(FREELANCER_ID),
        data={"note": "Large file"},
        files=[("files", ("large.pdf", big_bytes, "application/pdf"))],
    )
    assert res.status_code == 422
    assert "exceeds maximum allowed size" in res.json()["detail"]


def test_list_newest_first_with_no_data_or_text_keys(client: TestClient) -> None:
    """Test GET submissions returns newest first with no data or text keys."""
    deal_id, m1_id = setup_deal_and_funded_milestone(client)
    pdf_bytes = (FIXTURES_DIR / "fake_text.pdf").read_bytes()

    # Submit round 1
    res1 = client.post(
        f"/deals/{deal_id}/milestones/{m1_id}/submissions",
        headers=as_user(FREELANCER_ID),
        data={"note": "Round 1 logo"},
        files=[("files", ("logo_v1.pdf", pdf_bytes, "application/pdf"))],
    )
    assert res1.status_code == 201

    # Client requests revision
    rev_res = client.post(
        f"/deals/{deal_id}/milestones/{m1_id}/actions",
        json={"action": "request_revision"},
        headers=as_user(CLIENT_ID),
    )
    assert rev_res.status_code == 200

    # Submit round 2
    res2 = client.post(
        f"/deals/{deal_id}/milestones/{m1_id}/submissions",
        headers=as_user(FREELANCER_ID),
        data={"note": "Round 2 revised logo"},
        files=[("files", ("logo_v2.pdf", pdf_bytes, "application/pdf"))],
    )
    assert res2.status_code == 201

    # List submissions as client
    list_res = client.get(
        f"/deals/{deal_id}/milestones/{m1_id}/submissions",
        headers=as_user(CLIENT_ID),
    )
    assert list_res.status_code == 200
    subs = list_res.json()
    assert len(subs) == 2

    # Newest first
    assert subs[0]["round"] == 2
    assert subs[0]["note"] == "Round 2 revised logo"
    assert subs[1]["round"] == 1
    assert subs[1]["note"] == "Round 1 logo"

    # Verify no data or text keys
    for s in subs:
        assert "data" not in s
        assert "text" not in s
        for f in s["files"]:
            assert "data" not in f
            assert "text" not in f
            assert "text_chars" in f
            assert "text_status" in f
            assert "size_bytes" in f


def test_stranger_returns_403(client: TestClient, db_session: Session) -> None:
    """Test that a stranger user cannot submit or view submissions on a deal."""
    deal_id, m1_id = setup_deal_and_funded_milestone(client)
    stranger_id = uuid4()
    stranger = User(
        id=stranger_id,
        email="stranger@example.test",
        display_name="Stranger",
    )
    db_session.add(stranger)
    db_session.commit()

    # Stranger GET
    get_res = client.get(
        f"/deals/{deal_id}/milestones/{m1_id}/submissions",
        headers=as_user(stranger_id),
    )
    assert get_res.status_code == 403
    assert "You are not part of this deal" in get_res.json()["detail"]

    # Stranger POST
    post_res = client.post(
        f"/deals/{deal_id}/milestones/{m1_id}/submissions",
        headers=as_user(stranger_id),
        data={"note": "Unauthorized submission attempt"},
    )
    assert post_res.status_code == 403
    assert "You are not part of this deal" in post_res.json()["detail"]
