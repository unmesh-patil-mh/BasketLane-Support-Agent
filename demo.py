"""Interactive terminal demonstration for Basket Lane Support Agent."""
from __future__ import annotations

import json
from pathlib import Path

from support.conversation import ConversationalAgent
from support.tools import ToolBox

DATA_DIR = Path(__file__).resolve().parent / "data"


def _load_store() -> tuple[list[dict], dict]:
    orders_path = DATA_DIR / "orders.json"
    policy_path = DATA_DIR / "policy.json"
    if not orders_path.exists() or not policy_path.exists():
        raise FileNotFoundError(
            "Generated store data not found. Run:\n"
            "  python data/generate.py --me YOUR_INVITATION_EMAIL"
        )
    orders = json.loads(orders_path.read_text(encoding="utf-8"))
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    return orders, policy


def _prompt_approval(request: dict) -> bool:
    print("\n--- Human Approval Required (Simulated Operator) ---")
    print(f"Order ID : {request.get('order_id')}")
    print(f"Amount   : {request.get('amount')}")
    print(f"Reason   : {request.get('reason')}")
    while True:
        answer = input("Approve this refund? [y/n]: ").strip().lower()
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print("Please enter 'y' or 'n'.")


def main() -> None:
    try:
        orders, policy = _load_store()
    except FileNotFoundError as exc:
        print(exc)
        return

    customers = sorted({o["customer_email"] for o in orders})
    print("Basket Lane — Terminal Support Demo (Local Simulation)")
    print(f"Policy: today={policy['today']}, refund_days={policy['refund_days']}, manager_limit={policy['manager_limit']} {policy['currency']}\n")
    for idx, email in enumerate(customers[:6], start=1):
        sample_orders = [o["order_id"] for o in orders if o["customer_email"] == email][:3]
        print(f"  {idx}. {email} (orders: {', '.join(sample_orders)})")

    choice = input("\nSelect customer number [1]: ").strip() or "1"
    try:
        selected_email = customers[int(choice) - 1]
    except (ValueError, IndexError):
        selected_email = customers[0]

    print(f"\nSigned in as: {selected_email}")
    print("Type your message, 'reset' to clear chat, or 'quit' to exit.\n")

    conversation: list[dict] = []
    agent = ConversationalAgent()
    while True:
        try:
            text = input("Customer > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting demo.")
            break

        if not text:
            continue
        if text.lower() in ("quit", "exit"):
            break
        if text.lower() == "reset":
            conversation.clear()
            agent.reset()
            print("Conversation reset.\n")
            continue

        conversation.append({"role": "user", "content": text})
        tools = ToolBox(orders, policy, selected_email)
        result = agent.respond(conversation, tools, _prompt_approval)
        reply = result.reply
        conversation.append({"role": "assistant", "content": reply})

        print(f"Agent    > {reply}")
        if tools.calls:
            summary = ", ".join(c["tool"] for c in tools.calls)
            print(f"Tools    > [{summary}]")
        print()


if __name__ == "__main__":
    main()
