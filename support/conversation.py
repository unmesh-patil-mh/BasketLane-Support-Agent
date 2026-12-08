"""Application-level conversational layer wrapping the official assessment engine."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from support.agent import handle
from support.intent import Intent, analyze_conversation
from support.parser import normalize_for_intent
from support.tools import ToolBox


@dataclass
class ConversationalTurnResult:
    reply: str
    mode: str  # "answered", "clarification", "handoff", "resolved", "rejected", "cancelled"
    suggestions: list[str] = field(default_factory=list)
    active_order_id: str | None = None


def _default_suggestions(orders: list[dict] | None = None) -> list[str]:
    first_id = orders[0]["order_id"] if orders else None
    delivered_id = next((o["order_id"] for o in (orders or []) if o.get("status") == "delivered"), first_id)
    suggestions = [
        f"Where is my order {first_id}?" if first_id else "Track my order",
        "What is your refund policy?",
        f"Is {delivered_id} eligible for a refund?" if delivered_id else "Am I eligible for a refund?",
        "Talk to customer support",
    ]
    return suggestions


def _post_tracking_suggestions(order_id: str | None) -> list[str]:
    return [
        "When will it arrive?",
        "Which courier is delivering it?",
        "What do the delivery statuses mean?",
        f"Is {order_id} eligible for a refund?" if order_id else "What is your refund policy?",
    ]


def _post_eligibility_suggestions() -> list[str]:
    return [
        "Yes, request a refund",
        "Explain manager approval",
        "What is your refund policy?",
    ]


class ConversationalAgent:
    """Enhances natural conversation, FAQs, and clarifications around support.agent.handle."""

    def __init__(self) -> None:
        self.clarification_count = 0

    def reset(self) -> None:
        self.clarification_count = 0

    def respond(
        self,
        conversation: list[dict],
        tools: ToolBox,
        approve: Callable[[dict], bool],
        authorized_orders: list[dict] | None = None,
    ) -> ConversationalTurnResult:
        ctx = analyze_conversation(conversation)
        low = normalize_for_intent(ctx.latest_text).lower()

        # 1. Pure conversational intents (no tool call or handoff needed).
        if ctx.intent == Intent.GREETING:
            self.clarification_count = 0
            reply = (
                "Namaste! Basket Lane Support Desk mein aapka swagat hai. Main aapka order track karne, "
                "refund eligibility check karne, ya support team se connect karne mein madad kar sakta hoon. Kaise madad karoon?"
                if ctx.hinglish
                else "Hello! Welcome to Basket Lane. I can help you track your order, check refund eligibility, "
                "or connect you with our support team. How can I help?"
            )
            return ConversationalTurnResult(
                reply=reply,
                mode="answered",
                suggestions=_default_suggestions(authorized_orders),
                active_order_id=ctx.order_id,
            )

        if ctx.intent == Intent.GRATITUDE:
            self.clarification_count = 0
            reply = (
                "Aapka swagat hai! Agar order ya refund ke baare mein koi aur madad chahiye toh zaroor batayein."
                if ctx.hinglish
                else "You're welcome! Let me know if you need any more help with your order."
            )
            return ConversationalTurnResult(
                reply=reply,
                mode="answered",
                suggestions=_default_suggestions(authorized_orders),
                active_order_id=ctx.order_id,
            )

        if ctx.intent == Intent.FAREWELL:
            self.clarification_count = 0
            reply = (
                "Dhanyawad! Basket Lane se sampark karne ke liye shukriya. Aapka din shubh ho!"
                if ctx.hinglish
                else "Thank you for contacting Basket Lane! Have a great day."
            )
            return ConversationalTurnResult(
                reply=reply,
                mode="answered",
                suggestions=_default_suggestions(authorized_orders),
                active_order_id=ctx.order_id,
            )

        if ctx.intent == Intent.SMALL_TALK:
            self.clarification_count = 0
            reply = (
                "Main Basket Lane ka automated support assistant hoon. Main aapke orders track kar sakta hoon, "
                "refund policy aur eligibility bata sakta hoon, aur zaroorat padne par human support se connect kar sakta hoon."
                if ctx.hinglish
                else "I'm Basket Lane's automated customer support assistant. I can track your orders, "
                "explain our refund policy and check eligibility, or connect you with a human representative."
            )
            return ConversationalTurnResult(
                reply=reply,
                mode="answered",
                suggestions=_default_suggestions(authorized_orders),
                active_order_id=ctx.order_id,
            )

        # 2. Focused clarification for missing order ID (capped at 2 turns before delegating to handle()).
        needs_order_id = (
            ctx.intent in (Intent.TRACK_ORDER, Intent.REFUND)
            and not ctx.order_id
            and not ctx.ambiguous_order
            and not ctx.is_delivery_dispute
        )
        asks_order_eligibility = (
            ctx.intent == Intent.REFUND_INFO
            and not ctx.order_id
            and bool(re.search(r"\b(my\s+order|eligible|mera\s+order|eligibility)\b", low))
        )

        if (needs_order_id or asks_order_eligibility) and self.clarification_count < 2:
            self.clarification_count += 1
            if ctx.intent == Intent.REFUND and any(w in low for w in ("damaged", "broken", "torn", "kharab", "tuta", "toota", "wrong")):
                reply = (
                    "Maafi chahta hoon ki aapka saman kharab/galat aaya. Main refund eligibility check kar sakta hoon — kripya apna order ID (BL-...) batayein."
                    if ctx.hinglish
                    else "I'm sorry your product arrived damaged or incorrect. I can help check whether your order is eligible for a refund. Could you share your order ID (starting with BL-)?"
                )
            elif ctx.intent == Intent.REFUND or asks_order_eligibility:
                reply = (
                    "Bilkul, main aapka order check kar sakta hoon. Kripya apna order ID batayein (yeh BL- se shuru hota hai)."
                    if ctx.hinglish
                    else "Sure, I can check that for you. Could you share your order ID? It starts with BL-."
                )
            else:
                reply = (
                    "Zaroor, main aapke order ka status check kar deta hoon. Kripya apna order ID (BL-...) batayein."
                    if ctx.hinglish
                    else "Sure, I can check your delivery status. Could you share your order ID? It usually starts with BL-."
                )
            suggestions = [o["order_id"] for o in (authorized_orders or [])[:3]] or ["What is your refund policy?"]
            return ConversationalTurnResult(
                reply=reply,
                mode="clarification",
                suggestions=suggestions,
                active_order_id=None,
            )

        # 3. Delegate all real store actions, policy checks, approvals, and handoffs to handle().
        self.clarification_count = 0
        result = handle(conversation, tools, approve)
        reply = result.get("reply", "")

        used_tools = [c["tool"] for c in tools.calls]
        if "handoff_to_human" in used_tools:
            mode = "handoff"
            suggestions = _default_suggestions(authorized_orders)
        elif "request_refund" in used_tools:
            mode = "resolved"
            suggestions = _default_suggestions(authorized_orders)
        elif "approve" in used_tools:
            mode = "rejected"
            suggestions = _default_suggestions(authorized_orders)
        elif "track_delivery" in used_tools:
            mode = "answered"
            suggestions = _post_tracking_suggestions(ctx.order_id)
        elif ctx.intent == Intent.REFUND_INFO and ctx.order_id:
            mode = "answered"
            suggestions = _post_eligibility_suggestions()
        elif ctx.intent == Intent.CANCEL_REFUND:
            mode = "cancelled"
            suggestions = _default_suggestions(authorized_orders)
        else:
            mode = "answered"
            suggestions = _default_suggestions(authorized_orders)

        return ConversationalTurnResult(
            reply=reply,
            mode=mode,
            suggestions=suggestions,
            active_order_id=ctx.order_id,
        )
