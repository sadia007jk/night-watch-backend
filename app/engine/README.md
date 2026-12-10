# NIGHT WATCH — Member 2 Feature & Fraud Engine

This package implements the deterministic facts, historical features, compiled-condition evaluator, and decision-engine entry point used by Member 3.

## Modules

- `facts.py`: resolves only the `event.*` paths and built-in facts published in Night Watch Rule Language §§1.5 and 2. Missing, null, non-applicable, or unsupported facts resolve to `None`; an empty string remains a present value.
- `features.py`: implements all **49** concrete `f.*` keywords in the published table. The `{N}` forms are expanded only for the published windows: `failed_logins` = 20/30/45/60 minutes, `out_count` = 10/15/20/25/30 minutes, and `out_sum` = 15/30/60/90 minutes.
- `evaluator.py`: evaluates Member 1's compiled `when` trees (`fact`, `all`, `any`, `not`) and operators (`eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `in`, `not_in`, `contains_any`, `is_missing`). It collects fact names from enabled rules and applies priority, enabled, and stop handling.
- `decision_engine.py`: exports `evaluate(event, compiled_ruleset, context) -> DecisionResult` for Member 3. It does not mutate the ledger, holds, freezes, event history, or session state.

## Member 1 compiled-rule interface

The expected compiled ruleset is a mapping:

```python
{
    "default": {"decision": "APPROVE", "reason": "NONE"},
    "rules": [
        {
            "id": "R-1",
            "when": {"fact": "event.amount", "op": "gte", "value": 50000},
            "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True},
            "stop": True,
            # Optional metadata retained from the raw input:
            "priority": 10,
            "enabled": True,
        }
    ],
}
```

This uses the exact `when` / `then` / `stop` structure from Rule Language §1.1. If Member 1 retains `priority`, the engine sorts lower values first and ties by rule ID (Unicode/code-point string order). If priority is omitted from compiled rules, Member 1 must return the list already sorted by priority and then ID. If `enabled` is retained, `False` rules are skipped; if it is omitted, disabled rules must already have been removed by the compiler. The engine does not inspect English `text` fields.

The input specification carries `priority` and `enabled` separately from English text; those pieces of metadata must not be lost across compilation unless Member 1 applies them before returning the compiled array. `stop` is required on every compiled rule. `then.freeze` may be omitted and is treated as `False`.

## Member 3 context / result interface

The engine consumes `app.integration.interfaces.DecisionContext`:

- `available_balance`: integer Taka just before the current money-out event;
- `history`: prior valid, non-duplicate events in the same session, in sequence order;
- `confirmed_fraudsters`: the same session's confirmed transfer payee set;
- `beneficiary_events`: prior beneficiary-add events;
- `account_customer_ids`: account/customer map;
- `timezone`: `Asia/Dhaka` by default.

The current event is not expected in `history`. The feature definitions that explicitly include the current event add it exactly once. Every history comparison uses event `ts`, not request arrival order. Session isolation is provided by Member 3: this module is stateless and only reads the context passed to the call.

The result uses Member 3's `DecisionResult`, extended with `matched_outcomes`. Its existing fields remain: `decision`, `reason_codes`, `matched_rules`, `facts`, `freeze`, and `explanation`. Each `matched_outcomes` item has `rule_id`, `decision`, `reason`, `freeze`, and `stop`. These are internal integration data; Member 3's HTTP response still emits only the fields in the public API schema.

```python
from app.engine.decision_engine import evaluate
result = evaluate(event, compiled_ruleset, context)
```

## Feature semantics

All fixed windows use the inclusive interval `[event.ts - W minutes, event.ts]`, but only earlier history rows are included by default. Current-event inclusion is enabled only for the definitions that explicitly say it: `agents_90m`, `card_max_120m`, `cp_senders_30m`, `out_sum_30m_inc`, `senders_15m`, and `senders_to_cp_60m`. The current event is also included for no other feature. The “max” features are `None` when no qualifying event exists; last-value and “minutes since” features are `None` when no earlier qualifying event exists; count/sum/distinct-count features return zero when none qualify.

Grouping keys must be present on the current event; otherwise that feature is missing. Past rows missing the grouping key or feature value do not count. Distinct-value comparisons are type-sensitive, so `True` and `1` are different values. Sums ignore events without an integer `event.amount`. “Latest” features first select the latest qualifying prior event by timestamp; if that event's output field is missing/null, the feature is missing rather than falling back to an older value.

## Known specification gaps / explicit assumptions

1. **Multiple matching outcomes with `stop=False`:** the documents specify priority order, matched rule IDs, and stop behavior, but do not explicitly state how conflicting decisions from multiple continuing matches combine. This engine uses the last matching rule's decision; all matched IDs and reasons are retained in evaluation order; `freeze=True` is returned if any matched `DECLINE` outcome asks to freeze. Confirm this interpretation with the organizers/team before hidden grading if a clarification is available.
2. **Priority/enabled metadata in compiled output:** the published compiled-rule shape omits these two source JSON fields, while §1.2 requires both to affect evaluation. The interface above explicitly requires Member 1 to preserve them or pre-sort/filter the array.
3. **Full Night 0 parity:** `Night_Watch_Night_0.json` was not in the supplied files, so this package includes a structural test for the published §1.7 rule form but cannot replay expected Night 0 deliveries.
4. **No inferred features:** unsupported names and unpublished window sizes return missing (`None`); the engine does not invent extra risk metrics.

## Tests

Run from the repository root:

```bash
pytest -q tests/engine
pytest -q
```
