# compiler.py
def compile_ruleset(ruleset: dict) -> dict:
    """A hardcoded compiler for the Night 0 specific rules."""
    compiled_rules = []
    
    for rule in ruleset.get("rules", []):
        if not rule.get("enabled", True):
            continue
            
        rule_id = rule["id"]
        
        # Rule R-ATO-02 (Decline & Freeze)
        if rule_id == "R-ATO-02":
            compiled_rules.append({
                "id": rule_id,
                "priority": rule.get("priority", 10),
                "enabled": True,
                "when": {
                    "all": [
                        {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
                        {"fact": "counterparty.is_new", "op": "eq", "value": True},
                        {
                            "any": [
                                {"fact": "event.amount", "op": "gte", "value": 50000},
                                {"fact": "f.out_count_10m", "op": "gte", "value": 1}
                            ]
                        }
                    ]
                },
                "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True},
                "stop": True
            })
            
        # Rule R-ATO-03 (Hold)
        elif rule_id == "R-ATO-03":
            compiled_rules.append({
                "id": rule_id,
                "priority": rule.get("priority", 20),
                "enabled": True,
                "when": {
                    "all": [
                        {"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
                        {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}
                    ]
                },
                "then": {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": False},
                "stop": False
            })

    return {
        "default": ruleset.get("default", {"decision": "APPROVE", "reason": "NONE"}),
        "rules": compiled_rules
    }