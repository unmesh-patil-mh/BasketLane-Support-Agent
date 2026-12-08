"""Dynamic FAQ knowledge layer driven by tools.policy."""
from __future__ import annotations

import re

from support.parser import normalize_for_intent

_STATUS_EXPLANATIONS = {
    "placed": "placed (the order has been received and is being prepared)",
    "shipped": "shipped (the order has been dispatched with a courier)",
    "out_for_delivery": "out for delivery (the package is with the delivery partner for delivery today)",
    "delivered": "delivered (the package is recorded as delivered)",
    "cancelled": "cancelled (the order has been cancelled)",
}


def answer_faq(text: str, policy: dict, hinglish: bool = False) -> str:
    """Answer informational questions using dynamic policy values without inventing store facts."""
    low = normalize_for_intent(text).lower()
    refund_days = policy.get("refund_days", "the policy")
    manager_limit = policy.get("manager_limit", "the policy")
    currency = policy.get("currency", "INR")
    limit_str = f"₹{manager_limit}" if str(currency).upper() == "INR" else f"{currency} {manager_limit}"

    # 1. Delivery status meanings
    for status_key, desc in _STATUS_EXPLANATIONS.items():
        readable = status_key.replace("_", " ")
        if readable in low and any(w in low for w in ("mean", "matlab", "explain", "what is", "what does", "status")):
            if hinglish:
                return f"'{readable}' status ka matlab hai: {desc}."
            return f"The status '{readable}' means: {desc}."

    if any(w in low for w in ("statuses", "delivery status", "status mean")):
        if hinglish:
            return (
                "Basket Lane orders ke 5 statuses hote hain: placed (order mil gaya), shipped (courier ke paas bhej diya), "
                "out_for_delivery (delivery ke liye nikal chuka), delivered (deliver ho gaya), aur cancelled (cancel ho gaya)."
            )
        return (
            "Order statuses are: placed (received), shipped (dispatched with courier), "
            "out for delivery (out with delivery partner), delivered (recorded as delivered), and cancelled."
        )

    # 2. Human approval / manager approval / rejection questions
    if any(w in low for w in ("why", "kyu", "kyun", "what is", "explain", "need", "zaroori")) and any(
        w in low for w in ("approval", "approve", "manager", "rejected", "reject")
    ):
        if "reject" in low:
            if hinglish:
                return "Agar human approval reject ho jaye, toh koi refund process nahi hota aur aapka paisa move nahi hota."
            return "If a refund request is rejected during human approval, no refund is processed and no money is moved."
        if hinglish:
            return (
                f"Security aur policy check ke liye har eligible refund par human approval zaroori hai. "
                f"Automated eligibility {limit_str} tak aur delivery ke {refund_days} din ke andar lagu hoti hai."
            )
        return (
            f"Human approval is required before any refund is executed so a person verifies the request. "
            f"Automated eligibility also requires the amount to be within {limit_str} and within {refund_days} days of delivery."
        )

    # 3. Privacy / another customer's order
    if any(w in low for w in ("another customer", "someone else", "other order", "dusre ka", "privacy")):
        if hinglish:
            return "Privacy aur security ke liye main sirf aapke signed-in account ke orders ki details dekh aur share kar sakta hoon."
        return "For privacy and security, I can only access and share order details belonging to your signed-in account."

    # 4. Partial refunds
    if "partial" in low or "thoda" in low:
        if hinglish:
            return (
                f"Haan, delivered orders par delivery ke {refund_days} din ke andar aur {limit_str} tak partial refund request kiya ja sakta hai, "
                "jiske liye human approval zaroori hota hai."
            )
        return (
            f"Yes, you can request a partial refund on a delivered order within {refund_days} days of delivery "
            f"and up to {limit_str}, subject to human approval."
        )

    # 5. Languages / capabilities / how to track / order ID help
    if any(w in low for w in ("language", "hinglish", "hindi", "english")):
        return "I support English, Hinglish, and basic Hindi. You can ask to track an order, check refund eligibility, or request a refund."

    if any(w in low for w in ("find", "where is my order id", "order id", "kahan milega")):
        if hinglish:
            return "Aapka order ID 'BL-' se shuru hota hai (jaise BL-12345). Aap left panel mein apne authorized orders mein bhi dekh sakte hain."
        return "Your order ID starts with 'BL-' followed by digits (for example, BL-12345). In this demo, you can also view your orders in the left panel."

    if any(w in low for w in ("how to track", "track an order", "track kaise")):
        if hinglish:
            return "Order track karne ke liye bas apna order ID (jaise BL-12345) bhejein aur status poochein."
        return "To track an order, just share your order ID (starting with BL-) and ask for its delivery status."

    if any(w in low for w in ("what can you do", "help me", "capabilities", "kya kar sakte")):
        if hinglish:
            return (
                "Main aapke Basket Lane orders track karne, refund policy aur eligibility check karne, "
                "human approval ke saath refund request karne, aur zaroorat padne par support team se connect karne mein madad kar sakta hoon."
            )
        return (
            "I can track your orders, explain our refund policy, check refund eligibility, submit eligible refunds for human approval, "
            "and connect you to our support team when needed."
        )

    # 6. Unsupported store operations (replacement, cancellation, phone/email, pickup, settlement time)
    if re.search(r"\b(phone\s+number|helpline|call\s+center|email\s+address|pickup|replace(?:ment)?|exchange|warranty|cancel\s+my\s+order|settlement|how\s+long\s+to\s+credit)\b", low):
        if hinglish:
            return (
                "Mere paas phone numbers, pickup schedules, replacements, ya bank settlement timelines ki details available nahi hain. "
                "Iske liye main aapko hamari human support team se connect kar sakta hoon."
            )
        return (
            "I don't have access to phone support numbers, return pickup schedules, replacements, order cancellations, or bank settlement timelines. "
            "I can connect you with our human support team if you'd like help with that."
        )

    # 7. Default: Refund policy & eligibility rules
    if hinglish:
        return (
            f"Basket Lane refund policy ke mutabik: order delivered hona chahiye, delivery ko {refund_days} din se zyada na hue hon, "
            f"aur refund amount aapke paid amount aur {limit_str} limit ke andar hona chahiye. Har refund ke liye human approval zaroori hai."
        )
    return (
        f"Under our refund policy, an order must be delivered, requested within {refund_days} days of delivery, "
        f"and within both the amount paid and the {limit_str} manager limit. Every eligible refund requires human approval before processing."
    )
