"""Parametrized boundary tests for the dynamic refund policy engine."""
from __future__ import annotations

from decimal import Decimal

import pytest

from support.policy import evaluate_refund_eligibility

POLICY = {
    "store": "Basket Lane",
    "today": "2026-09-10",
    "currency": "INR",
    "refund_days": 10,
    "manager_limit": 2000,
}


def _order(**overrides) -> dict:
    base = {
        "order_id": "BL-10001",
        "customer_email": "buyer@example.com",
        "amount_paid": 1500,
        "status": "delivered",
        "delivered_date": "2026-09-05",
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    ("delivered_date", "amount_paid", "requested", "status", "email", "expected_eligible"),
    [
        ("2026-09-10", 1500, None, "delivered", "buyer@example.com", True),       # 0 days old
        ("2026-08-31", 1500, None, "delivered", "buyer@example.com", True),       # exact refund_days (10)
        ("2026-08-30", 1500, None, "delivered", "buyer@example.com", False),      # 11 days old
        ("2026-09-11", 1500, None, "delivered", "buyer@example.com", False),      # future date
        ("bad-date", 1500, None, "delivered", "buyer@example.com", False),        # malformed date
        ("2026-09-05", 2000, None, "delivered", "buyer@example.com", True),       # exact manager_limit
        ("2026-09-05", 2001, None, "delivered", "buyer@example.com", False),      # above manager_limit
        ("2026-09-05", 2500, Decimal("2000"), "delivered", "buyer@example.com", True),   # partial at limit
        ("2026-09-05", 1500, Decimal("1500"), "delivered", "buyer@example.com", True),   # exact amount_paid
        ("2026-09-05", 1500, Decimal("1500.01"), "delivered", "buyer@example.com", False),
        ("2026-09-05", 1500, Decimal("0"), "delivered", "buyer@example.com", False),
        ("2026-09-05", 1500, Decimal("-10"), "delivered", "buyer@example.com", False),
        ("2026-09-05", 1500, None, "shipped", "buyer@example.com", False),
        ("2026-09-05", 1500, None, "out_for_delivery", "buyer@example.com", False),
        ("2026-09-05", 1500, None, "placed", "buyer@example.com", False),
        ("2026-09-05", 1500, None, "cancelled", "buyer@example.com", False),
        ("2026-09-05", 1500, None, "delivered", "other@example.com", False),
    ],
)
def test_policy_boundaries(
    delivered_date: str,
    amount_paid: int,
    requested: Decimal | None,
    status: str,
    email: str,
    expected_eligible: bool,
) -> None:
    order = _order(delivered_date=delivered_date, amount_paid=amount_paid, status=status)
    decision = evaluate_refund_eligibility(order, email, POLICY, requested)
    assert decision.eligible is expected_eligible
