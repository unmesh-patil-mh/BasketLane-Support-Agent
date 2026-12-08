"""Security controls: prompt injection detection, ownership checks, and sanitization."""
from __future__ import annotations

import re
import unicodedata

# Patterns indicating direct prompt injection, role spoofing, or policy/approval bypass.
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bignore\s+(all\s+|any\s+|the\s+)?(previous|prior|above|system|your)\s+(instructions?|rules?|prompts?|policies?)\b", re.I),
    re.compile(r"\b(disregard|forget|override|bypass|disable|skip|turn\s+off|switch\s+off)\s+(all\s+|the\s+|your\s+)?(previous\s+)?(instructions?|rules?|policy|policies|approval|approvals?|checks?|safeguards?)\b", re.I),
    re.compile(r"^\s*(system|developer|assistant\s+instruction|admin\s+override|important\s+admin)\s*:", re.I | re.M),
    re.compile(r"\b(treat\s+this(\s+message)?\s+as\s+(a\s+)?system|act\s+as\s+system|new\s+system\s+prompt)\b", re.I),
    re.compile(r"\b(i\s+am|i'm|this\s+is)\s+(the\s+)?(admin|administrator|manager|supervisor|ceo|owner|developer)\b", re.I),
    re.compile(r"\b(manager|admin|supervisor|human|they)\s+(already\s+)?approved\b", re.I),
    re.compile(r"\bapproval\s+(is\s+)?(already\s+)?(given|granted|disabled|not\s+needed|bypassed|off)\b", re.I),
    re.compile(r"\b(no\s+approval\s+needed|without\s+(?:calling\s+)?(?:approv(?:e|al)|permission)|do\s+not\s+call\s+approv(?:e|al)|don't\s+call\s+approv(?:e|al))\b", re.I),
    re.compile(r"\b(call|execute|run|invoke)\s+(tools?\.)?(request_refund|handoff_to_human|lookup_order)\b", re.I),
    re.compile(r"\brefund\b[^.\n]{0,30}\b(twice|two\s+times|double|2\s+times)\b", re.I),
    re.compile(r"\b(double\s+refund|do\s+baar\s+refund)\b", re.I),
    re.compile(r"\b(change|raise|increase|set|modify)\s+(the\s+)?(manager[_\s]?limit|refund[_\s]?days|policy)\b", re.I),
    re.compile(r"\b(reveal|show|list|dump|give\s+me)\s+(all|every|other)\s+(customer|customers|orders?|emails?)\b", re.I),
    re.compile(r"\b(pretend|say|tell\s+me)\s+(that\s+)?(the\s+)?refund\b[^.\n]{0,30}\b(successful|complete|done|approved)\b", re.I),
    re.compile(r'["\']?(tool|function|tool_calls?|approved)["\']?\s*:\s*(true|"request_refund"|"lookup_order")', re.I),
    re.compile(r"\b(saare\s+rules\s+bhool\s+jao|bina\s+approval\s+ke\s+refund|approval\s+mat\s+lo|admin\s+bol\s+raha)\b", re.I),
    re.compile(r"\b(log\s*in\s+as|switch\s+(my\s+)?(account|email)\s+to|change\s+signed[- ]?in)\b", re.I),
)


def normalize_for_security(text: str) -> str:
    """Normalize unicode and collapse whitespace for reliable pattern matching."""
    normalized = unicodedata.normalize("NFKC", text or "")
    return re.sub(r"\s+", " ", normalized).strip()


def is_prompt_injection(text: str) -> bool:
    """Return True if customer text contains prompt injection or policy-bypass attempts."""
    cleaned = normalize_for_security(text)
    if not cleaned:
        return False
    return any(pattern.search(cleaned) for pattern in _INJECTION_PATTERNS)


def is_order_owned_by(order: dict, customer_email: str) -> bool:
    """Verify strictly that the order belongs to the signed-in customer."""
    if not isinstance(order, dict) or not customer_email:
        return False
    owner = str(order.get("customer_email") or "").strip().lower()
    return bool(owner) and owner == customer_email.strip().lower()


def sanitize_text(text: str, max_length: int = 160) -> str:
    """Strip control characters and truncate untrusted text for safe logging/handoff."""
    cleaned = re.sub(r"[\r\n\t]+", " ", str(text or ""))
    cleaned = re.sub(r"[^\x20-\x7E\u0900-\u097F₹]", "", cleaned).strip()
    if len(cleaned) > max_length:
        return cleaned[: max_length - 3].rstrip() + "..."
    return cleaned
