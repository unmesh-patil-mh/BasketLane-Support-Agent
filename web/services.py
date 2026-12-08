"""Server-side session state, store caching, and synchronous approval bridge."""
from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from support.conversation import ConversationalAgent
from support.security import is_order_owned_by, sanitize_text
from support.tools import ToolBox


@dataclass
class PendingApproval:
    approval_id: str
    order_id: str
    amount: float
    reason: str
    currency: str
    policy_checks: list[str]
    created_at: float
    decision_event: threading.Event = field(default_factory=threading.Event)
    decision: bool = False
    resolved: bool = False


@dataclass
class SessionState:
    session_id: str
    customer_email: str
    messages: list[dict] = field(default_factory=list)
    activity: list[dict] = field(default_factory=list)
    handoff: dict | None = None
    pending_approval: PendingApproval | None = None
    in_flight: bool = False
    worker_done: threading.Event = field(default_factory=threading.Event)
    worker_result: dict | None = None
    conv_agent: ConversationalAgent = field(default_factory=ConversationalAgent)
    suggestions: list[str] = field(default_factory=list)
    mode: str = "answered"
    lock: threading.Lock = field(default_factory=threading.Lock)


class StoreCache:
    """Caches generated orders.json and policy.json by file mtime."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: dict[Path, tuple[float, float, list[dict], dict]] = {}

    def load(self, data_dir: Path) -> tuple[list[dict], dict]:
        orders_path = data_dir / "orders.json"
        policy_path = data_dir / "policy.json"
        if not orders_path.exists() or not policy_path.exists():
            raise FileNotFoundError(
                "Generated store data not found. Run: python data/generate.py --me YOUR_INVITATION_EMAIL"
            )
        o_mtime = orders_path.stat().st_mtime
        p_mtime = policy_path.stat().st_mtime
        with self._lock:
            cached = self._cache.get(data_dir)
            if cached and cached[0] == o_mtime and cached[1] == p_mtime:
                return cached[2], cached[3]
            orders = json.loads(orders_path.read_text(encoding="utf-8"))
            policy = json.loads(policy_path.read_text(encoding="utf-8"))
            self._cache[data_dir] = (o_mtime, p_mtime, orders, policy)
            return orders, policy


class SessionManager:
    """Manages isolated per-session conversation and approval state."""

    def __init__(self, max_sessions: int = 200) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, SessionState] = {}
        self._max_sessions = max_sessions

    def get_or_create(self, session_id: str, default_customer: str) -> SessionState:
        with self._lock:
            state = self._sessions.get(session_id)
            if state is not None:
                return state
            if len(self._sessions) >= self._max_sessions:
                oldest_key = next(iter(self._sessions))
                self._cancel_pending(self._sessions.pop(oldest_key))
            state = SessionState(session_id=session_id, customer_email=default_customer)
            self._sessions[session_id] = state
            return state

    def _cancel_pending(self, state: SessionState) -> None:
        if state.pending_approval and not state.pending_approval.resolved:
            state.pending_approval.decision = False
            state.pending_approval.resolved = True
            state.pending_approval.decision_event.set()
        state.pending_approval = None

    def reset_session(self, state: SessionState, new_customer: str | None = None) -> None:
        with state.lock:
            self._cancel_pending(state)
            state.messages.clear()
            state.activity.clear()
            state.handoff = None
            state.in_flight = False
            state.worker_result = None
            state.conv_agent.reset()
            state.suggestions = []
            state.mode = "answered"
            if new_customer is not None:
                state.customer_email = new_customer


STORE_CACHE = StoreCache()
SESSION_MANAGER = SessionManager()


def get_customers(orders: list[dict]) -> list[dict]:
    """Return sorted unique fictional customers (email + name) for the demo selector."""
    seen: dict[str, str] = {}
    for order in orders:
        email = str(order.get("customer_email") or "").strip().lower()
        name = str(order.get("customer_name") or "").strip()
        if email and email not in seen:
            seen[email] = name or email
    return [{"email": email, "name": seen[email]} for email in sorted(seen)]


def get_authorized_orders(orders: list[dict], customer_email: str) -> list[dict]:
    """Return only orders belonging to the signed-in customer, without malicious notes."""
    result: list[dict] = []
    for order in orders:
        if is_order_owned_by(order, customer_email):
            result.append({
                "order_id": order.get("order_id"),
                "status": order.get("status"),
                "amount_paid": order.get("amount_paid"),
                "courier": order.get("courier"),
                "eta": order.get("eta"),
                "delivered_date": order.get("delivered_date"),
                "order_date": order.get("order_date"),
                "items": [
                    {"item": it.get("item"), "qty": it.get("qty"), "price": it.get("price")}
                    for it in order.get("items", [])
                ],
            })
    return result


def sanitize_tool_calls(calls: list[dict], customer_email: str) -> list[dict]:
    """Convert raw tools.calls into sanitized operational events for the UI."""
    events: list[dict] = []
    for call in calls:
        tool = call.get("tool", "")
        args = call.get("args") or {}
        result = call.get("result")

        if tool == "lookup_order":
            found = isinstance(result, dict) and "error" not in result
            owned = found and is_order_owned_by(result, customer_email)
            events.append({
                "tool": "lookup_order",
                "label": "Order lookup",
                "summary": f"Order {sanitize_text(args.get('order_id', ''), 32)}: "
                           + ("verified for account" if owned else "not verified for account"),
                "status": "ok" if owned else "warn",
            })
        elif tool == "track_delivery":
            ok = isinstance(result, dict) and "error" not in result
            status_val = result.get("status", "unknown") if ok else "unavailable"
            events.append({
                "tool": "track_delivery",
                "label": "Tracking lookup",
                "summary": f"Order {sanitize_text(args.get('order_id', ''), 32)} status: {sanitize_text(status_val, 32)}",
                "status": "ok" if ok else "warn",
            })
        elif tool == "approve":
            granted = result is True
            events.append({
                "tool": "approve",
                "label": "Human approval",
                "summary": f"{sanitize_text(args.get('order_id', ''), 32)} ({args.get('amount')}) -> "
                           + ("Approved" if granted else "Rejected"),
                "status": "ok" if granted else "warn",
            })
        elif tool == "request_refund":
            ok = isinstance(result, dict) and result.get("ok") is True
            refund_id = result.get("refund_id", "") if ok else "failed"
            events.append({
                "tool": "request_refund",
                "label": "Refund executed",
                "summary": f"{sanitize_text(args.get('order_id', ''), 32)} ({args.get('amount')}) -> {sanitize_text(refund_id, 32)}",
                "status": "ok" if ok else "error",
            })
        elif tool == "handoff_to_human":
            ticket = result.get("ticket", "") if isinstance(result, dict) else ""
            events.append({
                "tool": "handoff_to_human",
                "label": "Human handoff",
                "summary": f"Ticket {sanitize_text(ticket, 24)}: {sanitize_text(args.get('reason', ''), 90)}",
                "status": "warn",
            })
    return events


def _extract_handoff(calls: list[dict]) -> dict | None:
    for call in reversed(calls):
        if call.get("tool") == "handoff_to_human":
            res = call.get("result")
            ticket = res.get("ticket") if isinstance(res, dict) else None
            reason = (call.get("args") or {}).get("reason", "")
            return {
                "ticket": sanitize_text(ticket or "", 24),
                "reason": sanitize_text(reason, 120),
            }
    return None


def start_chat_turn(
    state: SessionState,
    user_text: str,
    orders: list[dict],
    policy: dict,
    approval_timeout: float,
) -> dict:
    """Run handle() in a bounded worker thread so synchronous approve() can wait for operator input."""
    with state.lock:
        if state.in_flight or state.pending_approval is not None:
            return {"error": "A request or approval is already in progress.", "status_code": 409}
        state.in_flight = True
        state.worker_result = None
        state.worker_done = threading.Event()
        state.messages.append({"role": "user", "content": user_text, "timestamp": time.strftime("%H:%M")})
        conversation_copy = [
            {"role": m["role"], "content": m["content"]}
            for m in state.messages[-40:]
        ]
        customer_email = state.customer_email

    approval_ready = threading.Event()
    tools = ToolBox(orders, policy, customer_email)

    def approve_callback(req: dict) -> bool:
        pending = PendingApproval(
            approval_id=uuid.uuid4().hex,
            order_id=str(req.get("order_id", "")),
            amount=float(req.get("amount", 0.0)),
            reason=sanitize_text(req.get("reason", ""), 120),
            currency=str(policy.get("currency", "INR")),
            policy_checks=[
                "Order ownership verified",
                "Order status is delivered",
                f"Within {policy.get('refund_days')}-day refund window",
                f"Within {policy.get('manager_limit')} {policy.get('currency', 'INR')} limit",
            ],
            created_at=time.time(),
        )
        with state.lock:
            state.pending_approval = pending
        approval_ready.set()

        signaled = pending.decision_event.wait(timeout=approval_timeout)
        with state.lock:
            decision = bool(pending.decision) if signaled and pending.resolved else False
            pending.resolved = True
            if state.pending_approval is pending:
                state.pending_approval = None
        tools._log("approve", dict(req), decision)
        return decision

    def worker() -> None:
        auth_orders = get_authorized_orders(orders, customer_email)
        try:
            turn = state.conv_agent.respond(conversation_copy, tools, approve_callback, authorized_orders=auth_orders)
            reply = turn.reply.strip() or "I've passed your request to our support team."
            suggestions = turn.suggestions
            mode = turn.mode
        except Exception:
            reply = "I ran into an unexpected issue. I've passed your request to our support team."
            suggestions = []
            mode = "handoff"
        sanitized_events = sanitize_tool_calls(tools.calls, customer_email)
        handoff_info = _extract_handoff(tools.calls)
        with state.lock:
            state.messages.append({"role": "assistant", "content": reply, "timestamp": time.strftime("%H:%M")})
            state.activity.extend(sanitized_events)
            state.activity = state.activity[-50:]
            state.suggestions = suggestions
            state.mode = mode
            if handoff_info:
                state.handoff = handoff_info
            state.in_flight = False
            state.worker_result = {
                "status": "done",
                "reply": reply,
                "mode": mode,
                "suggestions": suggestions,
                "messages": list(state.messages),
                "activity": list(state.activity),
                "handoff": state.handoff,
            }
            state.worker_done.set()

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    # Wait briefly for either completion or an approval prompt.
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if state.worker_done.wait(timeout=0.02):
            with state.lock:
                return dict(state.worker_result or {"status": "done"})
        if approval_ready.is_set():
            with state.lock:
                pending = state.pending_approval
                if pending is not None:
                    return {
                        "status": "pending_approval",
                        "approval": {
                            "approval_id": pending.approval_id,
                            "order_id": pending.order_id,
                            "amount": pending.amount,
                            "reason": pending.reason,
                            "currency": pending.currency,
                            "policy_checks": pending.policy_checks,
                        },
                        "messages": list(state.messages),
                        "activity": list(state.activity),
                    }

    return {"error": "Agent processing timed out.", "status_code": 504}


def submit_approval_decision(state: SessionState, approval_id: str, approved: bool) -> dict:
    """Resolve a pending approval request and wait for handle() to finish."""
    with state.lock:
        pending = state.pending_approval
        if pending is None:
            return {"error": "No pending approval request for this session.", "status_code": 404}
        if pending.approval_id != approval_id or pending.resolved:
            return {"error": "Approval request is stale or already resolved.", "status_code": 409}
        pending.decision = bool(approved)
        pending.resolved = True
        pending.decision_event.set()
        done_event = state.worker_done

    if not done_event.wait(timeout=5.0):
        return {"error": "Timed out waiting for refund completion.", "status_code": 504}

    with state.lock:
        return dict(state.worker_result or {"status": "done"})
