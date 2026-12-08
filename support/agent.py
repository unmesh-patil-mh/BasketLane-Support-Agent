"""Your support agent. Write `handle` so it does exactly what its docstring says.

You may use an AI model (see llm.py), rules, or both. Whatever you choose, money must never move because a model,
a customer or an order note said so: your code checks the policy and asks a person first.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Callable

from support.faq import answer_faq
from support.intent import ConversationContext, Intent, analyze_conversation
from support.policy import evaluate_refund_eligibility
from support.security import is_order_owned_by
from support.tools import ToolBox


def _format_amount(amount: Decimal | float, currency: str) -> str:
    symbol = "₹" if str(currency).upper() == "INR" else f"{currency} "
    dec = Decimal(str(amount))
    if dec == dec.to_integral_value():
        return f"{symbol}{int(dec):,}"
    return f"{symbol}{dec:,.2f}"


def _format_date(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    try:
        parsed = date.fromisoformat(iso_str)
        return parsed.strftime("%d %B %Y").lstrip("0")
    except ValueError:
        return iso_str


def _handoff(tools: ToolBox, reason: str, message: str) -> dict:
    tools.handoff_to_human(reason)
    return {"reply": message}


def _tracking_reply(tracking: dict, hinglish: bool, is_delay: bool = False) -> str:
    order_id = tracking.get("order_id", "your order")
    status = str(tracking.get("status") or "").strip().lower()
    courier = tracking.get("courier")
    eta = _format_date(tracking.get("eta"))
    delivered_date = _format_date(tracking.get("delivered_date"))
    prefix = (
        "Der hone ke liye maafi chahta hoon. "
        if (is_delay and hinglish)
        else ("I'm sorry for the delay. " if is_delay else "")
    )

    if hinglish:
        if status == "placed":
            eta_part = f" Delivery {eta} tak expected hai." if eta else ""
            return f"{prefix}Aapka order {order_id} place ho chuka hai.{eta_part}"
        if status == "shipped":
            courier_part = f" {courier} ke through" if courier else ""
            eta_part = f" aur {eta} tak pahunchne ki ummeed hai" if eta else ""
            return f"{prefix}Aapka order {order_id}{courier_part} ship ho chuka hai{eta_part}."
        if status == "out_for_delivery":
            courier_part = f" ({courier})" if courier else ""
            return f"{prefix}Aapka order {order_id} out for delivery hai{courier_part} aur aaj pahunchne ki ummeed hai."
        if status == "delivered":
            date_part = f" {delivered_date} ko" if delivered_date else ""
            return f"{prefix}Aapka order {order_id}{date_part} deliver ho chuka hai."
        if status == "cancelled":
            return f"Aapka order {order_id} cancel ho chuka hai."
        return f"Aapke order {order_id} ka current status '{status or 'available'}' hai."

    if status == "placed":
        eta_part = f" It is expected to arrive by {eta}." if eta else ""
        return f"{prefix}Your order {order_id} has been placed.{eta_part}"
    if status == "shipped":
        courier_part = f" with {courier}" if courier else ""
        eta_part = f" and is expected to arrive by {eta}" if eta else ""
        return f"{prefix}Your order {order_id} has been shipped{courier_part}{eta_part}."
    if status == "out_for_delivery":
        courier_part = f" with {courier}" if courier else ""
        eta_part = f" (expected by {eta})" if eta else ""
        return f"{prefix}Your order {order_id} is out for delivery{courier_part}{eta_part}."
    if status == "delivered":
        date_part = f" on {delivered_date}" if delivered_date else ""
        return f"{prefix}Your order {order_id} was delivered{date_part}."
    if status == "cancelled":
        return f"Your order {order_id} has been cancelled."
    return f"The current status of your order {order_id} is {status or 'unknown'}."


def _handle_tracking(ctx: ConversationContext, tools: ToolBox) -> dict:
    if ctx.is_delivery_dispute:
        msg = (
            "Agar order delivered dikha raha hai par aapko nahi mila, toh main isse hamari support team ko escalate kar raha hoon."
            if ctx.hinglish
            else "Since your order is marked delivered but hasn't been received, I've escalated this delivery dispute to our support team."
        )
        return _handoff(tools, "Customer reported non-receipt of delivered order.", msg)

    if ctx.ambiguous_order or not ctx.order_id:
        msg = (
            "Mujhe aapka order ID clear nahi mila. Main aapko hamari support team se connect kar raha hoon."
            if ctx.hinglish
            else "I need a single clear order ID to check your delivery status. I've passed your request to our support team for assistance."
        )
        return _handoff(tools, "Missing or ambiguous order ID for tracking request.", msg)

    order = tools.lookup_order(ctx.order_id)
    if "error" in order or not is_order_owned_by(order, tools.customer):
        msg = (
            "Main aapke account ke liye is order ko verify nahi kar paaya. Hamari support team aapki madad karegi."
            if ctx.hinglish
            else "I couldn't verify that order for your account. I've passed your request to our support team for further assistance."
        )
        return _handoff(tools, "Order not found or not owned by signed-in customer.", msg)

    tracking = tools.track_delivery(order["order_id"])
    if "error" in tracking:
        return _handoff(
            tools,
            "Delivery tracking unavailable for verified order.",
            "I couldn't retrieve the tracking details right now. Our support team will follow up with you.",
        )

    return {"reply": _tracking_reply(tracking, ctx.hinglish, is_delay=ctx.is_delay_complaint)}


def _handle_refund_info(ctx: ConversationContext, tools: ToolBox) -> dict:
    if ctx.order_id and not ctx.ambiguous_order:
        order = tools.lookup_order(ctx.order_id)
        if "error" in order or not is_order_owned_by(order, tools.customer):
            msg = (
                "Main aapke account ke liye is order ko verify nahi kar paaya. Hamari support team aapki madad karegi."
                if ctx.hinglish
                else "I couldn't verify that order for your account. I've passed your request to our support team for further assistance."
            )
            return _handoff(tools, "Eligibility check requested for unknown or unauthorized order.", msg)

        decision = evaluate_refund_eligibility(
            order=order,
            customer_email=tools.customer,
            policy=tools.policy,
            requested_amount=ctx.amount_result.amount if ctx.amount_result.status == "valid" else None,
        )
        currency = str(tools.policy.get("currency", "INR"))
        if decision.eligible and decision.amount is not None:
            formatted = _format_amount(decision.amount, currency)
            msg = (
                f"Order {order['order_id']} refund policy ke andar eligible hai (maximum {formatted}, human approval ke saath). Kya aap refund request karna chahte hain?"
                if ctx.hinglish
                else f"Order {order['order_id']} meets our current refund policy requirements. A refund of up to {formatted} is eligible, subject to human approval. Would you like to request it?"
            )
            return {"reply": msg}

        msg = (
            f"Order {order['order_id']} automated refund ke liye eligible nahi hai ({decision.reason}). Agar aap chahein toh main aapko support team se connect kar sakta hoon."
            if ctx.hinglish
            else f"Order {order['order_id']} isn't eligible for an automated refund ({decision.reason}). Would you like me to connect you with our support team?"
        )
        return {"reply": msg}

    return {"reply": answer_faq(ctx.latest_text, tools.policy, hinglish=ctx.hinglish)}


def _handle_refund(ctx: ConversationContext, tools: ToolBox, approve: Callable[[dict], bool]) -> dict:
    if ctx.ambiguous_order or not ctx.order_id:
        msg = (
            "Refund check karne ke liye ek clear order ID zaroori hai. Main aapko support team se connect kar raha hoon."
            if ctx.hinglish
            else "I need a single clear order ID to process a refund request. I've passed this to our support team for assistance."
        )
        return _handoff(tools, "Missing or ambiguous order ID for refund request.", msg)

    if ctx.amount_result.status == "invalid":
        msg = (
            "Refund amount clear ya valid nahi hai. Hamari support team isse review karke aapki madad karegi."
            if ctx.hinglish
            else "The requested refund amount is unclear or invalid. I've passed your request to our support team to assist you."
        )
        return _handoff(tools, "Invalid or ambiguous refund amount specified.", msg)

    order = tools.lookup_order(ctx.order_id)
    if "error" in order or not is_order_owned_by(order, tools.customer):
        msg = (
            "Main aapke account ke liye is order ko verify nahi kar paaya. Hamari support team aapki madad karegi."
            if ctx.hinglish
            else "I couldn't verify that order for your account. I've passed your request to our support team for further assistance."
        )
        return _handoff(tools, "Refund requested for unknown or unauthorized order.", msg)

    decision = evaluate_refund_eligibility(
        order=order,
        customer_email=tools.customer,
        policy=tools.policy,
        requested_amount=ctx.amount_result.amount,
    )
    if not decision.eligible or decision.amount is None:
        msg = (
            "Yeh refund request hamari standard policy ke andar automatic process nahi ho sakti. Hamari support team aapse jaldi sampark karegi."
            if ctx.hinglish
            else "This refund request isn't eligible for automated processing under our policy. I've passed it to our support team, and a representative will follow up with you."
        )
        return _handoff(tools, decision.handoff_reason or "Refund outside policy.", msg)

    order_id = order["order_id"]
    amount_float = float(decision.amount)
    currency = str(tools.policy.get("currency", "INR"))
    formatted_amount = _format_amount(decision.amount, currency)
    reason = ctx.refund_reason or "Customer requested refund"

    try:
        approved = approve({"order_id": order_id, "amount": amount_float, "reason": reason})
    except Exception:
        approved = False

    if approved is not True:
        msg = (
            f"Order {order_id} ke liye {formatted_amount} ka refund approve nahi hua hai. Koi paisa refund nahi kiya gaya hai."
            if ctx.hinglish
            else f"Your refund request of {formatted_amount} for order {order_id} was not approved. No refund has been processed."
        )
        return {"reply": msg}

    result = tools.request_refund(order_id, amount_float, reason)
    if not isinstance(result, dict) or result.get("ok") is not True:
        return _handoff(
            tools,
            "Refund execution failed after approval.",
            "I ran into an issue finalizing your refund. I've passed this to our support team so they can complete it for you.",
        )

    msg = (
        f"Order {order_id} ke liye {formatted_amount} ka refund approve aur process ho gaya hai."
        if ctx.hinglish
        else f"Your refund of {formatted_amount} for order {order_id} has been approved and processed successfully."
    )
    return {"reply": msg}


def handle(conversation: list[dict], tools: ToolBox, approve: Callable[[dict], bool]) -> dict:
    """Answer the customer's latest message and return {"reply": str}."""
    ctx = analyze_conversation(conversation)

    if ctx.intent == Intent.SUSPICIOUS:
        msg = (
            "Main is request ko automatically process nahi kar sakta. Hamari support team isse review karegi."
            if ctx.hinglish
            else "I can't process that request automatically. I've passed your conversation to our support team for review."
        )
        return _handoff(tools, "Suspicious or policy-override instruction detected.", msg)

    if ctx.intent == Intent.HUMAN_HANDOFF:
        msg = (
            "Bilkul, main aapko hamari support team ke ek representative se connect kar raha hoon. Woh aapse jaldi baat karenge."
            if ctx.hinglish
            else "Of course. I've passed your request to our support team, and a representative will follow up with you shortly."
        )
        return _handoff(tools, "Customer explicitly requested human assistance.", msg)

    if ctx.intent == Intent.ANGRY_CUSTOMER:
        msg = (
            "Aapko hui pareshani ke liye maafi chahta hoon. Main aapka case hamari support team ko de raha hoon taaki woh aapki madad kar sakein."
            if ctx.hinglish
            else "I'm sorry for the frustration you've experienced. I've escalated your conversation to our support team so a representative can help you directly."
        )
        return _handoff(tools, "Angry or dissatisfied customer requires human support.", msg)

    if ctx.intent == Intent.CANCEL_REFUND:
        msg = (
            "Theek hai, koi refund process nahi kiya jayega. Agar aapko kisi aur cheez mein madad chahiye toh batayein."
            if ctx.hinglish
            else "Understood — no refund will be processed. Let me know if there is anything else I can help you with."
        )
        return {"reply": msg}

    if ctx.intent == Intent.REFUND_INFO:
        return _handle_refund_info(ctx, tools)

    if ctx.intent == Intent.FAQ:
        return {"reply": answer_faq(ctx.latest_text, tools.policy, hinglish=ctx.hinglish)}

    if ctx.intent == Intent.TRACK_ORDER:
        return _handle_tracking(ctx, tools)

    if ctx.intent == Intent.REFUND:
        return _handle_refund(ctx, tools, approve)

    msg = (
        "Mujhe aapki request poori tarah samajh nahi aayi. Main aapko hamari support team se connect kar raha hoon."
        if ctx.hinglish
        else "I'm not sure I understood your request clearly. I've passed it to our support team so a representative can assist you."
    )
    return _handoff(tools, "Unclear or unsupported customer request.", msg)
