# NIGHT WATCH — Real-Time Fraud Detection Backend

**BYTE CITY AI Hackathon · RUET CSE Fest 2K27**

NIGHT WATCH is a Python/FastAPI backend for the BYTE CITY Bank fraud-detection simulation. It receives banking events for independent simulated nights, evaluates rule-based fraud decisions, and returns the result synchronously through an HTTP API.

- **GitHub:** https://github.com/sadia007jk/night-watch-backend
- **Live service:** https://night-watch-backend.onrender.com/
- **Health endpoint:** https://night-watch-backend.onrender.com/health

> **Development status:** The repository contains the FastAPI application, the deterministic Member 2 facts/features/rule-evaluation engine, and a preliminary Member 1 compiler. The compiler currently handles only two Night 0 rule IDs; it is not yet a general natural-language rule compiler. Some ledger, validation, idempotency, and event-ordering behaviors in `app/main.py` also remain incomplete. See Current Limitations before relying on this service for grading or production.

---

## Project Overview

The service models one simulated banking night per `session_id`. It receives events such as transfers, card transactions, MFS cash-outs, logins, SIM swaps, beneficiary additions, salary credits, remittances, rule updates, and analyst verdicts.

The intended request lifecycle is:

1. Initialize a session from `SESSION_START` and its configuration.
2. Maintain session-specific accounts, rules, processed-event history, holds, and frozen-account state.
3. Process events in sequence order, accounting for delayed, duplicated, and out-of-order deliveries.
4. For money-out events, build facts and historical features and evaluate the active compiled ruleset.
5. Apply the resulting banking action and return the response for that event.

All monetary amounts are integer Taka. The official API is synchronous: each `POST /decide` request receives its result in the HTTP response.

## Architecture and Team Responsibilities

The project is organized around three responsibilities so the natural-language compiler, deterministic decision engine, and API/ledger remain separate.

### Member 1 — AI & Rule Compiler

**Responsibility:** Convert the risk desk's natural-language rules into the structured rule representation consumed by Member 2.

The current root-level `compiler.py` is a temporary, hardcoded Night 0 implementation. It recognizes `R-ATO-02` and `R-ATO-03`; it does not yet support arbitrary wording or arbitrary rulesets. It must be replaced by a general compiler that follows the official Rule Language conventions and keyword table.

Expected compiler callable:

```python
compile_ruleset(ruleset: dict) -> dict
```

The compiler receives the complete raw ruleset from `SESSION_START.config.rules` or `RULES_UPDATE.rules` and returns a compiled ruleset.

### Member 2 — Feature & Fraud Decision Engine

**Responsibility:** Calculate facts and historical features, then evaluate the compiled rules deterministically.

The engine is located in `app/engine/`:

| Module | Responsibility |
|---|---|
| `facts.py` | Resolve published `event.*` paths and built-in facts. |
| `features.py` | Calculate the published historical `f.*` features from prior session events. |
| `evaluator.py` | Evaluate compiled conditions, operators, rule order, enabled state, and stop behavior. |
| `decision_engine.py` | Combine feature calculation and rule evaluation into a `DecisionResult`. |

The engine is designed to be stateless. It reads the current event, the compiled ruleset, and a `DecisionContext` supplied by the backend. It does not directly debit accounts, reserve funds, freeze accounts, or mutate session history.

The feature implementation follows the published feature definitions: event type, grouping key, time window, inclusive window boundary, current-event inclusion, and missing/zero behavior. Historical comparisons use event timestamps rather than HTTP arrival order.

### Member 3 — Backend & Banking Infrastructure

**Responsibility:** Own the FastAPI endpoints, session lifecycle, sequence delivery, idempotency, validation, account state, ledger, holds, analyst verdicts, and deployment.

The API entry point is `app/main.py`. It creates the FastAPI application, loads configured integrations, and exposes `/health` and `/decide`.

## Repository Structure

``````text
night-watch-backend/
├── app/                  # FastAPI application
│   ├── main.py           # Entry point, HTTP endpoints, sequencing & locking
│   ├── core/             # Config and custom exceptions
│   ├── engine/           # Facts, features, and rule evaluator
│   └── integration/      # Interfaces and decision engine adapter
├── night_watch/          # Member 1's Natural Language Compiler
│   ├── rule_compiler.py  # Parses English text to JSON logic
│   └── facts.py          # Compiler-specific fact definitions
├── tests/                # Pytest suite (110+ tests)
├── compiler.py           # Bridge between the ruleset and the compiler
├── Night_Watch_Night_0.json # Official practice fixture
├── test_night0.py        # Integration test script for Night 0
├── requirements.txt      # Python dependencies
└── pytest.ini            # Pytest configuration

Some test and support files may be added as the project evolves. The structure above highlights the main application and integration modules.

## Technology Stack

- Python
- FastAPI
- Uvicorn
- Pytest and pytest-asyncio
- HTTPX for API tests
- Python `zoneinfo` / `tzdata` for Dhaka-time calculations

## Run Locally

Python 3.10+ is recommended. Use the repository's `requirements.txt` to install the exact dependencies.

### 1. Clone the repository

```bash
git clone https://github.com/sadia007jk/night-watch-backend.git
cd night-watch-backend
```

### 2. Create and activate a virtual environment

**Windows PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Start the API

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

The API will be available at `http://127.0.0.1:8000`.

### 5. Check health

```bash
curl http://127.0.0.1:8000/health
```

Expected response:

```json
{"status":"ok"}
```

Interactive API documentation, when enabled by FastAPI defaults, is available at `http://127.0.0.1:8000/docs`.

## HTTP API

The competition interface uses two endpoints.

### GET /health

Returns an HTTP 200 readiness response:

```json
{"status":"ok"}
```

### POST /decide

Accepts one event envelope and its event-specific fields as JSON.

Every event includes:

```json
{
  "session_id": "S-DEMO",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-10T20:00:00+06:00",
  "received_at": "2026-12-10T20:00:00+06:00"
}
```

A `SESSION_START` also carries `config`, including the night timestamps, hold capacity, gap timeout, initial accounts, and initial ruleset.

Example:

```json
{
  "session_id": "S-DEMO",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-10T20:00:00+06:00",
  "received_at": "2026-12-10T20:00:00+06:00",
  "config": {
    "night_start": "2026-12-10T20:00:00+06:00",
    "night_end": "2026-12-11T02:00:00+06:00",
    "hold_capacity_per_hour": 3,
    "gap_timeout_ms": 1500,
    "accounts": [
      {
        "account_id": "A-100",
        "customer_id": "C-100",
        "balance": 50000
      }
    ],
    "rules": {
      "version": "DEMO-1",
      "default": {
        "decision": "APPROVE",
        "reason": "NONE"
      },
      "rules": []
    }
  }
}
```

Send it with:

```bash
curl -X POST http://127.0.0.1:8000/decide \
  -H "Content-Type: application/json" \
  -d @session-start.json
```

A successful non-money event is specified to return:

```json
{
  "decision": "ACK",
  "reason_codes": ["NONE"],
  "matched_rules": [],
  "actions": []
}
```

A money-event response can include `decision`, `reason_codes`, `matched_rules`, `actions`, `balance_after`, `facts`, and `explanation`. The official schema defines the exact fields and the events for which each field applies.

### HTTP Errors Defined by the Specification

| HTTP status | Error code | Meaning |
|---:|---|---|
| 400 | `MALFORMED_JSON` | Invalid JSON or a non-object request body. |
| 400 | `MISSING_FIELD` | A required field is missing or null. |
| 400 | `INVALID_FIELD` | A field has an invalid type or value. |
| 400 | `UNKNOWN_TYPE` | Event type is not recognized. |
| 400 | `UNKNOWN_SESSION` | No session exists for the given ID. |
| 400 | `UNKNOWN_ACCOUNT` | A required account is not configured for the session. |
| 409 | `PAYLOAD_MISMATCH` | A previously seen sequence number is reused with different payload. |
| 409 | `STALE_SEQ` | An event arrives after its sequence slot was abandoned. |
| 422 | `COMPILATION_FAILED` | A valid start/update ruleset could not be compiled. |

The current API implementation does not yet satisfy every error case; see Current Limitations.

## Event Types

The specification defines these event types for `POST /decide`:

- `SESSION_START`, `SESSION_END`
- `RULES_UPDATE`
- `TRANSFER`, `CARD_TXN`, `BILL_PAY`, `MFS_CASHOUT`
- `SALARY_CREDIT`, `REMITTANCE_IN`
- `LOGIN`, `SIM_SWAP`, `DEVICE_CHANGE`, `PASSWORD_RESET`, `BENEFICIARY_ADD`
- `ANALYST_VERDICT`

Each event has its own required fields. Refer to the official Problem Statement for the full request schema. Fields not defined by the official schema should not be used to create additional fraud behavior.

## Rule and Decision-Engine Interfaces

### Compiler Configuration

The backend supports loading a compiler function dynamically using:

```text
NIGHTWATCH_RULE_COMPILER=module.path:callable_name
```

For example:

```text
NIGHTWATCH_RULE_COMPILER=member1.compiler:compile_ruleset
```

The configured module must be importable in the runtime environment. The callable accepts the complete raw English ruleset and returns the compiled ruleset. A compilation exception should be raised when compilation fails so the API can map the failure to the specified compilation error.

### Decision-Engine Configuration

The backend supports an optional decision-engine override:

```text
NIGHTWATCH_DECISION_ENGINE=app.engine.decision_engine:evaluate
```

When no override is configured, `app.integration.decision_service` loads the local Member 2 engine by default.

### DecisionContext

Member 3 supplies a `DecisionContext` to Member 2. Its current interface contains:

- `available_balance`: available integer-Taka balance immediately before the money-out event;
- `history`: prior processed events for the same session;
- `confirmed_fraudsters`: payee accounts confirmed by analyst FRAUD verdicts;
- `beneficiary_events`: beneficiary-add history for the session;
- `account_customer_ids`: mapping between account IDs and customer IDs;
- `timezone`: timezone used for event-clock calculations; defaults to `Asia/Dhaka`.

The current interface is defined in `app/integration/interfaces.py`.

### Compiled Ruleset Shape Expected by Member 2

Member 2 consumes compiled rules, not English text.

```json
{
  "default": {
    "decision": "APPROVE",
    "reason": "NONE"
  },
  "rules": [
    {
      "id": "RULE-001",
      "priority": 10,
      "enabled": true,
      "when": {
        "fact": "event.amount",
        "op": "gte",
        "value": 50000
      },
      "then": {
        "decision": "DECLINE",
        "reason": "ACCOUNT_TAKEOVER",
        "freeze": true
      },
      "stop": true
    }
  ]
}
```

The evaluator supports the official condition forms `fact`, `all`, `any`, and `not`, and the operators `eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `in`, `not_in`, `contains_any`, and `is_missing`.

Lower numeric priorities are evaluated first; ties are ordered by rule ID. Member 1 must preserve `priority` and `enabled` in compiled rules or apply the ordering and filtering before returning them.

## Run Tests

From the repository root:

```bash
pytest -q
```

For focused tests:

```bash
pytest -q tests/test_api.py
pytest -q -k feature
```

The exact available tests depend on the current checkout. Do not report Night 0 parity unless the official `Night_Watch_Night_0.json` fixture has been supplied and the replay test has actually run.

## Deployment

The service is configured for Render at:

https://night-watch-backend.onrender.com/

For a Python web service, use these build/start settings unless the deployment configuration in the repository is updated.

**Build command:**

```bash
pip install -r requirements.txt
```

**Start command:**

```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Set any integration environment variables in the Render dashboard rather than committing secrets. If session state remains in process memory, deploy with a single worker; multiple worker processes do not share in-memory sessions or locks.

## Current Limitations

The current `main` branch should be treated as a work in progress. The following behaviors need to be corrected and covered by tests before hidden-grader submission:

1. **Member 1 compiler is not general.** `compiler.py` has hardcoded branches for `R-ATO-02` and `R-ATO-03`; other natural-language rules are not compiled.
2. **Debit behavior is incomplete.** The current money-out path subtracts the transaction amount before considering whether the decision is `APPROVE`, `HOLD`, or `DECLINE`. The official contract requires only APPROVE to debit, HOLD to reserve, and DECLINE to leave the balance unchanged.
3. **Hold mechanics are incomplete.** Reservation tracking, hold-capacity-per-Dhaka-hour enforcement, and correct capture/release behavior for analyst verdicts need to be implemented in the API/ledger layer.
4. **Internal transfer settlement is incomplete.** An approved internal transfer must credit the receiving account, and a held internal transfer must credit it only after a LEGIT verdict.
5. **Confirmed-fraudster propagation is incomplete.** The current request context supplies an empty confirmed-fraudster set; FRAUD verdicts on transfers must mark the payee for later decisions.
6. **Duplicate and stale-sequence handling is incomplete.** The current code replays a cached sequence response without comparing payloads and does not yet return the required `PAYLOAD_MISMATCH` / `STALE_SEQ` behavior for all cases.
7. **Validation and error mapping are incomplete.** The API currently maps a broad set of exceptions to `MALFORMED_JSON`, rather than distinguishing missing fields, invalid fields, unknown event types, and unknown accounts.
8. **Freeze and insufficient-funds responses need alignment.** The API response action/decision structure must follow the official schema, including `DECLINE`, `ACCOUNT_FROZEN`, and the specified FREEZE action format.
9. **Customer/account mapping needs review.** The current context construction should use the actual `customer_id` from each account configuration instead of assuming account ID equals customer ID.
10. **Night 0 fixture is not present in the visible repository root.** Night 0 regression status therefore cannot be claimed without adding the official fixture and executing the replay test.

These are implementation gaps, not optional enhancements. The official problem statement and rule-language document take precedence over this README if anything conflicts.

## Official Specifications

Implementation should follow the competition documents:

- **Night Watch Problem Statement** — HTTP contract, event schemas, response schemas, session lifecycle, bank mechanics, holds, analyst verdicts, and freeze behavior.
- **Night Watch Rule Language** — compiled-rule format, facts, features, operator semantics, spoken-rule conventions, and keyword table.

All customer, account, and transaction data used in the competition are synthetic.
