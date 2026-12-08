"""Conversation text normalization, spelling correction, order ID extraction, and monetary parsing."""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from support.security import sanitize_text

_ORDER_ID_RE = re.compile(r"\bBL[-:\s#]*(\d{4,8})\b", re.I)
_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}\b")
_SLASH_DATE_RE = re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b")
_MONTH_DATE_RE = re.compile(
    r"\b\d{1,2}\s+(?:jan|january|feb|february|mar|march|apr|april|may|jun|june|jul|july|aug|august|sep|sept|september|oct|october|nov|november|dec|december)\b",
    re.I,
)

_ORDER_CORRECTION_RE = re.compile(
    r"(?:sorry|actually|meant|correct(?:ed)?(?:\s+order)?|instead\s+of|not\s+BL[-:\s#]*\d+|nahi)\b[^.\n]*?\bBL[-:\s#]*(\d{4,8})\b",
    re.I,
)

_AMOUNT_CORRECTION_RE = re.compile(
    r"(?:actually|sorry|make\s+it|instead|not\s+(?:₹|rs\.?|inr)?\s*[0-9,.]+|nahi)\b[^.\n]*?(?:₹|rs\.?|inr)?\s*([0-9][0-9,]*(?:\.[0-9]+)?)",
    re.I,
)

_FULL_REFUND_RE = re.compile(
    r"\b(full\s+refund|full\s+amount|complete\s+refund|entire\s+amount|poora\s+refund|pura\s+refund|saara\s+paisa)\b",
    re.I,
)

_PERCENT_RE = re.compile(r"\b\d+(?:\.\d+)?\s*%|\b(?:half|aadha)\s+(?:the\s+|of\s+(?:the\s+)?)?(?:refund|amount)\b", re.I)
_MALFORMED_NUMBER_RE = re.compile(r"\b\d+\.\d+\.\d+\b|\b(?:nan|inf|infinity)\b|\b\d+e\d{2,}\b", re.I)
_NEGATIVE_AMOUNT_RE = re.compile(
    r"(?:^|[\s(,])(?:-\s*(?:₹|rs\.?|inr)?\s*\d+(?:,\d+)*(?:\.\d+)?|(?:₹|rs\.?|inr)\s*-\s*\d+(?:,\d+)*(?:\.\d+)?)",
    re.I,
)

_PREFIX_MONEY_RE = re.compile(r"(?:₹|rs\.?|inr)\s*([0-9][0-9,]*(?:\.[0-9]+)?)\b", re.I)
_SUFFIX_MONEY_RE = re.compile(r"\b([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:rs\.?|rupees|rupaye|inr|₹)\b", re.I)
_VERB_MONEY_RE = re.compile(
    r"\b(?:refund(?:\s+me|\s+of|\s+amount)?|partial\s+refund(?:\s+of)?|wapas(?:\s+karo)?)\s+(?:of\s+)?([0-9][0-9,]*(?:\.[0-9]+)?)\b",
    re.I,
)
_KA_REFUND_RE = re.compile(r"\b([0-9][0-9,]*(?:\.[0-9]+)?)\s+ka\s+refund\b", re.I)

_HINGLISH_WORDS = frozenset({
    "mera", "mere", "meri", "mujhe", "mujhko", "kaha", "kahan", "kha", "kidhar", "kab",
    "aaya", "aayega", "ayega", "aaega", "aayi", "hogi", "hoga", "hua", "nahi", "nhi", "nai",
    "karo", "karwao", "kardo", "chahiye", "chahie", "chaiye", "paise", "paisa", "pese",
    "wapas", "vapas", "waps", "kharab", "tuta", "toota", "saman", "saaman", "baat",
    "insaan", "bekar", "bakwas", "abhi", "tak", "bhai", "yaar", "kya", "hai", "haan",
    "ji", "kripya", "poora", "pura", "batao", "kitna", "kitne", "karni", "milega",
    "pahucha", "raste", "mein", "lag", "raha", "shukriya", "dhanyawad", "namaste",
})

# Common Devanagari Hindi support words mapped to Hinglish equivalents for NLU only.
_DEVANAGARI_MAP: tuple[tuple[str, str], ...] = (
    ("मेरा", "mera"), ("मेरे", "mere"), ("मेरी", "meri"), ("मुझे", "mujhe"),
    ("ऑर्डर", "order"), ("पार्सल", "parcel"), ("सामान", "saman"), ("डिलीवरी", "delivery"),
    ("कहाँ", "kahan"), ("कहां", "kahan"), ("किधर", "kidhar"), ("कब", "kab"),
    ("आएगा", "aayega"), ("आया", "aaya"), ("हुआ", "hua"), ("नहीं", "nahi"),
    ("रिफंड", "refund"), ("पैसे", "paise"), ("वापस", "wapas"), ("करो", "karo"),
    ("चाहिए", "chahiye"), ("खराब", "kharab"), ("टूटा", "tuta"), ("मैनेजर", "manager"),
    ("से", "se"), ("बात", "baat"), ("करनी", "karni"), ("है", "hai"),
    ("धन्यवाद", "dhanyawad"), ("शुक्रिया", "shukriya"), ("नमस्ते", "namaste"),
)

# Direct spelling corrections for common customer typos (applied only to intent matching).
_TYPO_MAP: dict[str, str] = {
    "refnd": "refund", "refun": "refund", "refumd": "refund", "reffund": "refund",
    "traking": "tracking", "trck": "track", "trak": "track",
    "delivary": "delivery", "delvery": "delivery", "delevery": "delivery",
    "oder": "order", "ordar": "order", "ordr": "order",
    "packge": "package", "pakage": "package", "parcl": "parcel",
    "damged": "damaged", "damagd": "damaged", "brokn": "broken",
    "cancle": "cancel", "chahie": "chahiye", "chaiye": "chahiye",
    "paisee": "paise", "pese": "paise", "waps": "wapas", "vapas": "wapas",
    "ayega": "aayega", "aaega": "aayega", "kha": "kahan", "nai": "nahi",
    "nhi": "nahi", "samaan": "saman", "shippd": "shipped", "arived": "arrived",
    "eligble": "eligible", "polcy": "policy", "manger": "manager", "aproval": "approval",
}

_FUZZY_VOCAB = (
    "refund", "track", "tracking", "delivery", "order", "package", "parcel",
    "damaged", "broken", "cancel", "chahiye", "wapas", "status", "policy",
    "eligible", "eligibility", "manager", "approval", "courier", "delayed",
)


@dataclass(frozen=True)
class OrderIdExtraction:
    order_id: str | None
    ambiguous: bool = False


@dataclass(frozen=True)
class AmountParseResult:
    status: str  # "none", "valid", "invalid"
    amount: Decimal | None = None


def normalize_text(text: str) -> str:
    """Normalize unicode and whitespace without altering numeric signs or decimals."""
    if not isinstance(text, str):
        return ""
    cleaned = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", cleaned).strip()


def normalize_for_intent(text: str) -> str:
    """Normalize Devanagari phrases and common typos for intent matching only.

    Never used on order IDs, customer emails, monetary amounts, or security checks.
    """
    cleaned = normalize_text(text)
    if not cleaned:
        return ""

    for dev, lat in _DEVANAGARI_MAP:
        if dev in cleaned:
            cleaned = cleaned.replace(dev, f" {lat} ")

    # Preserve order IDs intact while normalizing surrounding words.
    tokens = re.findall(r"BL[-:\s#]*\d+|[a-zA-Z0-9']+|\S+", cleaned, re.I)
    normalized_tokens: list[str] = []
    for tok in tokens:
        if _ORDER_ID_RE.fullmatch(tok) or tok.isdigit():
            normalized_tokens.append(tok)
            continue
        low = tok.lower()
        if low in _TYPO_MAP:
            normalized_tokens.append(_TYPO_MAP[low])
        elif len(low) >= 5 and low.isalpha():
            matches = difflib.get_close_matches(low, _FUZZY_VOCAB, n=1, cutoff=0.82)
            normalized_tokens.append(matches[0] if matches else tok)
        else:
            normalized_tokens.append(tok)
    return re.sub(r"\s+", " ", " ".join(normalized_tokens)).strip()


def has_devanagari(text: str) -> bool:
    """Return True if text contains Devanagari characters."""
    return bool(re.search(r"[\u0900-\u097F]", text or ""))


def is_hinglish(text: str) -> bool:
    """Return True if text uses recognizable Hinglish or Devanagari Hindi vocabulary."""
    if has_devanagari(text):
        return True
    tokens = re.findall(r"[a-zA-Z]+", normalize_for_intent(text).lower())
    return sum(1 for tok in tokens if tok in _HINGLISH_WORDS) >= 1


def extract_order_ids(text: str) -> list[str]:
    """Extract unique canonical BL-<digits> order IDs in order of appearance."""
    cleaned = normalize_text(text)
    seen: list[str] = []
    for match in _ORDER_ID_RE.finditer(cleaned):
        canonical = f"BL-{match.group(1)}"
        if canonical not in seen:
            seen.append(canonical)
    return seen


def extract_order_id_from_text(text: str) -> OrderIdExtraction:
    """Extract a single order ID from one message, respecting corrections and flagging ambiguity."""
    cleaned = normalize_text(text)
    ids = extract_order_ids(cleaned)
    if not ids:
        return OrderIdExtraction(order_id=None, ambiguous=False)
    if len(ids) == 1:
        return OrderIdExtraction(order_id=ids[0], ambiguous=False)

    correction_matches = _ORDER_CORRECTION_RE.findall(cleaned)
    if correction_matches:
        return OrderIdExtraction(order_id=f"BL-{correction_matches[-1]}", ambiguous=False)

    return OrderIdExtraction(order_id=None, ambiguous=True)


def _strip_non_monetary_numbers(text: str) -> str:
    """Remove order IDs and dates so their digits are never parsed as money."""
    stripped = _ORDER_ID_RE.sub(" ", text)
    stripped = _ISO_DATE_RE.sub(" ", stripped)
    stripped = _SLASH_DATE_RE.sub(" ", stripped)
    stripped = _MONTH_DATE_RE.sub(" ", stripped)
    return stripped


def _parse_decimal(raw: str) -> Decimal | None:
    try:
        dec = Decimal(raw.replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite():
        return None
    return dec


def parse_amount_from_text(text: str) -> AmountParseResult:
    """Parse monetary refund amount from a single message."""
    cleaned = normalize_text(text)
    if not cleaned:
        return AmountParseResult(status="none")

    scrubbed = _strip_non_monetary_numbers(cleaned)

    if _MALFORMED_NUMBER_RE.search(scrubbed) or _NEGATIVE_AMOUNT_RE.search(scrubbed) or _PERCENT_RE.search(scrubbed):
        return AmountParseResult(status="invalid")

    candidates: list[tuple[int, Decimal]] = []
    for pattern in (_PREFIX_MONEY_RE, _SUFFIX_MONEY_RE, _VERB_MONEY_RE, _KA_REFUND_RE):
        for match in pattern.finditer(scrubbed):
            dec = _parse_decimal(match.group(1))
            if dec is None:
                return AmountParseResult(status="invalid")
            if dec <= Decimal("0"):
                return AmountParseResult(status="invalid")
            candidates.append((match.start(), dec))

    if not candidates:
        return AmountParseResult(status="none")

    unique_amounts: list[Decimal] = []
    for _, dec in sorted(candidates, key=lambda item: item[0]):
        if dec not in unique_amounts:
            unique_amounts.append(dec)

    if len(unique_amounts) == 1:
        return AmountParseResult(status="valid", amount=unique_amounts[0])

    correction_matches = _AMOUNT_CORRECTION_RE.findall(scrubbed)
    if correction_matches:
        corrected = _parse_decimal(correction_matches[-1])
        if corrected is not None and corrected > Decimal("0"):
            return AmountParseResult(status="valid", amount=corrected)

    return AmountParseResult(status="invalid")


def is_full_refund_requested(text: str) -> bool:
    """Return True if the message explicitly asks for a full refund."""
    return bool(_FULL_REFUND_RE.search(normalize_for_intent(text)))


def extract_refund_reason(user_messages: list[str]) -> str:
    """Extract a concise, safe refund reason from the customer's messages."""
    combined = " ".join(normalize_for_intent(m) for m in user_messages if m).lower()
    if any(w in combined for w in ("broken", "damaged", "torn", "cracked", "tuta", "toota", "kharab", "defective")):
        return "Item arrived damaged or defective"
    if any(w in combined for w in ("wrong item", "different item", "galat saman", "galat product", "wrong product")):
        return "Wrong item delivered"
    if any(w in combined for w in ("missing", "incomplete", "kam aaya")):
        return "Missing item in order"
    if any(w in combined for w in ("late", "delayed", "deri")):
        return "Order arrived late"

    for msg in reversed(user_messages):
        sanitized = sanitize_text(msg, max_length=100)
        if sanitized:
            return sanitized
    return "Customer requested refund"
