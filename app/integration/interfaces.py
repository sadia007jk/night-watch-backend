from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence


@dataclass(frozen=True, slots=True)
class DecisionContext:
    """Read-only session snapshot supplied to Member 2 for one money-out event."""

    available_balance: int
    history: Sequence[Mapping[str, Any]]
    confirmed_fraudsters: frozenset[str]
    beneficiary_events: Sequence[Mapping[str, Any]]
    account_customer_ids: Mapping[str, str]
    timezone: str = "Asia/Dhaka"


@dataclass(frozen=True, slots=True)
class MatchedRuleOutcome:
    """Internal outcome for one matching compiled rule (not an HTTP field)."""

    rule_id: str
    decision: str
    reason: str
    freeze: bool
    stop: bool


@dataclass(frozen=True, slots=True)
class DecisionResult:
    decision: str
    reason_codes: list[str]
    matched_rules: list[str] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)
    freeze: bool = False
    explanation: str | None = None
    matched_outcomes: list[MatchedRuleOutcome] = field(default_factory=list)


class RuleCompiler(Protocol):
    """Member 1 contract: compile one complete English ruleset."""

    def compile_ruleset(self, ruleset: Mapping[str, Any]) -> Any:
        """Return an opaque compiled ruleset or raise CompilationError."""
        ...


class DecisionEngine(Protocol):
    """Member 2 contract: compute facts/features and evaluate compiled rules."""

    def evaluate(
        self,
        event: Mapping[str, Any],
        compiled_ruleset: Any,
        context: DecisionContext,
    ) -> DecisionResult:
        ...
