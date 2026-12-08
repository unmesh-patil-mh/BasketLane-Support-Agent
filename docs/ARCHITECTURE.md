# Architecture — Basket Lane Support Agent

## Component Responsibilities

| Component | Responsibility |
| --- | --- |
| `support/agent.py` | Entry point `handle(conversation, tools, approve)` orchestrating intent, authorization, policy, approval, and responses. |
| `support/intent.py` | Classifies customer messages (`SUSPICIOUS`, `HUMAN_HANDOFF`, `ANGRY_CUSTOMER`, `CANCEL_REFUND`, `REFUND`, `TRACK_ORDER`, `UNKNOWN`) and resolves multi-turn context. |
| `support/parser.py` | Normalizes text, extracts canonical `BL-<digits>` order IDs, parses monetary amounts with `Decimal`, and detects Hinglish. |
| `support/policy.py` | Dynamically validates refund eligibility against `tools.policy` (`today`, `refund_days`, `manager_limit`). |
| `support/security.py` | Detects direct prompt injection, verifies order ownership (`order["customer_email"] == tools.customer`), and sanitizes untrusted text. |
| `support/tools.py` | Official unmodified store toolset (`lookup_order`, `track_delivery`, `request_refund`, `handoff_to_human`). |
| `demo.py` | Standalone terminal demonstration wrapping `handle()` and `ToolBox`. |
| `app.py` & `web/` | Optional local Flask web demonstration with isolated server-side sessions and a `threading.Event` approval bridge. |

## Data Flow & Trust Boundaries

```mermaid
flowchart TD
    U["Customer Message (Untrusted)"] --> P["parser.py & intent.py"]
    P --> S{"security.py: Prompt Injection?"}
    S -- Yes --> H["tools.handoff_to_human()"]
    S -- No --> L["tools.lookup_order(order_id)"]
    L --> O{"Owned by tools.customer?"}
    O -- No --> H
    O -- Yes --> I{"Intent?"}
    I -- TRACK_ORDER --> T["tools.track_delivery(order_id)"]
    I -- REFUND --> POL{"policy.py: Eligible?"}
    POL -- No --> H
    POL -- Yes --> APP["approve({order_id, amount, reason})"]
    APP -- "=== True" --> REF["tools.request_refund(order_id, amount, reason)"]
    APP -- "False / Error" --> NO["Reply: Not Approved (No Money Moved)"]
```

## Approval Sequence (Web Demonstration)

```mermaid
sequenceDiagram
    participant C as Customer UI
    participant F as Flask (/api/chat, /api/approval)
    participant W as Worker Thread (handle)
    participant OP as Operator UI

    C->>F: POST /api/chat {message}
    F->>W: Start handle(conversation, tools, approve_cb)
    W->>W: lookup_order + policy check pass
    W->>F: approve_cb() creates PendingApproval & blocks
    F-->>C: 200 {status: "pending_approval", approval_id}
    OP->>F: POST /api/approval {approval_id, approved: true/false}
    F->>W: Signal threading.Event with decision
    W->>W: If True -> tools.request_refund(); else skip
    F-->>OP: 200 {status: "done", reply, activity}
```

## Core vs. Demonstration Separation

`support/` has **zero** imports from `flask` or `web/`. Hidden grading tests import `support.agent.handle` and `support.tools.ToolBox` directly without starting a server.
