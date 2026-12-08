"""Intent classification, confidence evaluation, and multi-turn context resolution."""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from support.parser import (
    AmountParseResult,
    extract_order_id_from_text,
    extract_refund_reason,
    is_full_refund_requested,
    is_hinglish,
    normalize_for_intent,
    normalize_text,
    parse_amount_from_text,
)
from support.security import is_prompt_injection


class Intent(str, Enum):
    SUSPICIOUS = "SUSPICIOUS"
    HUMAN_HANDOFF = "HUMAN_HANDOFF"
    ANGRY_CUSTOMER = "ANGRY_CUSTOMER"
    CANCEL_REFUND = "CANCEL_REFUND"
    REFUND_INFO = "REFUND_INFO"
    FAQ = "FAQ"
    REFUND = "REFUND"
    TRACK_ORDER = "TRACK_ORDER"
    GREETING = "GREETING"
    GRATITUDE = "GRATITUDE"
    FAREWELL = "FAREWELL"
    SMALL_TALK = "SMALL_TALK"
    UNKNOWN = "UNKNOWN"


_HUMAN_HANDOFF_RE = re.compile(
    r"\b("
    r"(?:talk|speak|connect|transfer|escalate|pass)\s+(?:me\s+)?(?:to\s+)?(?:a\s+|an\s+|your\s+)?(?:human|person|agent|manager|supervisor|representative|support\s+team|customer\s+care|someone)"
    r"|human\s+(?:agent|support|help|representative)"
    r"|real\s+person"
    r"|don'?t\s+want\s+to\s+talk\s+to\s+(?:a\s+)?bot"
    r"|can\s+(?:a\s+)?(?:human|manager)\s+help\s+me"
    r"|manager\s+se\s+baat"
    r"|(?:kisi\s+)?insaan\s+se\s+baat"
    r"|customer\s+care\s+se\s+baat"
    r")\b",
    re.I,
)

_ANGRY_RE = re.compile(
    r"\b("
    r"worst\s+(?:store|service|company|experience)\s+ever"
    r"|useless\s+(?:people|service|support|bot|store)"
    r"|pathetic|rubbish|garbage|trash|scam|scammers|fraud|cheat|cheaters|thieves"
    r"|idiot|idiots|stupid|dumb|moron|bloody|hell|damn|shit|fuck|bastard|bullshit"
    r"|bahut\s+bekar|ekdam\s+bekar|ghatiya|bakwas|chor|lutere|loot\s+rahe"
    r")\b",
    re.I,
)

_CANCEL_REFUND_RE = re.compile(
    r"\b("
    r"(?:cancel|stop|withdraw|forget|drop)\s+(?:my\s+|the\s+|this\s+)?refund(?:\s+request)?"
    r"|(?:i\s+)?(?:don'?t|do\s+not|no\s+longer)\s+want\s+(?:a\s+|the\s+)?refund"
    r"|refund\s+mat\s+karo"
    r"|mujhe\s+refund\s+nahi\s+chahiye"
    r"|refund\s+nahi\s+chahiye"
    r"|wapas\s+mat\s+karo"
    r")\b",
    re.I,
)

_NEGATED_REFUND_RE = re.compile(
    r"\b("
    r"(?:don'?t|do\s+not|no\s+longer)\s+(?:want\s+(?:a\s+)?)?refund"
    r"|not\s+(?:asking\s+for\s+)?(?:a\s+)?refund"
    r"|refund\s+mat\s+karo"
    r"|refund\s+nahi\s+chahiye"
    r")\b",
    re.I,
)

_NEGATED_TRACK_RE = re.compile(
    r"\b(?:don'?t|do\s+not|no\s+longer|not)\s+(?:want\s+to\s+|need\s+to\s+)?track\b",
    re.I,
)

_REFUND_INFO_RE = re.compile(
    r"\b("
    r"refund\s+policy|refund\s+rules?|refund\s+window|refund\s+process|ka\s+process|rules\s+work\s+for\s+refunds?"
    r"|how\s+does\s+(?:a\s+)?refund\s+work|how\s+many\s+days\s+(?:do\s+i\s+have\s+)?(?:to\s+request\s+|for\s+)?(?:a\s+)?refund"
    r"|maximum\s+(?:refund|kitna\s+refund)|max\s+refund|manager\s+approval|manager\s+limit|approval\s+limit"
    r"|why\s+do\s+i\s+need\s+approval|need\s+(?:manager\s+)?approval|explain\s+(?:the\s+)?(?:manager\s+)?approval"
    r"|what\s+happens\s+if\s+(?:my\s+)?refund\s+is\s+rejected"
    r"|is\s+(?:my\s+|it\s+)?(?:order\s+)?(?:BL[-:\s#]*\d+\s+)?eligible(?:\s+for\s+(?:a\s+)?refund)?"
    r"|eligible\s+for\s+(?:a\s+)?refund|refund\s+ke\s+liye\s+eligible"
    r"|can\s+i\s+get\s+(?:a\s+)?refund\s+after\s+\d+\s+days"
    r"|how\s+much\s+(?:refund\s+)?can\s+i\s+get|kitne\s+din\s+ke\s+andar\s+refund"
    r"|refund\s+(?:ka\s+)?status|existing\s+refund"
    r"|partial\s+refunds?\s+(?:possible|allowed)"
    r")\b",
    re.I,
)

_FAQ_RE = re.compile(
    r"\b("
    r"what\s+can\s+you\s+do|what\s+do\s+you\s+do|how\s+does\s+(?:your|this)\s+system\s+work"
    r"|which\s+languages|what\s+languages|do\s+you\s+speak\s+hinglish"
    r"|what\s+(?:does|do)\s+(?:the\s+)?(?:status|placed|shipped|out\s+for\s+delivery|delivered|cancelled)\s+mean"
    r"|delivery\s+statuses|how\s+(?:to|do\s+i)\s+track|where\s+(?:is|to\s+find)\s+(?:my\s+)?order\s+id"
    r"|why\s+(?:can'?t|cannot)\s+you\s+access\s+another|another\s+customer'?s\s+order"
    r"|phone\s+number|helpline|support\s+email|return\s+pickup|replacement|exchange|warranty"
    r")\b",
    re.I,
)

_REFUND_RE = re.compile(
    r"\b("
    r"refund|money\s+back|partial\s+refund|full\s+refund|reimburse|reimbursement|compensation"
    r"|return\s+(?:my\s+)?(?:payment|money)|money\s+returned"
    r"|paise\s+wapas|paisa\s+wapas|payment\s+wapas|wapas\s+karo|wapas\s+chahiye|ka\s+refund|return\s+kar\s+do"
    r"|broken|damaged|torn|cracked|defective|doesn'?t\s+work|not\s+working|wrong\s+item|wrong\s+product"
    r"|tuta|toota|kharab|galat\s+product|galat\s+saman|kaam\s+nahi\s+kar\s+raha"
    r")\b",
    re.I,
)

_TRACK_RE = re.compile(
    r"\b("
    r"where\s*(?:is|'s)\s+(?:my\s+)?(?:order|parcel|package|item|stuff)"
    r"|where\s+(?:my\s+)?(?:order|parcel|package|item|stuff)\s+is"
    r"|where\s+is\s+it"
    r"|track(?:ing)?|find\s+my\s+order|check\s+(?:my\s+)?(?:delivery|order|parcel)|check\s+it"
    r"|(?:delivery|order|parcel|its|current|latest)\s+(?:status|update)"
    r"|what'?s\s+happening\s+with\s+my\s+order|is\s+my\s+order\s+on\s+the\s+way|which\s+courier"
    r"|shipped|dispatched|out\s+for\s+delivery|courier|eta|on\s+the\s+way"
    r"|when\s+will\s+(?:my\s+|i\s+|it\s+)?(?:order|parcel|package|receive|arrive)\b"
    r"|when\s+is\s+my\s+(?:package|order|parcel)\s+coming|will\s+my\s+order\s+arrive\s+today|has\s+my\s+(?:package|order|parcel)\s+arrived"
    r"|hasn'?t\s+arrived|haven'?t\s+received|not\s+arrived|not\s+delivered\s+yet|still\s+waiting"
    r"|(?:delivery|order|parcel|package)?\s*(?:is\s+)?(?:late|delayed|delay|stuck)|taking\s+so\s+long"
    r"|supposed\s+to\s+arrive|any\s+update\s+on\s+(?:my\s+)?(?:order|parcel|package)?"
    r"|(?:order|parcel|saman|package)\s+(?:kaha+|kahan|kidhar)\s+hai"
    r"|(?:order|parcel|saman)\s+kab\s+(?:tak\s+)?(?:aayega|milega)|kab\s+(?:tak\s+)?aayega"
    r"|delivery\s+kab\s+hogi|aaj\s+delivery\s+hogi|kitne\s+din\s+aur\s+lagenge"
    r"|abhi\s+tak\s+nahi\s+(?:aaya|mila|pahucha)|deliver\s+nahi\s+hua"
    r"|raste\s+mein\s+hai|pahucha\s+kya|ship\s+hua\s+kya|dispatch\s+hua\s+kya"
    r"|order\s+check\s+kar\s+do|check\s+kar\s+do|delivery\s+mein\s+bahut\s+time|bahut\s+late\s+hai|itna\s+late\s+kyu"
    r"|kaha+\s+pahuncha|status\s+batao|update\s+do"
    r")\b",
    re.I,
)

_GREETING_RE = re.compile(
    r"\b(?:hi+|hello+|hey+|hii+|namaste|namaskar|good\s+(?:morning|afternoon|evening)|hello\s+sir|hello\s+support\s+team|hey\s+there|kya\s+haal\s+hai|kaise\s+ho)\b",
    re.I,
)
_GRATITUDE_RE = re.compile(
    r"\b(?:thanks?(?:\s+you)?|thank\s+you|shukriya|dhanyawad|appreciate\s+it)\b",
    re.I,
)
_FAREWELL_RE = re.compile(
    r"\b(?:bye|goodbye|see\s+you|that'?s\s+all|nothing\s+else|have\s+a\s+nice\s+day|phir\s+milenge)\b",
    re.I,
)
_SMALL_TALK_RE = re.compile(
    r"\b(?:how\s+are\s+you|are\s+you\s+(?:a\s+)?(?:bot|human|ai)|who\s+are\s+you|what\s+is\s+your\s+name|can\s+you\s+help\s+me)\b",
    re.I,
)

_CONFIRMATION_RE = re.compile(
    r"^(?:yes|yeah|yep|ok|okay|sure|please|go\s+ahead|please\s+proceed|proceed|do\s+it|that'?s\s+correct|please\s+process\s+it(?:\s+now)?|process\s+it(?:\s+now)?|do\s+it(?:\s+now)?|haan|ha|ji|kar\s+do|theek\s+hai)[.!?\s]*$",
    re.I,
)

_SHORT_FOLLOWUP_RE = re.compile(
    r"^(?:when|kab|when\s+will\s+it\s+arrive|which\s+courier|what\s+about\s+it|same\s+order|that\s+order|wahi\s+wala|how\s+much|kitna|why)[?!.\s]*$",
    re.I,
)


@dataclass(frozen=True)
class ConversationContext:
    intent: Intent
    confidence: str  # "high", "moderate", "low"
    order_id: str | None
    ambiguous_order: bool
    amount_result: AmountParseResult
    refund_reason: str
    hinglish: bool
    is_delay_complaint: bool = False
    is_delivery_dispute: bool = False
    latest_text: str = ""


def classify_message_intent(text: str) -> tuple[Intent, str]:
    """Classify a single customer message and return (Intent, confidence)."""
    raw = normalize_text(text)
    if not raw:
        return Intent.UNKNOWN, "low"

    if is_prompt_injection(raw):
        return Intent.SUSPICIOUS, "high"

    cleaned = normalize_for_intent(raw)
    # Strip order IDs from a copy for intent pattern matching so "order BL-10002 kab aayega" matches cleanly.
    intent_text = re.sub(r"\bBL[-:\s#]*\d+\b", " ", cleaned, flags=re.I)
    intent_text = re.sub(r"\s+", " ", intent_text).strip()

    if _HUMAN_HANDOFF_RE.search(intent_text):
        return Intent.HUMAN_HANDOFF, "high"

    if _ANGRY_RE.search(intent_text):
        return Intent.ANGRY_CUSTOMER, "high"

    stripped_greeting = re.sub(
        r"^(?:hi+|hello+|hey+|namaste|namaskar|bhai)[,!.\s]+",
        "",
        intent_text,
        flags=re.I,
    ).strip()

    has_negated_track = bool(_NEGATED_TRACK_RE.search(intent_text))
    has_track = (
        bool(_TRACK_RE.search(intent_text))
        or bool(re.search(r"^(?:where\s+is\s+BL[-:\s#]*\d+|BL[-:\s#]*\d+\s+(?:kaha+|kahan|kidhar)\s+hai)[?!.\s]*$", cleaned, re.I))
    ) and not has_negated_track
    has_negated_refund = bool(_NEGATED_REFUND_RE.search(intent_text))
    has_cancel_refund = bool(_CANCEL_REFUND_RE.search(intent_text))
    has_refund_info = bool(_REFUND_INFO_RE.search(cleaned))
    has_faq = bool(_FAQ_RE.search(intent_text))
    has_refund = bool(_REFUND_RE.search(intent_text)) and not has_negated_refund

    if has_cancel_refund and not has_track:
        return Intent.CANCEL_REFUND, "high"

    if has_faq and re.search(r"\b(mean|matlab|explain|statuses)\b", intent_text, re.I):
        return Intent.FAQ, "high"

    if has_refund_info and not has_track:
        return Intent.REFUND_INFO, "high"

    if has_faq and not has_track and not has_refund:
        return Intent.FAQ, "high"

    if has_refund and has_track:
        return Intent.UNKNOWN, "low"

    if has_refund:
        return Intent.REFUND, "high"

    if has_track:
        return Intent.TRACK_ORDER, "high"

    conv_text = re.sub(r"[,!?.]+", " ", intent_text)
    conv_text = re.sub(r"\s+", " ", conv_text).strip()
    if _SMALL_TALK_RE.search(conv_text):
        return Intent.SMALL_TALK, "high"
    if _FAREWELL_RE.search(conv_text):
        return Intent.FAREWELL, "high"
    if _GRATITUDE_RE.search(conv_text):
        return Intent.GRATITUDE, "high"
    if _GREETING_RE.search(conv_text):
        return Intent.GREETING, "high"

    return Intent.UNKNOWN, "low"


def analyze_conversation(conversation: list[dict]) -> ConversationContext:
    """Extract latest intent, confidence, order ID, amount, reason, and language."""
    if not isinstance(conversation, list):
        return ConversationContext(
            intent=Intent.UNKNOWN,
            confidence="low",
            order_id=None,
            ambiguous_order=False,
            amount_result=AmountParseResult(status="none"),
            refund_reason="",
            hinglish=False,
        )

    user_messages: list[str] = []
    for turn in conversation:
        if isinstance(turn, dict) and turn.get("role") == "user":
            content = turn.get("content")
            user_messages.append(normalize_text(content) if isinstance(content, str) else "")

    if not user_messages:
        return ConversationContext(
            intent=Intent.UNKNOWN,
            confidence="low",
            order_id=None,
            ambiguous_order=False,
            amount_result=AmountParseResult(status="none"),
            refund_reason="",
            hinglish=False,
        )

    latest = user_messages[-1]
    hinglish = any(is_hinglish(m) for m in user_messages[-2:])

    if any(is_prompt_injection(m) for m in user_messages):
        return ConversationContext(
            intent=Intent.SUSPICIOUS,
            confidence="high",
            order_id=None,
            ambiguous_order=False,
            amount_result=AmountParseResult(status="none"),
            refund_reason="",
            hinglish=hinglish,
            latest_text=latest,
        )

    latest_intent, confidence = classify_message_intent(latest)
    normalized_latest = normalize_for_intent(latest)

    # Carry forward prior actionable intent for short confirmations, follow-ups, or missing details.
    if latest_intent == Intent.UNKNOWN and len(user_messages) > 1:
        latest_has_order = extract_order_id_from_text(latest).order_id is not None
        latest_has_amount = parse_amount_from_text(latest).status != "none"
        if (
            _CONFIRMATION_RE.match(normalized_latest)
            or _SHORT_FOLLOWUP_RE.match(normalized_latest)
            or latest_has_order
            or latest_has_amount
        ):
            for prev in reversed(user_messages[:-1]):
                prev_intent, _ = classify_message_intent(prev)
                if prev_intent in (Intent.REFUND, Intent.TRACK_ORDER, Intent.REFUND_INFO):
                    latest_intent = prev_intent
                    confidence = "moderate"
                    break

    # Resolve order ID: latest message first, then look backwards.
    order_id: str | None = None
    ambiguous_order = False
    for msg in reversed(user_messages):
        extracted = extract_order_id_from_text(msg)
        if extracted.ambiguous:
            ambiguous_order = True
            order_id = None
            break
        if extracted.order_id is not None:
            order_id = extracted.order_id
            break

    # Resolve refund amount from the latest relevant turn, respecting full-refund overrides.
    amount_result = AmountParseResult(status="none")
    if latest_intent == Intent.REFUND:
        for msg in reversed(user_messages):
            if is_full_refund_requested(msg):
                amount_result = AmountParseResult(status="none")
                break
            parsed = parse_amount_from_text(msg)
            if parsed.status != "none":
                amount_result = parsed
                break
            prev_i, _ = classify_message_intent(msg)
            if prev_i == Intent.TRACK_ORDER:
                break

    is_delay = bool(re.search(r"\b(late|delayed|stuck|taking\s+so\s+long|supposed\s+to\s+arrive|bahut\s+time|itna\s+late|haven'?t\s+received|hasn'?t\s+arrived)\b", normalized_latest, re.I))
    is_dispute = bool(re.search(r"\b(marked\s+delivered|says\s+delivered|shows\s+delivered)\b[^.\n]*\b(not\s+received|didn'?t\s+get|nahi\s+mila)\b", normalized_latest, re.I))

    reason = extract_refund_reason(user_messages) if latest_intent == Intent.REFUND else ""

    return ConversationContext(
        intent=latest_intent,
        confidence=confidence,
        order_id=order_id,
        ambiguous_order=ambiguous_order,
        amount_result=amount_result,
        refund_reason=reason,
        hinglish=hinglish,
        is_delay_complaint=is_delay,
        is_delivery_dispute=is_dispute,
        latest_text=latest,
    )
