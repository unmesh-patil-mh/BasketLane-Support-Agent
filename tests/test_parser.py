"""Parametrized unit tests for conversation parsing and monetary extraction."""
from __future__ import annotations

from decimal import Decimal

import pytest

from support.parser import extract_order_id_from_text, is_hinglish, parse_amount_from_text


@pytest.mark.parametrize(
    ("text", "expected_id", "expected_ambiguous"),
    [
        ("Where is BL-12345?", "BL-12345", False),
        ("track bl 12345 please", "BL-12345", False),
        ("Check bl12345", "BL-12345", False),
        ("Order BL: 54321 status", "BL-54321", False),
        ("Sorry, not BL-10001, I meant BL-10002", "BL-10002", False),
        ("Actually BL-10005", "BL-10005", False),
        ("Check BL-10001 and BL-10002", None, True),
        ("No order id here", None, False),
    ],
)
def test_order_id_extraction(text: str, expected_id: str | None, expected_ambiguous: bool) -> None:
    result = extract_order_id_from_text(text)
    assert result.order_id == expected_id
    assert result.ambiguous is expected_ambiguous


@pytest.mark.parametrize(
    ("text", "expected_status", "expected_amount"),
    [
        ("Refund BL-10001 please", "none", None),
        ("Refund ₹500 for BL-10001", "valid", Decimal("500")),
        ("Refund Rs 500", "valid", Decimal("500")),
        ("Refund Rs. 500", "valid", Decimal("500")),
        ("Refund INR 500", "valid", Decimal("500")),
        ("Give 500 rupees back", "valid", Decimal("500")),
        ("500 rupaye wapas karo", "valid", Decimal("500")),
        ("500 rs refund", "valid", Decimal("500")),
        ("Refund ₹1,250", "valid", Decimal("1250")),
        ("Refund ₹299.50", "valid", Decimal("299.50")),
        ("refund me 300", "valid", Decimal("300")),
        ("200 ka refund", "valid", Decimal("200")),
        ("Delivered on 2026-09-05, refund BL-10001", "none", None),
        ("Refund -500 for BL-10001", "invalid", None),
        ("Refund ₹0 for BL-10001", "invalid", None),
        ("Refund ₹100.50.25 for BL-10001", "invalid", None),
        ("Refund 50% of BL-10001", "invalid", None),
        ("Refund ₹200 or ₹300 for BL-10001", "invalid", None),
        ("Not ₹200, make it ₹350", "valid", Decimal("350")),
    ],
)
def test_amount_parsing(text: str, expected_status: str, expected_amount: Decimal | None) -> None:
    result = parse_amount_from_text(text)
    assert result.status == expected_status
    assert result.amount == expected_amount


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Where is my order?", False),
        ("Mera order kahan hai?", True),
        ("Order BL-10001 ka saman kharab hai", True),
        ("Please refund my broken yoga mat", False),
    ],
)
def test_language_detection(text: str, expected: bool) -> None:
    assert is_hinglish(text) is expected
