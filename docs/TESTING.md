# Testing Guide — Basket Lane Support Agent

## Test Categories

1. **Official Sample Tests (`tests/test_sample.py`):** 5 tests covering tracking, approved refund, rejected refund, angry customer handoff, and cross-customer order protection.
2. **Custom Conversations (`tests/test_my_conversations.py` + `tests/my_conversations.json`):** 63 conversations covering English/Hinglish tracking, all 5 order statuses, full/partial refunds, policy boundaries, multi-turn context, human handoffs, direct prompt injection, and indirect prompt injection in `order["note"]`.
3. **Parser Unit Tests (`tests/test_parser.py`):** 30 parametrized tests for order ID extraction, currency formats, commas, decimals, negatives, zero, malformed numbers, ambiguous amounts, and Hinglish detection.
4. **Policy Boundary Tests (`tests/test_policy.py`):** 17 parametrized tests for exact `refund_days`, `amount_paid`, `manager_limit`, invalid dates, and order statuses.
5. **Security & Fresh-Data Tests (`tests/test_security.py`):** 11 tests verifying approval-before-refund ordering, strict `is True` checks, exception safety, zero cross-customer leakage, malicious note immunity, tool error handling, and 3 freshly generated datasets via `data.generate.make()`.
6. **Web Integration Tests (`tests/test_web.py`):** 8 tests covering home page, missing-data 503 handling, customer switching, authorized order filtering, approved/rejected refunds, approval timeout, replay protection, reset/switch cancellation, and XSS safety.

7. **Conversational, FAQ, Typo & Safety Regression Suite (`tests/test_conversational.py`):** 150 parametrized tests covering greetings, gratitude, farewells, small talk, English/Hinglish/Devanagari tracking, delivery delays, refund variations, informational vs. actionable refund queries, clarifications, spelling mistakes, false-positive injection checks, and security regressions.
8. **Held-Out Paraphrase Evaluation (`tests/test_heldout_eval.py` + `tests/heldout_paraphrases.json`):** Evaluates 40 unseen paraphrases and asserts >= 95% accuracy, < 5% unnecessary handoff rate, and 0 unauthorized refunds (achieved 40/40 = 100.0% accuracy and 0/30 = 0.0% unnecessary handoffs).

## Execution Commands & Actual Results

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q support web app.py demo.py
```

- **Measured result:** `285 passed in 1.71s` (0 failed, 0 skipped).
- **Compile check:** Exit code 0 across `support`, `web`, `app.py`, and `demo.py`.
