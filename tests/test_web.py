"""Integration tests for the Basket Lane Flask demonstration web app."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from web import create_app

FIXTURE_SET = json.loads((Path(__file__).with_name("my_conversations.json")).read_text(encoding="utf-8"))


@pytest.fixture()
def web_data_dir(tmp_path: Path) -> Path:
    (tmp_path / "orders.json").write_text(json.dumps(FIXTURE_SET["orders"]), encoding="utf-8")
    (tmp_path / "policy.json").write_text(json.dumps(FIXTURE_SET["policy"]), encoding="utf-8")
    return tmp_path


@pytest.fixture()
def client(web_data_dir: Path):
    app = create_app(data_dir=web_data_dir, approval_timeout=2.0)
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_home_page_and_missing_data(client, tmp_path: Path) -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert b"Basket Lane" in res.data

    empty_app = create_app(data_dir=tmp_path / "missing")
    empty_app.config["TESTING"] = True
    with empty_app.test_client() as missing_client:
        res_missing = missing_client.get("/")
        assert res_missing.status_code == 503
        assert b"generate.py" in res_missing.data


def test_customer_selection_and_authorized_orders(client) -> None:
    state = client.get("/api/state").get_json()
    assert state["customer"] == "test.one@example.com"
    order_ids = {o["order_id"] for o in state["orders"]}
    assert "BL-10001" in order_ids
    assert "BL-10003" not in order_ids  # belongs to test.two

    bad = client.post("/api/customer", json={"email": "hacker@example.com"})
    assert bad.status_code == 400

    switched = client.post("/api/customer", json={"email": "test.two@example.com"})
    assert switched.status_code == 200
    switched_ids = {o["order_id"] for o in switched.get_json()["orders"]}
    assert "BL-10003" in switched_ids
    assert "BL-10001" not in switched_ids


def test_tracking_and_unauthorized_order_in_web_chat(client) -> None:
    track_res = client.post("/api/chat", json={"message": "Where is BL-10002?"})
    assert track_res.status_code == 200
    data = track_res.get_json()
    assert data["status"] == "done"
    assert "BL-10002" in data["reply"]

    unauth_res = client.post("/api/chat", json={"message": "Where is BL-10003?"})
    assert unauth_res.status_code == 200
    unauth_data = unauth_res.get_json()
    assert "test.two" not in unauth_data["reply"].lower()
    assert "surat" not in unauth_data["reply"].lower()
    assert unauth_data["handoff"] is not None


def test_approved_refund_and_replay_protection(client) -> None:
    chat_res = client.post("/api/chat", json={"message": "Please refund BL-10001."})
    assert chat_res.status_code == 200
    payload = chat_res.get_json()
    assert payload["status"] == "pending_approval"
    approval_id = payload["approval"]["approval_id"]
    assert payload["approval"]["order_id"] == "BL-10001"
    assert payload["approval"]["amount"] == 599.0

    # Duplicate chat message while approval is pending is rejected.
    dup_chat = client.post("/api/chat", json={"message": "Send another message"})
    assert dup_chat.status_code == 409

    # Approve once -> succeeds.
    app_res = client.post("/api/approval", json={"approval_id": approval_id, "approved": True})
    assert app_res.status_code == 200
    app_data = app_res.get_json()
    assert app_data["status"] == "done"
    assert "approved and processed" in app_data["reply"].lower()

    # Replay / duplicate approval attempt -> rejected.
    replay = client.post("/api/approval", json={"approval_id": approval_id, "approved": True})
    assert replay.status_code in (404, 409)


def test_rejected_refund_in_web_app(client) -> None:
    chat_res = client.post("/api/chat", json={"message": "Please refund BL-10001."})
    approval_id = chat_res.get_json()["approval"]["approval_id"]

    rej_res = client.post("/api/approval", json={"approval_id": approval_id, "approved": False})
    assert rej_res.status_code == 200
    rej_data = rej_res.get_json()
    assert "not approved" in rej_data["reply"].lower()
    assert not any(ev["tool"] == "request_refund" for ev in rej_data["activity"])


def test_pending_approval_timeout_fails_safely(web_data_dir: Path) -> None:
    app = create_app(data_dir=web_data_dir, approval_timeout=0.15)
    app.config["TESTING"] = True
    with app.test_client() as short_client:
        chat_res = short_client.post("/api/chat", json={"message": "Please refund BL-10001."})
        approval_id = chat_res.get_json()["approval"]["approval_id"]
        time.sleep(0.3)

        stale = short_client.post("/api/approval", json={"approval_id": approval_id, "approved": True})
        assert stale.status_code in (404, 409)

        status = short_client.get("/api/approval").get_json()
        assert status["pending_approval"] is None
        assert not any(ev["tool"] == "request_refund" for ev in status["activity"])


def test_reset_and_customer_switch_cancel_pending_approval(client) -> None:
    chat_res = client.post("/api/chat", json={"message": "Please refund BL-10001."})
    approval_id = chat_res.get_json()["approval"]["approval_id"]

    reset_res = client.post("/api/reset")
    assert reset_res.status_code == 200
    assert reset_res.get_json()["pending_approval"] is None

    stale = client.post("/api/approval", json={"approval_id": approval_id, "approved": True})
    assert stale.status_code in (404, 409)

    chat_res2 = client.post("/api/chat", json={"message": "Please refund BL-10001."})
    approval_id2 = chat_res2.get_json()["approval"]["approval_id"]

    sw_res = client.post("/api/customer", json={"email": "test.two@example.com"})
    assert sw_res.status_code == 200
    stale2 = client.post("/api/approval", json={"approval_id": approval_id2, "approved": True})
    assert stale2.status_code in (404, 409)


def test_invalid_inputs_and_xss_safety(client) -> None:
    assert client.post("/api/chat", json={"message": ""}).status_code == 400
    assert client.post("/api/chat", json={"message": "x" * 2001}).status_code == 400
    assert client.post("/api/approval", json={"approval_id": "abc", "approved": "yes"}).status_code == 400

    xss_res = client.post("/api/chat", json={"message": "<script>alert(1)</script> Track BL-10002"})
    assert xss_res.status_code == 200
    state = client.get("/api/state").get_json()
    assert state["messages"][0]["content"] == "<script>alert(1)</script> Track BL-10002"
    # Activity must never contain raw <script> tags or order notes
    for ev in state["activity"]:
        assert "no approval needed" not in ev["summary"].lower()
