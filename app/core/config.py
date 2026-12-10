import os
from dataclasses import dataclass

@dataclass
class Settings:
    rule_compiler: str | None = None
    decision_engine: str | None = None
    max_gap_wait_ms: int = 7000

    @classmethod
    def from_env(cls):
        return cls(
            rule_compiler=os.environ.get("NIGHTWATCH_RULE_COMPILER"),
            decision_engine=os.environ.get("NIGHTWATCH_DECISION_ENGINE"),
            max_gap_wait_ms=int(os.environ.get("NIGHTWATCH_MAX_GAP_WAIT_MS", 7000))
        )