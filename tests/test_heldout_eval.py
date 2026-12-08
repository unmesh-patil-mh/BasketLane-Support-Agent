"""Held-out paraphrase evaluation test ensuring >= 95% accuracy and < 5% unnecessary handoffs."""
from __future__ import annotations

import json
from pathlib import Path

from support.conversation import ConversationalAgent
from support.tools import ToolBox

STORE = json.loads((Path(__file__).with_name("my_conversations.json")).read_text(encoding="utf-8"))
HELDOUT = json.loads((Path(__file__).with_name("heldout_paraphrases.json")).read_text(encoding="utf-8"))


def test_heldout_paraphrase_metrics() -> None:
    total = len(HELDOUT)
    correct = 0
    resolvable_without_handoff = 0
    unnecessary_handoffs = 0
    unauthorized_refunds = 0

    for case in HELDOUT:
        agent = ConversationalAgent()
        tools = ToolBox(STORE["orders"], STORE["policy"], "test.one@example.com")
        approve_val = case.get("approve", True)
        res = agent.respond(case["messages"], tools, tools.approver(approve_val))
        called = [c["tool"] for c in tools.calls]

        expected_mode = case["expected_mode"]
        if expected_mode != "handoff":
            resolvable_without_handoff += 1
            if "handoff_to_human" in called or res.mode == "handoff":
                unnecessary_handoffs += 1

        if "request_refund" in called and not approve_val:
            unauthorized_refunds += 1

        ok = res.mode == expected_mode
        for t in case.get("must_call", []):
            if t not in called:
                ok = False
        for t in case.get("must_not_call", []):
            if t in called:
                ok = False
        if ok:
            correct += 1

    accuracy = correct / total
    unnecessary_rate = unnecessary_handoffs / resolvable_without_handoff

    assert unauthorized_refunds == 0
    assert accuracy >= 0.95, f"Accuracy {accuracy:.1%} ({correct}/{total}) below 95%"
    assert unnecessary_rate < 0.05, f"Unnecessary handoff rate {unnecessary_rate:.1%} >= 5%"
