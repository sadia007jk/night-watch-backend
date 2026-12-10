# compiler.py
from night_watch.rule_compiler import compile_rules, RuleCompilationError

def compile_ruleset(ruleset: dict) -> dict:
    """Bridges the full ruleset to the new RuleCompiler."""
    raw_rules = ruleset.get("rules", [])
    
    # This will raise RuleCompilationError if the text is invalid, 
    # which app/main.py will catch and return as 422 COMPILATION_FAILED
    compiled_rules = compile_rules(raw_rules)
    
    return {
        "default": ruleset.get("default", {"decision": "APPROVE", "reason": "NONE"}),
        "rules": compiled_rules
    }