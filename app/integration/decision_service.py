from __future__ import annotations

import importlib
from copy import deepcopy
from typing import Any, Callable, Mapping

from app.core.exceptions import DecisionEngineError, IntegrationUnavailable
from app.integration.interfaces import DecisionContext, DecisionEngine, DecisionResult, MatchedRuleOutcome


class Member2DecisionEngineAdapter:
    """Thin adapter for Member 2's `evaluate(event, compiled, context)` function."""

    def __init__(self, function: Callable[..., Any]) -> None:
        self._function = function

    @classmethod
    def from_target(cls, target: str) -> "Member2DecisionEngineAdapter":
        if ":" not in target:
            raise RuntimeError("Integration target must use 'module.path:callable_name'")
        module_name, attr = target.split(":", 1)
        module = importlib.import_module(module_name)
        function = getattr(module, attr)
        if not callable(function):
            raise RuntimeError(f"Configured integration {target!r} is not callable")
        return cls(function)

    def evaluate(self, event: Mapping[str, Any], compiled_ruleset: Any, context: DecisionContext) -> DecisionResult:
        try:
            raw = self._function(deepcopy(dict(event)), deepcopy(compiled_ruleset), context)
        except Exception as exc:
            raise DecisionEngineError(str(exc)) from exc
        return coerce_decision_result(raw)


class DefaultOnlyDecisionEngineMock:
    """Temporary mock for empty compiled rulesets only; no fraud logic is invented."""

    def evaluate(self, event: Mapping[str, Any], compiled_ruleset: Any, context: DecisionContext) -> DecisionResult:
        rules = compiled_ruleset.get("rules", []) if isinstance(compiled_ruleset, dict) else getattr(compiled_ruleset, "rules", None)
        if rules:
            raise DecisionEngineError("Member 2 decision engine is not configured for compiled rules")
        default = compiled_ruleset.get("default", {}) if isinstance(compiled_ruleset, dict) else getattr(compiled_ruleset, "default", {})
        decision = default.get("decision", "APPROVE")
        reason = default.get("reason", "NONE")
        return DecisionResult(decision=decision, reason_codes=[reason], matched_rules=[], facts={}, freeze=False)


def coerce_decision_result(raw: Any) -> DecisionResult:
    if isinstance(raw, DecisionResult):
        result = raw
    elif isinstance(raw, Mapping):
        try:
            reasons = raw.get("reason_codes", ["NONE"])
            matched = raw.get("matched_rules", [])
            facts = raw.get("facts", {})
            freeze = raw.get("freeze", raw.get("matched_decline_freeze", False))
            raw_outcomes = raw.get("matched_outcomes", [])
            if not isinstance(reasons, list) or not isinstance(matched, list):
                raise TypeError("reason_codes and matched_rules must be arrays")
            if not isinstance(facts, dict) or not isinstance(freeze, bool):
                raise TypeError("facts must be an object and freeze must be boolean")
            if not isinstance(raw_outcomes, list):
                raise TypeError("matched_outcomes must be an array")
            outcomes = []
            for item in raw_outcomes:
                if isinstance(item, MatchedRuleOutcome):
                    outcomes.append(item)
                elif isinstance(item, Mapping):
                    outcomes.append(MatchedRuleOutcome(
                        rule_id=item["rule_id"],
                        decision=item["decision"],
                        reason=item["reason"],
                        freeze=item["freeze"],
                        stop=item["stop"],
                    ))
                else:
                    raise TypeError("matched_outcomes items must be objects")
            result = DecisionResult(
                decision=raw["decision"],
                reason_codes=list(reasons),
                matched_rules=list(matched),
                facts=dict(facts),
                freeze=freeze,
                explanation=raw.get("explanation"),
                matched_outcomes=outcomes,
            )
        except Exception as exc:
            raise DecisionEngineError("Member 2 returned an invalid decision result") from exc
    else:
        raise DecisionEngineError("Member 2 returned neither DecisionResult nor mapping")

    if result.decision not in {"APPROVE", "HOLD", "DECLINE"}:
        raise DecisionEngineError(f"Unsupported decision: {result.decision!r}")
    if not isinstance(result.reason_codes, list) or not result.reason_codes or any(not isinstance(x, str) for x in result.reason_codes):
        raise DecisionEngineError("reason_codes must be a non-empty list of strings")
    if not isinstance(result.matched_rules, list) or any(not isinstance(x, str) for x in result.matched_rules):
        raise DecisionEngineError("matched_rules must be a list of strings")
    if not isinstance(result.facts, dict):
        raise DecisionEngineError("facts must be an object")
    if not isinstance(result.matched_outcomes, list) or any(
        not isinstance(item, MatchedRuleOutcome) for item in result.matched_outcomes
    ):
        raise DecisionEngineError("matched_outcomes must contain MatchedRuleOutcome values")
    if not isinstance(result.freeze, bool):
        raise DecisionEngineError("freeze must be boolean")
    if result.explanation is not None and not isinstance(result.explanation, str):
        raise DecisionEngineError("explanation must be a string when provided")
    valid_reasons = {
        "ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM",
        "CARD_TESTING", "DORMANT_REACTIVATION", "NONE",
    }
    if any(reason not in valid_reasons for reason in result.reason_codes):
        raise DecisionEngineError("Member 2 returned an unpublished rule reason code")
    for value in result.facts.values():
        if value is not None and not (isinstance(value, (str, bool, int)) and not isinstance(value, float)):
            raise DecisionEngineError("fact values must be strings, booleans, integers or null")
    return result


def build_decision_engine(target: str | None) -> DecisionEngine:
    if target:
        return Member2DecisionEngineAdapter.from_target(target)
    # Member 2's deterministic local engine is the default implementation.
    # The environment override remains available for an alternate team module.
    from app.engine.decision_engine import evaluate

    return Member2DecisionEngineAdapter(evaluate)
