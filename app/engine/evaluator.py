from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from app.engine.facts import event_fact

VALID_DECISIONS = frozenset({"APPROVE", "HOLD", "DECLINE"})
VALID_REASONS = frozenset(
    {
        "ACCOUNT_TAKEOVER",
        "MULE_ACTIVITY",
        "SOCIAL_ENGINEERING_SCAM",
        "CARD_TESTING",
        "DORMANT_REACTIVATION",
        "NONE",
    }
)
SUPPORTED_OPERATORS = frozenset(
    {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"}
)


@dataclass(frozen=True, slots=True)
class MatchedRule:
    rule_id: str
    decision: str
    reason: str
    freeze: bool
    stop: bool


@dataclass(frozen=True, slots=True)
class RuleEvaluation:
    decision: str
    reason_codes: tuple[str, ...]
    matched_rules: tuple[str, ...]
    matched_outcomes: tuple[MatchedRule, ...]
    freeze: bool


def _json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "number"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, Mapping):
        return "object"
    return type(value).__name__


def _same_json_type(left: Any, right: Any) -> bool:
    return _json_type(left) == _json_type(right)


def evaluate_operator(fact: Any, operator: str, value: Any = None) -> bool:
    """Apply the exact strict/missing semantics of Rule Language §1.4."""
    if operator == "is_missing":
        return fact is None
    if operator not in SUPPORTED_OPERATORS or fact is None:
        return False

    if operator in {"eq", "neq"}:
        if value is None or not _same_json_type(fact, value):
            return False
        equal = fact == value
        return equal if operator == "eq" else not equal

    if operator in {"gt", "gte", "lt", "lte"}:
        if not _is_integer(fact) or not _is_integer(value):
            return False
        if operator == "gt":
            return fact > value
        if operator == "gte":
            return fact >= value
        if operator == "lt":
            return fact < value
        return fact <= value

    if operator in {"in", "not_in"}:
        if not isinstance(value, list):
            return False
        found = any(_same_json_type(fact, item) and fact == item for item in value)
        return found if operator == "in" else not found

    if operator == "contains_any":
        if not isinstance(fact, str) or not isinstance(value, list):
            return False
        if any(not isinstance(item, str) for item in value):
            return False
        normalized_fact = unicodedata.normalize("NFC", fact).lower()
        return any(
            unicodedata.normalize("NFC", item).lower() in normalized_fact
            for item in value
        )

    return False


def _is_integer(value: Any) -> bool:
    # JSON booleans are not numbers; floats are not accepted by the spec.
    return isinstance(value, int) and not isinstance(value, bool)


def evaluate_condition(
    condition: Mapping[str, Any],
    resolve_fact: Callable[[str], Any],
) -> bool:
    """Evaluate a compiled condition; missing facts make all non-is_missing leaves false."""
    if not isinstance(condition, Mapping):
        return False

    if "fact" in condition:
        name = condition.get("fact")
        operator = condition.get("op")
        if not isinstance(name, str) or not isinstance(operator, str):
            return False
        return evaluate_operator(resolve_fact(name), operator, condition.get("value"))

    if "all" in condition:
        children = condition.get("all")
        if not isinstance(children, list):
            return False
        return all(evaluate_condition(child, resolve_fact) for child in children)

    if "any" in condition:
        children = condition.get("any")
        if not isinstance(children, list):
            return False
        return any(evaluate_condition(child, resolve_fact) for child in children)

    if "not" in condition:
        return not evaluate_condition(condition["not"], resolve_fact)

    return False


def collect_fact_names(compiled_ruleset: Any) -> tuple[str, ...]:
    """Collect facts read by enabled compiled rules, in evaluation traversal order."""
    names: list[str] = []
    for rule in _rules(compiled_ruleset):
        if rule.get("enabled", True) is False:
            continue
        names.extend(_condition_fact_names(rule.get("when", {})))
    return tuple(dict.fromkeys(names))


def _condition_fact_names(condition: Any) -> list[str]:
    if not isinstance(condition, Mapping):
        return []
    if "fact" in condition:
        name = condition.get("fact")
        return [name] if isinstance(name, str) else []
    if "all" in condition and isinstance(condition["all"], list):
        return [name for child in condition["all"] for name in _condition_fact_names(child)]
    if "any" in condition and isinstance(condition["any"], list):
        return [name for child in condition["any"] for name in _condition_fact_names(child)]
    if "not" in condition:
        return _condition_fact_names(condition["not"])
    return []


def _rules(compiled_ruleset: Any) -> list[Mapping[str, Any]]:
    if isinstance(compiled_ruleset, Mapping):
        rules = compiled_ruleset.get("rules", [])
    else:
        rules = getattr(compiled_ruleset, "rules", [])
    if not isinstance(rules, Sequence) or isinstance(rules, (str, bytes)):
        return []
    return [rule for rule in rules if isinstance(rule, Mapping)]


def ordered_rules(compiled_ruleset: Any) -> list[Mapping[str, Any]]:
    rules = _rules(compiled_ruleset)
    # Official compiled-rule shape (§1.1) does not show priority/enabled, while
    # those fields exist on the English input. If Member 1 preserves priority,
    # enforce it here. If not, its returned list must already be priority/id
    # ordered; disabled rules must either carry enabled=False or be omitted.
    if rules and all("priority" in rule for rule in rules):
        return sorted(rules, key=lambda rule: (rule["priority"], str(rule.get("id", ""))))
    return rules


def evaluate_rules(
    compiled_ruleset: Any,
    resolve_fact: Callable[[str], Any],
) -> RuleEvaluation:
    """Evaluate all matching rules until a matching stop=true rule."""
    default = _default_outcome(compiled_ruleset)
    matches: list[MatchedRule] = []

    for rule in ordered_rules(compiled_ruleset):
        if rule.get("enabled", True) is False:
            continue
        if not isinstance(rule.get("id"), str) or "when" not in rule or "stop" not in rule:
            raise ValueError("Compiled rules must contain string id, when condition, and stop flag")
        condition = rule.get("when")
        if not evaluate_condition(condition, resolve_fact):
            continue
        outcome = rule.get("then")
        if not isinstance(outcome, Mapping):
            # A malformed compiler result is an integration error rather than
            # a silently fabricated decision.
            raise ValueError(f"Compiled rule {rule.get('id')!r} has no 'then' outcome")
        decision = outcome.get("decision")
        reason = outcome.get("reason")
        freeze = outcome.get("freeze", False)
        stop = rule.get("stop")
        if decision not in VALID_DECISIONS or reason not in VALID_REASONS:
            raise ValueError(f"Compiled rule {rule.get('id')!r} has an invalid outcome")
        if not isinstance(freeze, bool) or not isinstance(stop, bool):
            raise ValueError(f"Compiled rule {rule.get('id')!r} has invalid freeze/stop flags")
        matches.append(
            MatchedRule(
                rule_id=str(rule.get("id", "")),
                decision=decision,
                reason=reason,
                freeze=freeze,
                stop=stop,
            )
        )
        if stop:
            break

    if not matches:
        return RuleEvaluation(
            decision=default[0],
            reason_codes=(default[1],),
            matched_rules=(),
            matched_outcomes=(),
            freeze=False,
        )

    # The specification says the default applies only when no rule matches.
    # Consequently, when continue allows multiple matches, the last matching
    # rule supplies the final decision. All matches/reasons remain observable.
    return RuleEvaluation(
        decision=matches[-1].decision,
        reason_codes=tuple(match.reason for match in matches),
        matched_rules=tuple(match.rule_id for match in matches),
        matched_outcomes=tuple(matches),
        freeze=any(match.decision == "DECLINE" and match.freeze for match in matches),
    )


def _default_outcome(compiled_ruleset: Any) -> tuple[str, str]:
    if isinstance(compiled_ruleset, Mapping):
        default = compiled_ruleset.get("default", {})
    else:
        default = getattr(compiled_ruleset, "default", {})
    if not isinstance(default, Mapping):
        default = {}
    decision = default.get("decision", "APPROVE")
    reason = default.get("reason", "NONE")
    if decision not in VALID_DECISIONS or reason not in VALID_REASONS:
        raise ValueError("Compiled ruleset has an invalid default outcome")
    return decision, reason
