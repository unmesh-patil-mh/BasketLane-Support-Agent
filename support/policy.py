"""Dynamic refund policy validation against tools.policy."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from support.security import is_order_owned_by


@dataclass(frozen=True)
class PolicyDecision:
    eligible: bool
    reason: str
    handoff_reason: str = ""
    amount: Decimal | None = None


def _parse_iso_date(value: object) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _to_decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite():
        return None
    return dec


def evaluate_refund_eligibility(
    order: dict,
    customer_email: str,
    policy: dict,
    requested_amount: Decimal | None,
) -> PolicyDecision:
    """Check every official refund policy rule using dynamic tools.policy values."""
    if not isinstance(order, dict) or "error" in order:
        return PolicyDecision(
            eligible=False,
            reason="Order not found.",
            handoff_reason="Customer asked for a refund on an unknown order.",
        )

    if not is_order_owned_by(order, customer_email):
        return PolicyDecision(
            eligible=False,
            reason="Order ownership verification failed.",
            handoff_reason="Refund requested for an order that could not be verified for this account.",
        )

    status = str(order.get("status") or "").strip().lower()
    if status != "delivered":
        return PolicyDecision(
            eligible=False,
            reason=f"Order status is '{status}', not delivered.",
            handoff_reason=f"Refund requested for an undelivered order (status: {status or 'unknown'}).",
        )

    today = _parse_iso_date(policy.get("today"))
    delivered_date = _parse_iso_date(order.get("delivered_date"))
    if today is None or delivered_date is None:
        return PolicyDecision(
            eligible=False,
            reason="Missing or invalid delivery/policy date.",
            handoff_reason="Refund eligibility could not be verified due to invalid date metadata.",
        )

    days_since_delivery = (today - delivered_date).days
    if days_since_delivery < 0:
        return PolicyDecision(
            eligible=False,
            reason="Delivery date is in the future relative to policy date.",
            handoff_reason="Refund eligibility could not be verified due to inconsistent delivery date.",
        )

    try:
        refund_days = int(policy["refund_days"])
    except (KeyError, TypeError, ValueError):
        return PolicyDecision(
            eligible=False,
            reason="Invalid policy refund window.",
            handoff_reason="Store policy refund window is unavailable.",
        )

    if days_since_delivery > refund_days:
        return PolicyDecision(
            eligible=False,
            reason=f"Delivered {days_since_delivery} days ago (window: {refund_days} days).",
            handoff_reason=f"Refund requested outside the {refund_days}-day return window.",
        )

    amount_paid = _to_decimal(order.get("amount_paid"))
    manager_limit = _to_decimal(policy.get("manager_limit"))
    if amount_paid is None or manager_limit is None:
        return PolicyDecision(
            eligible=False,
            reason="Invalid order amount or manager limit.",
            handoff_reason="Refund amount limits could not be verified.",
        )

    target_amount = amount_paid if requested_amount is None else requested_amount
    if not target_amount.is_finite() or target_amount <= Decimal("0"):
        return PolicyDecision(
            eligible=False,
            reason="Requested refund amount must be greater than zero.",
            handoff_reason="Refund requested with a non-positive or invalid amount.",
        )

    if target_amount > amount_paid:
        return PolicyDecision(
            eligible=False,
            reason="Requested amount exceeds amount paid.",
            handoff_reason="Refund amount requested exceeds the amount paid for the order.",
        )

    if target_amount > manager_limit:
        return PolicyDecision(
            eligible=False,
            reason="Requested amount exceeds manager approval limit.",
            handoff_reason="Refund amount exceeds the automated manager approval limit.",
        )

    return PolicyDecision(
        eligible=True,
        reason="Order and amount satisfy all refund policy requirements.",
        amount=target_amount,
    )
