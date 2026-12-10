from __future__ import annotations

from typing import Any, Mapping

from app.engine.evaluator import collect_fact_names, evaluate_rules
from app.engine.facts import BUILTIN_FACTS, EVENT_FACT_PATHS, calculate_builtin_fact, event_fact
from app.engine.features import calculate_features
from app.integration.interfaces import DecisionContext, DecisionResult, MatchedRuleOutcome


def evaluate(
    event: Mapping[str, Any],
    compiled_ruleset: Any,
    context: DecisionContext,
) -> DecisionResult:
    """Member 2 entry point: calculate read facts/features and evaluate compiled rules.

    This function is stateless. Session isolation and ordered history are supplied
    by Member 3 through `DecisionContext`; this module never mutates balances,
    holds, account freeze state, or session history.
    """
    fact_names = collect_fact_names(compiled_ruleset)
    feature_values = calculate_features(fact_names, event, context.history)
    builtin_values = {
        name: calculate_builtin_fact(name, event, context)
        for name in fact_names
        if name in BUILTIN_FACTS
    }

    # Response facts contain only built-in facts and features the enabled rules
    # read. event.* leaves are available to evaluation but are intentionally not
    # echoed in the API's `facts` object, as required by Problem Statement §8.2.
    response_facts: dict[str, Any] = {}
    for name in fact_names:
        if name in BUILTIN_FACTS:
            response_facts[name] = builtin_values.get(name)
        elif name.startswith("f."):
            response_facts[name] = feature_values.get(name)
        elif name not in EVENT_FACT_PATHS:
            # Unsupported keywords count as missing. The specification allows
            # ungraded unknown fact names to be echoed as null.
            response_facts[name] = None

    def resolve(name: str) -> Any:
        if name.startswith("event."):
            return event_fact(name, event)
        if name in BUILTIN_FACTS:
            return builtin_values.get(name)
        if name.startswith("f."):
            return feature_values.get(name)
        return None

    result = evaluate_rules(compiled_ruleset, resolve)
    matched_outcomes = [
        MatchedRuleOutcome(
            rule_id=match.rule_id,
            decision=match.decision,
            reason=match.reason,
            freeze=match.freeze,
            stop=match.stop,
        )
        for match in result.matched_outcomes
    ]
    return DecisionResult(
        decision=result.decision,
        reason_codes=list(result.reason_codes),
        matched_rules=list(result.matched_rules),
        facts=response_facts,
        freeze=result.freeze,
        explanation=None,
        matched_outcomes=matched_outcomes,
    )
