"""HTTP routes for Basket Lane — Support Desk."""
from __future__ import annotations

import uuid

from flask import Blueprint, current_app, jsonify, render_template, request, session

from web.services import (
    SESSION_MANAGER,
    STORE_CACHE,
    get_authorized_orders,
    get_customers,
    start_chat_turn,
    submit_approval_decision,
)

bp = Blueprint("support_desk", __name__)


def _get_store():
    return STORE_CACHE.load(current_app.config["DATA_DIR"])


def _get_session_state(orders: list[dict]):
    customers = get_customers(orders)
    if not customers:
        raise ValueError("No customers found in generated store data.")
    sid = session.get("sid")
    if not sid:
        sid = uuid.uuid4().hex
        session["sid"] = sid
    return SESSION_MANAGER.get_or_create(sid, customers[0]["email"]), customers


@bp.get("/")
def index():
    try:
        orders, policy = _get_store()
    except FileNotFoundError as exc:
        return render_template("missing_data.html", message=str(exc)), 503

    state, customers = _get_session_state(orders)
    return render_template(
        "index.html",
        policy=policy,
        customers=customers,
        current_customer=state.customer_email,
    )


@bp.get("/api/state")
def api_state():
    try:
        orders, policy = _get_store()
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 503

    state, customers = _get_session_state(orders)
    with state.lock:
        pending = None
        if state.pending_approval and not state.pending_approval.resolved:
            p = state.pending_approval
            pending = {
                "approval_id": p.approval_id,
                "order_id": p.order_id,
                "amount": p.amount,
                "reason": p.reason,
                "currency": p.currency,
                "policy_checks": p.policy_checks,
            }
        payload = {
            "customer": state.customer_email,
            "customers": customers,
            "orders": get_authorized_orders(orders, state.customer_email),
            "policy": policy,
            "messages": list(state.messages),
            "activity": list(state.activity),
            "handoff": state.handoff,
            "pending_approval": pending,
            "in_flight": state.in_flight,
            "suggestions": list(state.suggestions),
            "mode": state.mode,
        }
    return jsonify(payload)


@bp.post("/api/customer")
def api_select_customer():
    try:
        orders, _policy = _get_store()
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 503

    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    state, customers = _get_session_state(orders)
    valid_emails = {c["email"] for c in customers}
    if email not in valid_emails:
        return jsonify({"error": "Invalid customer selection."}), 400

    SESSION_MANAGER.reset_session(state, new_customer=email)
    return jsonify({
        "customer": state.customer_email,
        "orders": get_authorized_orders(orders, state.customer_email),
        "messages": [],
        "activity": [],
        "handoff": None,
        "pending_approval": None,
        "suggestions": [],
        "mode": "answered",
    })


@bp.get("/api/orders")
def api_orders():
    try:
        orders, _policy = _get_store()
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 503

    state, _customers = _get_session_state(orders)
    return jsonify({
        "customer": state.customer_email,
        "orders": get_authorized_orders(orders, state.customer_email),
    })


@bp.post("/api/chat")
def api_chat():
    try:
        orders, policy = _get_store()
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 503

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON request body."}), 400

    message = data.get("message")
    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "Message cannot be empty."}), 400
    if len(message) > 2000:
        return jsonify({"error": "Message exceeds 2000 character limit."}), 400

    state, _customers = _get_session_state(orders)
    result = start_chat_turn(
        state=state,
        user_text=message.strip(),
        orders=orders,
        policy=policy,
        approval_timeout=float(current_app.config["APPROVAL_TIMEOUT"]),
    )
    status_code = result.pop("status_code", 200)
    return jsonify(result), status_code


@bp.get("/api/approval")
def api_approval_status():
    try:
        orders, _policy = _get_store()
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 503

    state, _customers = _get_session_state(orders)
    with state.lock:
        p = state.pending_approval
        pending = None
        if p and not p.resolved:
            pending = {
                "approval_id": p.approval_id,
                "order_id": p.order_id,
                "amount": p.amount,
                "reason": p.reason,
                "currency": p.currency,
                "policy_checks": p.policy_checks,
            }
        return jsonify({
            "pending_approval": pending,
            "in_flight": state.in_flight,
            "messages": list(state.messages),
            "activity": list(state.activity),
            "handoff": state.handoff,
        })


@bp.post("/api/approval")
def api_approval_decision():
    try:
        orders, _policy = _get_store()
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 503

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON request body."}), 400

    approval_id = data.get("approval_id")
    approved = data.get("approved")
    if not isinstance(approval_id, str) or not approval_id.strip():
        return jsonify({"error": "approval_id is required."}), 400
    if not isinstance(approved, bool):
        return jsonify({"error": "approved must be a boolean."}), 400

    state, _customers = _get_session_state(orders)
    result = submit_approval_decision(state, approval_id.strip(), approved)
    status_code = result.pop("status_code", 200)
    return jsonify(result), status_code


@bp.get("/api/activity")
def api_activity():
    try:
        orders, _policy = _get_store()
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 503

    state, _customers = _get_session_state(orders)
    with state.lock:
        return jsonify({
            "activity": list(state.activity),
            "handoff": state.handoff,
        })


@bp.post("/api/reset")
def api_reset():
    try:
        orders, _policy = _get_store()
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 503

    state, _customers = _get_session_state(orders)
    SESSION_MANAGER.reset_session(state)
    return jsonify({
        "status": "reset",
        "customer": state.customer_email,
        "messages": [],
        "activity": [],
        "handoff": None,
        "pending_approval": None,
        "suggestions": [],
        "mode": "answered",
    })
