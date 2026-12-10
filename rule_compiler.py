"""Deterministic compiler for the NIGHT WATCH controlled English rule language.

This module compiles prose only. It does not evaluate conditions or compute facts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping


OPAQUE_MISSING_PREFIX = "__opaque_missing__:"


class RuleCompilationError(ValueError):
    """Raised when a rule text cannot be parsed without guessing."""


class _AmbiguousFactError(RuleCompilationError):
    """A complete semantic phrase matches more than one supported fact."""


@dataclass(frozen=True)
class _Outcome:
    decision: str
    reason: str
    freeze: bool
    stop: bool


# Canonical phrase fragments from RULE_COMPILER_SPEC.md. Matching is case-insensitive
# for grammar only; captured quoted values are copied byte-for-byte as Python text.
_FACT_PHRASES: dict[str, tuple[str, ...]] = {
    "event.type": ("event type",),
    "event.amount": ("amount",),
    "event.account_id": ("customer's account", "customer’s account", "source account id"),
    "event.customer.id": ("customer id", "customer's id", "customer’s id"),
    "event.customer.segment": ("customer segment", "segment of this customer"),
    "event.customer.age_band": ("customer's age band", "customer’s age band", "age band of this customer"),
    "event.customer.account_age_days": ("customer's account age in days", "customer’s account age in days", "days since this customer's account was opened"),
    "event.customer.last_active_days": ("days since this customer was last active before tonight",),
    "event.customer.avg_monthly_out": ("customer's average monthly outgoing amount", "customer’s average monthly outgoing amount"),
    "event.customer.home_geo": ("customer's home geo", "customer’s home geo", "customer's usual city or district", "customer’s usual city or district"),
    "event.geo": ("event geo", "geo where this event was made", "place where this event was made"),
    "event.device_id": ("device used", "device id used"),
    "event.rail": ("transfer rail", "rail used for this transfer"),
    "event.memo": ("memo", "memo written by the customer", "memo written by this customer"),
    "event.counterparty.account_id": ("payee account", "counterparty account"),
    "event.counterparty.bank": ("payee's bank", "payee’s bank"),
    "event.counterparty.name": ("payee's name", "payee’s name"),
    "event.counterparty.first_seen": ("counterparty first-seen date", "date this customer first paid this payee"),
    "event.agent_id": ("mfs agent", "agent id"),
    "event.card_id": ("card used", "card id"),
    "event.merchant.id": ("merchant id",),
    "event.merchant.category": ("merchant category", "what the merchant sells"),
    "event.merchant.country": ("merchant country",),
    "event.entry_mode": ("entry mode", "how the card was used"),
    "event.biller_category": ("biller category", "kind of bill"),
    "event.source": ("salary source", "who paid the salary"),
    "event.source_country": ("remittance source country", "country the remittance came from"),
    "event.success": ("login success", "login worked", "login succeeded"),
    "event.old_device_id": ("device before the change", "old device id"),
    "event.new_device_id": ("device after the change", "new device id"),
    "event.method": ("password reset method", "method used to reset the password"),
    "event.beneficiary.account_id": ("beneficiary account", "account saved as a beneficiary", "account saved as a payee"),
    "event.beneficiary.bank": ("beneficiary bank", "saved beneficiary's bank"),
    "event.beneficiary.name": ("beneficiary name", "saved beneficiary's name"),
    "event.ref_seq": ("seq of the earlier event", "sequence number of the earlier event"),
    "event.verdict": ("analyst verdict", "verdict on the earlier event"),
    "account.balance": ("available balance", "balance the customer could still spend", "account balance"),
    "txn.hour": ("hour on a dhaka clock", "hour shown by a dhaka clock"),
    "txn.geo_is_home": ("event geo exactly equals the customer's home geo", "geo is exactly the customer's home geo"),
    "txn.amount_pct_of_monthly_avg": ("amount as a percentage of the customer's average monthly outgoing amount", "floor of amount times 100 divided by the greater of 1 and the customer's average monthly outgoing amount"),
    "counterparty.is_new": ("whether this is a transfer to a payee this customer has never paid before", "whether the transfer payee is new", "whether the payee is new", "payee is new", "payee this customer has never paid before", "payee they have never paid before"),
    "counterparty.first_seen_days": ("calendar days ago this customer first paid this payee", "days ago this customer first paid this payee"),
    "counterparty.confirmed_fraud": ("analysts confirmed this payee fraudulent", "bank's analysts confirmed this payee as a fraudster"),
    "counterparty.mins_since_beneficiary_add": ("full minutes since this customer last added this payee as a beneficiary", "minutes since this customer last added this payee as a beneficiary"),
    "f.agents_90m": ("number of different mfs agents among earlier mfs cash-outs of this same account in the 90 minutes before this event",),
    "f.bills_20m": ("number of earlier bill payments of this same account in the 20 minutes before this event",),
    "f.card_30m": ("number of earlier card payments on this same card in the 30 minutes before this event",),
    "f.card_cnt_5m": ("number of earlier card payments on this same card in the 5 minutes before this event",),
    "f.card_count_10m": ("number of earlier card payments on this same card in the 10 minutes before this event",),
    "f.card_max_120m": ("largest amount among earlier card payments on this same card in the 120 minutes before this event, including this event if it qualifies",),
    "f.card_max_30m": ("largest amount among earlier card payments on this same card in the 30 minutes before this event",),
    "f.card_txn_15m": ("number of earlier card payments on this same card in the 15 minutes before this event",),
    "f.cash_count_60m": ("number of earlier mfs cash-outs of this same customer in the 60 minutes before this event",),
    "f.cash_max_45m": ("largest amount among earlier mfs cash-outs of this same account in the 45 minutes before this event",),
    "f.cashouts_10m": ("number of earlier mfs cash-outs of this same account in the 10 minutes before this event",),
    "f.cp_senders_30m": ("number of different source accounts among earlier transfers to this same payee in the 30 minutes before this event, including this event if it qualifies",),
    "f.cust_amt_60m": ("sum of amounts over earlier transfers or logins of this same customer in the 60 minutes before this event",),
    "f.dev_big_60m": ("number of earlier transfers or mfs cash-outs on this same device with amounts of 10000 taka or more in the 60 minutes before this event",),
    "f.dev_fail_30m": ("number of earlier failed logins on this same device in the 30 minutes before this event",),
    "f.dev_people_60m": ("number of different customers among earlier logins or transfers on this same device in the 60 minutes before this event",),
    "f.devices_60m": ("number of different devices among earlier logins of this same customer in the 60 minutes before this event",),
    "f.failed_25m": ("number of earlier failed logins of this same customer in the 25 minutes before this event",),
    "f.last_memo": ("memo of the latest earlier transfer of this same account",),
    "f.last_out_memo": ("memo of the latest earlier transfer or mfs cash-out of this same account",),
    "f.last_reset_method": ("method of the latest earlier password reset of this same customer",),
    "f.mins_since_device_change": ("whole minutes since the latest earlier device change of this same customer",),
    "f.mins_since_fail": ("whole minutes since the latest earlier failed login of this same customer",),
    "f.mins_since_login": ("whole minutes since the latest earlier successful login of this same customer",),
    "f.mins_since_out": ("whole minutes since the latest earlier transfer, mfs cash-out, card payment or bill payment of this same account",),
    "f.mins_since_reset": ("whole minutes since the latest earlier password reset of this same customer",),
    "f.mins_since_sim_swap": ("whole minutes since the latest earlier sim swap of this same customer",),
    "f.new_device": ("new device id from the latest earlier device change of this same customer",),
    "f.out_cnt_60m": ("number of earlier outgoing payments (transfers, mfs cash-outs, card payments or bill payments) from this same account in the 60 minutes before this event",),
    "f.out_sum_30m_inc": ("sum of amounts over earlier outgoing payments (transfers, mfs cash-outs, card payments or bill payments) from this same account in the 30 minutes before this event, including this event if it qualifies",),
    "f.out_new_sum_90m": ("sum of amounts over earlier transfers from this same account to payees never paid before in the 90 minutes before this event",),
    "f.payers_60m": ("number of different source accounts among earlier transfers to this same payee in the 60 minutes before this event",),
    "f.senders_15m": ("number of different source accounts among earlier transfers to this same payee in the 15 minutes before this event, including this event if it qualifies",),
    "f.senders_to_cp_60m": ("number of different source accounts among earlier transfers to this same payee in the 60 minutes before this event, including this event if it qualifies",),
    "f.small_card_10m": ("number of earlier card payments on this same card of 100 taka or less in the 10 minutes before this event",),
    "f.tr_max_60m": ("largest amount among earlier transfers from this same account in the 60 minutes before this event",),
}


_WINDOW_FACTS = {
    "f.failed_logins_{N}m": {20, 30, 45, 60},
    "f.out_count_{N}m": {10, 15, 20, 25, 30},
    "f.out_sum_{N}m": {15, 30, 60, 90},
}

_REASONS = {
    "an account takeover": "ACCOUNT_TAKEOVER",
    "mule activity": "MULE_ACTIVITY",
    "a social engineering scam": "SOCIAL_ENGINEERING_SCAM",
    "card testing": "CARD_TESTING",
    "a dormant reactivation": "DORMANT_REACTIVATION",
    "no fraud reason": "NONE",
}
_BOOLEAN_FACTS = {
    "event.success", "txn.geo_is_home", "counterparty.is_new", "counterparty.confirmed_fraud",
}
_ENUMS: dict[str, tuple[tuple[str, str], ...]] = {
    "event.type": (("event type is a login", "LOGIN"), ("event type is a device change", "DEVICE_CHANGE"), ("event type is a sim swap", "SIM_SWAP"), ("event type is a password reset", "PASSWORD_RESET"), ("event type is a beneficiary add", "BENEFICIARY_ADD"), ("event type is a transfer", "TRANSFER"), ("event type is an mfs cash-out", "MFS_CASHOUT"), ("event type is a card payment", "CARD_TXN"), ("event type is a bill payment", "BILL_PAY"), ("event type is a salary credit", "SALARY_CREDIT"), ("event type is an incoming remittance", "REMITTANCE_IN"), ("event type is an analyst verdict", "ANALYST_VERDICT")),
    "event.rail": (("sent by npsb", "NPSB"), ("sent by beftn", "BEFTN"), ("sent by rtgs", "RTGS"), ("sent internally", "INTERNAL")),
    "event.customer.segment": (("student customers", "STUDENT"), ("salaried customers", "SALARIED"), ("business customers", "BUSINESS"), ("elderly customers", "ELDERLY"), ("expat family customers", "EXPAT_FAMILY"), ("general customers", "GENERAL")),
    "event.customer.age_band": (("aged 18 to 25", "18-25"), ("aged 26 to 35", "26-35"), ("aged 36 to 45", "36-45"), ("aged 46 to 59", "46-59"), ("aged 60 or more", "60+")),
    "event.entry_mode": (("the card was used online", "ONLINE"), ("the card was used at a point of sale", "POS")),
    "event.verdict": (("analysts said fraud", "FRAUD"), ("analysts said legit", "LEGIT")),
}


def compile_rule(rule: Mapping[str, Any]) -> dict[str, Any]:
    """Compile an organizer rule object to the official compiled-rule JSON shape.

    Expected input fields are ``id`` and ``text``. Ruleset JSON validation is owned
    by the caller; this function reports text/compilation failures only.
    """
    if not isinstance(rule, Mapping):
        raise RuleCompilationError("rule must be a mapping")
    rule_id, text = rule.get("id"), rule.get("text")
    if not isinstance(rule_id, str) or not isinstance(text, str):
        raise RuleCompilationError("rule requires string id and text")
    outcome, condition_text = _extract_outcome(text)
    condition = _parse_condition(condition_text)
    compiled = {
        "id": rule_id,
        "when": condition,
        "then": {
            "decision": outcome.decision,
            "reason": outcome.reason,
            "freeze": outcome.freeze,
        },
        "stop": outcome.stop,
    }
    _validate_compiled_rule(compiled)
    return compiled


def compile_rules(rules: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Compile enabled rules and return them in priority/id evaluation order."""
    rows = [r for r in rules if r.get("enabled", True)]
    rows.sort(key=lambda r: (r["priority"], r["id"]))
    return [compile_rule(r) for r in rows]


def _extract_outcome(text: str) -> tuple[_Outcome, str]:
    lower = _mask_quoted(text).lower()
    decisions = [(m.start(), m.end(), val) for phrase, val in (
        ("approve it", "APPROVE"), ("hold it for the analysts", "HOLD"),
        ("hold it", "HOLD"), ("decline it", "DECLINE"))
        for m in re.finditer(re.escape(phrase), lower)]
    # Prefer the longer HOLD phrase; nested match is the same outcome and is consumed once.
    decisions = _dedupe_spans(decisions)
    if len(decisions) != 1:
        raise RuleCompilationError("rule must state exactly one supported decision")
    dstart, dend, decision = decisions[0]

    reasons = [(m.start(), m.end(), reason) for phrase, reason in _REASONS.items()
               for m in re.finditer(re.escape("as " + phrase if phrase != "no fraud reason" else "with " + phrase), lower)]
    if len(reasons) != 1:
        raise RuleCompilationError("rule must state exactly one supported reason")
    rstart, rend, reason = reasons[0]

    stops = []
    for phrase, val in (("don't check any further rules", True), ("keep checking the rest", False)):
        stops.extend((m.start(), m.end(), val) for m in re.finditer(re.escape(phrase), lower))
    if len(stops) != 1:
        raise RuleCompilationError("rule must state exactly one stop/continue phrase")
    sstart, send, stop = stops[0]

    freezes = list(re.finditer(r"\bfreeze the account\b", lower))
    if len(freezes) > 1:
        raise RuleCompilationError("freeze phrase may appear at most once")
    freeze = bool(freezes)
    if freeze and decision != "DECLINE":
        raise RuleCompilationError("freeze is valid only for DECLINE")

    spans = [(dstart, dend), (rstart, rend), (sstart, send)]
    spans.extend((m.start(), m.end()) for m in freezes)
    residue = list(text)
    for start, end in spans:
        residue[start:end] = " " * (end - start)
    cond = "".join(residue)
    # Outcome connectors are grammar, not conditions.
    cond = re.sub(r"(?i)\bonce that matches\b", " ", cond)
    cond = re.sub(r"(?i)^\s*(?:and\s+)?(?:if|when|then)\b\s*", " ", cond)
    cond = re.sub(r"(?i)\s*(?:then|and)\s*[,.]*\s*$", " ", cond)
    cond = re.sub(r"(?i),\s*then\s*$", " ", cond)
    cond = re.sub(r"(?i)(?:,\s*and|\s+(?:and|then))\s*$", " ", cond)
    cond = re.sub(r"[,. ;]+\s*$", " ", cond)
    cond = re.sub(r"(?i)(?:,\s*and|\s+and)\s*$", " ", cond)
    cond = _collapse_unquoted_whitespace(cond).strip()
    return _Outcome(decision, reason, freeze, stop), cond


def _dedupe_spans(spans: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    for span in sorted(spans, key=lambda x: (x[0], -(x[1] - x[0]))):
        if out and span[0] < out[-1][1]:
            if span[2] == out[-1][2]:
                continue
        out.append(span)
    return out


def _mask_quoted(text: str) -> str:
    """Blank quoted literals for grammar scans while retaining source offsets."""
    chars = list(text)
    in_quote = False
    escaped = False
    for i, char in enumerate(chars):
        if escaped:
            chars[i] = " "
            escaped = False
            continue
        if char == "\\" and in_quote:
            chars[i] = " "
            escaped = True
            continue
        if char == '"':
            in_quote = not in_quote
            chars[i] = " "
            continue
        if in_quote:
            chars[i] = " "
    if in_quote:
        raise RuleCompilationError("unclosed quoted literal")
    return "".join(chars)


def _collapse_unquoted_whitespace(text: str) -> str:
    chars: list[str] = []
    in_quote = False
    escaped = False
    pending_space = False
    for char in text:
        if escaped:
            chars.append(char)
            escaped = False
            continue
        if in_quote and char == "\\":
            chars.append(char)
            escaped = True
            continue
        if char == '"':
            if pending_space and chars:
                chars.append(" ")
            pending_space = False
            in_quote = not in_quote
            chars.append(char)
        elif not in_quote and char.isspace():
            pending_space = True
        else:
            if pending_space and chars:
                chars.append(" ")
            pending_space = False
            chars.append(char)
    return "".join(chars)


def _parse_condition(text: str) -> dict[str, Any]:
    s = text.strip().rstrip(". ")
    s = re.sub(r"(?i),\s*then\s*$", "", s)
    grammar = _mask_quoted(s)
    if re.search(r"(?i)\bbecause\b", grammar):
        raise RuleCompilationError("extra purpose or condition prose is not supported")
    s = re.sub(r"(?i)^(if|when)\s+", "", s).strip()
    s = re.sub(r"(?i)^that\s+", "", s).strip()
    if not s:
        raise RuleCompilationError("condition is empty")

    low = _mask_quoted(s).lower()
    if low.startswith("it is not the case that "):
        return {"not": _parse_condition(s[len("it is not the case that "):])}

    # Exact §1.7 empty value-list statements are leaves, not Boolean groups.
    if "one of an empty list of values, which is never true" in low or "none of an empty list of values, which is always true" in low:
        return _parse_leaf(s)

    if "all of an empty list of conditions" in low:
        if not re.fullmatch(r"all of an empty list of conditions are met, which is always true", low):
            raise RuleCompilationError("empty all group requires its stated truth value")
        return {"all": []}
    if "any one of an empty list of conditions" in low:
        if not re.fullmatch(r"any one of an empty list of conditions(?: is true)?, which is never true", low):
            raise RuleCompilationError("empty any group requires its stated truth value")
        return {"any": []}

    m = re.match(r"(?is)^all of these are true\s*:\s*(.*)$", s)
    if m:
        return {"all": [_parse_condition(p) for p in _split_list(m.group(1))]}
    m = re.match(r"(?is)^any one of these is true\s*:\s*(.*)$", s)
    if m:
        return {"any": [_parse_condition(p) for p in _split_list(m.group(1))]}
    m = re.match(r"(?is)^three things come together\s*:\s*(.*)$", s)
    if m:
        return {"all": [_parse_condition(p) for p in _split_list(m.group(1))]}

    if low.startswith("both "):
        parts = _split_top(s[5:], " and ")
        if len(parts) == 2:
            return {"all": [_parse_condition(p) for p in parts]}
    if low.startswith("either "):
        parts = _split_last_top(s[7:], " or ")
        if len(parts) == 2:
            return {"any": [_parse_condition(p) for p in parts]}

    # Leaf markers have priority over conjunction splitting: list items and the
    # phrase “missing or null” can contain conjunction-like words.
    if re.search(r"(?i)\b(?:is one of|is none of|contains any of these|is missing or null)\b", low):
        return _parse_leaf(s)

    if low.startswith("three things come together"):
        m = re.match(r"(?is)^three things come together\s*:\s*(.*)$", s)
        if m:
            return {"all": [_parse_condition(p) for p in _split_list(m.group(1))]}

    # Resolve a complete fact phrase before interpreting a connective that is
    # itself part of a registered description (e.g. “usual city or district”).
    # Otherwise allow the ordinary group parser to consume the whole expression;
    # this prevents a leaf-shaped suffix from swallowing earlier conditions.
    has_and = len(_split_top(s, " and ")) > 1
    has_or = len(_split_top(s, " or ")) > 1
    connective_alias = any(
        (has_and and " and " in alias.lower() or has_or and " or " in alias.lower())
        and re.search(r"(?i)(?<![\w])" + re.escape(alias) + r"(?![\w])", s)
        for phrases in _FACT_PHRASES.values() for alias in phrases
    )
    if not (has_and or has_or) or connective_alias:
        try:
            return _parse_leaf(s)
        except RuleCompilationError:
            pass

    # Night 0's explicit scope: A, and on top of both of those either B or C.
    m = re.match(r"(?is)^(.*?),?\s*and on top of both of those\s+either\s+(.*)$", s)
    if m:
        branches = _split_last_top(m.group(2), " or ")
        if len(branches) != 2:
            raise RuleCompilationError("ambiguous nested either/or group")
        left = _parse_condition(m.group(1))
        left_children = left["all"] if set(left) == {"all"} else [left]
        return {"all": [*left_children, {"any": [_parse_condition(branches[0]), _parse_condition(branches[1])]}]}

    # Recursively parse an explicit OR child after an ALL conjunction.
    parts = _split_top(s, " and ")
    if len(parts) > 1:
        return {"all": [_parse_condition(p) for p in parts]}
    parts = _split_top(s, " or ")
    if len(parts) > 1:
        raise RuleCompilationError("bare OR grouping is ambiguous; use either/either-list wording")

    return _parse_leaf(s)


def _split_list(s: str) -> list[str]:
    # List delimiters are explicit commas and a final conjunction; nested expressions
    # are handled by their own markers before this function is reached.
    s = re.sub(r",\s*(and|or)\s+", ", ", s, flags=re.I)
    parts = _split_top(s, ",")
    if len(parts) == 1:
        parts = _split_top(s, " and ")
    if not parts or any(not p.strip() for p in parts):
        raise RuleCompilationError("malformed condition list")
    return [p.strip() for p in parts]


def _split_top(s: str, delimiter: str) -> list[str]:
    pieces: list[str] = []
    start, i, quote, depth = 0, 0, False, 0
    low, dlow = s.lower(), delimiter.lower()
    while i < len(s):
        ch = s[i]
        if ch == '"':
            quote = not quote
        elif not quote:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth < 0:
                    raise RuleCompilationError("unbalanced parentheses")
            if depth == 0 and low.startswith(dlow, i):
                if dlow == " or " and re.match(r"(?:more|less)\b", low[i + len(delimiter):]):
                    i += len(delimiter)
                    continue
                pieces.append(s[start:i].strip())
                i += len(delimiter)
                start = i
                continue
        i += 1
    if quote or depth != 0:
        raise RuleCompilationError("unbalanced quote or parentheses")
    if pieces:
        pieces.append(s[start:].strip())
        if any(not p for p in pieces):
            raise RuleCompilationError("empty condition group member")
        return pieces
    return [s.strip()]


def _split_last_top(s: str, delimiter: str) -> list[str]:
    parts = _split_top(s, delimiter)
    if len(parts) <= 2:
        return parts
    # In boundary language, “X or more/less” contains the word OR but is part of
    # the numeric comparison. The group separator is the final top-level OR.
    return [delimiter.join(parts[:-1]), parts[-1]]


def _parse_leaf(text: str) -> dict[str, Any]:
    s = text.strip().rstrip(".,; ")
    low = _mask_quoted(s).lower()
    if re.search(r"\d,\d", low):
        raise RuleCompilationError("numeric separators are not allowed")

    failed_count = re.fullmatch(r"(?:the customer has )?failed to log in\s+(\d+)\s+or more times in the\s+(\d+)\s+minutes before this event", low, re.I)
    if failed_count:
        window = int(failed_count.group(2))
        if window not in _WINDOW_FACTS["f.failed_logins_{N}m"]:
            raise RuleCompilationError("unsupported failed-login feature window")
        return {"fact": f"f.failed_logins_{window}m", "op": "gte", "value": int(failed_count.group(1))}

    explicit_failed_count = re.fullmatch(r"number of earlier logins of this same customer where login success was false in the (\d+) minutes before this event is (\d+) or more", low, re.I)
    if explicit_failed_count:
        window, threshold = map(int, explicit_failed_count.groups())
        if window not in _WINDOW_FACTS["f.failed_logins_{N}m"]:
            raise RuleCompilationError("unsupported failed-login feature window")
        return {"fact": f"f.failed_logins_{window}m", "op": "gte", "value": threshold}

    sim_age = re.fullmatch(r"(?:(?:the customer’s|the customer's|their) )?sim was swapped\s+(\d+)\s+minutes? ago or less|(?:(?:the customer's|the customer’s|the) )?latest sim swap was\s+(\d+)\s+minutes? ago or less", low, re.I)
    if sim_age:
        return {"fact": "f.mins_since_sim_swap", "op": "lte", "value": int(sim_age.group(1) or sim_age.group(2))}

    outgoing_count = re.fullmatch(
        r"(?:the )?(?:account|this account)\s+(?:(?:has\s+)?already\s+)?(?:sent|made)\s+(?:(\d+)\s+or more|at least\s+(\d+))\s+outgoing payments?\s*\(\s*(?:a\s+)?transfers?[^)]*(?:mfs cash-outs?)[^)]*(?:card payments?)[^)]*(?:bill payments?)[^)]*\)\s+in the\s+(\d+)\s+minutes? before this one",
        low, re.I)
    if outgoing_count:
        window = int(outgoing_count.group(3))
        if window not in _WINDOW_FACTS["f.out_count_{N}m"]:
            raise RuleCompilationError("unsupported outgoing-count feature window")
        return {"fact": f"f.out_count_{window}m", "op": "gte", "value": int(outgoing_count.group(1) or outgoing_count.group(2))}

    # Empty value lists are exact §1.7 wording.
    empty_in = re.fullmatch(r"(.+?)\s+is one of an empty list of values, which is never true", s, re.I)
    if empty_in:
        fact = _resolve_fact_or_opaque(empty_in.group(1))
        return {"fact": fact, "op": "in", "value": []}
    empty_not_in = re.fullmatch(r"(.+?)\s+is none of an empty list of values, which is always true", s, re.I)
    if empty_not_in:
        fact = _resolve_fact_or_opaque(empty_not_in.group(1))
        return {"fact": fact, "op": "not_in", "value": []}

    missing = re.search(r"\bis missing or null\b", low)
    if missing:
        if low[missing.end():].strip(" .,;"):
            raise RuleCompilationError("unparsed words remain after missing/null condition")
        return {"fact": _resolve_fact_or_opaque(s[:missing.start()]), "op": "is_missing"}

    contains = re.search(r"\bcontains any of these, ignoring case\s*:", low, re.I)
    if contains:
        fact = _resolve_fact_or_opaque(s[:contains.start()])
        values = _parse_value_list(s[contains.end():], strings_only=True)
        return {"fact": fact, "op": "contains_any", "value": values}

    list_match = re.search(r"\bis one of\b", low, re.I)
    op = "in"
    if not list_match:
        list_match = re.search(r"\bis none of(?:\s+these)?\s*:?", low, re.I)
        op = "not_in"
    if list_match:
        fact = _resolve_fact_or_opaque(s[:list_match.start()])
        raw = s[list_match.end():].lstrip()
        values = _parse_value_list(raw, enum_fact=fact)
        return {"fact": fact, "op": op, "value": values}

    # Published enum wording is a direct equality predicate. Resolve it before
    # numeric parsing so “aged 60 or more” remains age_band="60+".
    enum_matches: list[tuple[int, int, str, str]] = []
    for fact, values in _ENUMS.items():
        for phrase, value in sorted(values, key=lambda p: -len(p[0])):
            match = re.search(r"(?<![\w])" + re.escape(phrase) + r"(?![\w])", low)
            if match:
                enum_matches.append((match.start(), match.end(), fact, value))
    if enum_matches:
        # A published enum phrase is a complete predicate. Do not ignore text
        # around it; for direct predicates it must be the whole condition.
        first = min(enum_matches, key=lambda entry: (entry[0], -(entry[1] - entry[0])))
        start, end, fact, value = first
        prefix = low[:start].strip(" .,;")
        suffix = low[end:].strip(" .,;")
        permitted_prefixes = {
            "event.rail": {"", "transfer was", "this transfer was", "transfer is", "this transfer is", "the transfer is"},
            "event.customer.segment": {"", "customer segment is", "the customer segment is"},
            "event.customer.age_band": {"", "customer's age band is", "customer’s age band is", "the customer's age band is", "the customer’s age band is"},
            "event.entry_mode": {"", "the card was used", "card was used"},
            "event.verdict": {""},
            "event.type": {""},
        }
        if prefix not in permitted_prefixes.get(fact, {""}) or suffix:
            raise RuleCompilationError("unparsed words around enum condition")
        return {"fact": fact, "op": "eq", "value": value}

    # Numeric inequalities, longest/more specific wording first.
    comparisons = (
        (r"\b(-?\d+)\s+minutes? ago\s+or\s+less\b", "lte"),
        (r"\b(-?\d+)\s+taka\s+or\s+more\b", "gte"),
        (r"\b(-?\d+)\s+taka\s+or\s+less\b", "lte"),
        (r"\bno more than\s+(-?\d+)\b(?:\s+taka)?", "lte"),
        (r"\b(-?\d+)\s+or more\b", "gte"),
        (r"\bat least\s+(-?\d+)\b(?:\s+taka)?", "gte"),
        (r"\bmore than\s+(-?\d+)\b(?:\s+taka)?", "gt"),
        (r"\bless than\s+(-?\d+)\b(?:\s+days?)?", "lt"),
    )
    for pattern, op in comparisons:
        m = re.search(pattern, low, re.I)
        if m:
            if s[m.end():].strip(" .,;"):
                raise RuleCompilationError("unparsed words remain after numeric comparison")
            fact_text = s[:m.start()]
            if op == "lte" and fact_text.lower().endswith("amount is"):
                fact_text = fact_text[:-len("is")]
            try:
                fact = _resolve_fact_or_opaque(fact_text)
            except RuleCompilationError:
                if _looks_unambiguous_unknown(fact_text):
                    fact = OPAQUE_MISSING_PREFIX + re.sub(r"(?i)\s+is\s*$", "", fact_text.strip())
                else:
                    raise
            return {"fact": fact, "op": op, "value": int(m.group(1))}

    # Equality / inequality. Open values stay exact; enum phrases are recognized first.
    for phrase, op in (("is not equal to", "neq"), ("is something other than", "neq"), ("equals", "eq")):
        m = re.search(r"\b" + re.escape(phrase) + r"\b", low, re.I)
        if m:
            fact_text, raw = s[:m.start()], s[m.end():].strip()
            fact = _resolve_fact_or_opaque(fact_text)
            value = _parse_scalar(raw)
            if fact in _BOOLEAN_FACTS and isinstance(value, int) and not isinstance(value, bool) and not re.match(r"(?i)^the number\s+-?\d+$", raw):
                raise RuleCompilationError("numeric value type must be named when comparing with a Boolean fact")
            return {"fact": fact, "op": op, "value": value}

    # Canonical Boolean built-in wording in Night 0.
    if "payee they have never paid before" in low or "payee this customer has never paid before" in low:
        return {"fact": "counterparty.is_new", "op": "eq", "value": True}

    # Unambiguous table-external fact: retain the exact fact phrase in an opaque key.
    unknown = _parse_unknown_leaf(s)
    if unknown is not None:
        return unknown
    raise RuleCompilationError(f"unsupported or ambiguous condition: {text}")


def _parse_unknown_leaf(s: str) -> dict[str, Any] | None:
    m = re.search(r"\b(?:is|are)\s+(\d+)\s+or more\b", s, re.I)
    if not m:
        m = re.search(r"\b(?:is|are)\s+at least\s+(\d+)\b", s, re.I)
    if m:
        fact_phrase = s[:m.start()].strip()
        if not _looks_unambiguous_unknown(fact_phrase):
            raise RuleCompilationError("numeric condition does not identify a fact description")
        return {"fact": OPAQUE_MISSING_PREFIX + fact_phrase, "op": "gte", "value": int(m.group(1))}
    return None


def _looks_unambiguous_unknown(phrase: str) -> bool:
    p = phrase.lower()
    # Opaque facts are noun descriptions, not arbitrary prose preceding one.
    if re.match(r"^(?:please|note|remember|consider|check|look|notice|that|because|also|however)\b", p.strip()):
        return False
    # Outgoing payment populations have a mandatory four-kind definition under
    # §1.7. A shorter phrase cannot safely identify that unknown feature.
    if "outgoing payments" in p:
        required = ("earlier", "same account", "transfers", "mfs cash-outs", "card payments", "bill payments")
        return all(x in p for x in required) and re.search(r"in (?:the\s+)?\d+ minutes? before this event", p) is not None
    if _split_top(p, " and ") != [p.strip()] or _split_top(p, " or ") != [p.strip()]:
        return False
    phrase = re.sub(r"^(if|when|the|whether)\s+", "", p.strip())
    phrase = re.sub(r"\s+(is|are|was|were)$", "", phrase)
    return bool(re.fullmatch(r"[\w .'-]+", phrase)) and len(phrase.split()) >= 2


def _resolve_fact_or_opaque(phrase: str) -> str:
    try:
        return _resolve_fact(phrase)
    except _AmbiguousFactError:
        raise
    except RuleCompilationError:
        clean = phrase.strip()
        clean = re.sub(r"(?i)^\s*(if|when|whether)\s+", "", clean)
        clean = re.sub(r"(?i)\s+(is|are|was|were)\s*$", "", clean)
        if _looks_unambiguous_unknown(phrase) and clean:
            # Preserve source phrase (apart from the predicate/copula) as the
            # internal opaque identifier; the evaluator treats it as missing.
            return OPAQUE_MISSING_PREFIX + clean
        raise


def _validate_compiled_rule(rule: dict[str, Any]) -> None:
    if set(rule) != {"id", "when", "then", "stop"}:
        raise RuleCompilationError("internal compiled rule schema mismatch")
    if not isinstance(rule["id"], str) or type(rule["stop"]) is not bool:
        raise RuleCompilationError("internal compiled rule metadata type mismatch")
    then = rule["then"]
    if set(then) != {"decision", "reason", "freeze"}:
        raise RuleCompilationError("internal outcome schema mismatch")
    if then["decision"] not in {"APPROVE", "HOLD", "DECLINE"}:
        raise RuleCompilationError("internal decision invalid")
    if then["reason"] not in set(_REASONS.values()) or type(then["freeze"]) is not bool:
        raise RuleCompilationError("internal reason/freeze type mismatch")
    _validate_condition(rule["when"], 0)


def _validate_condition(condition: Any, depth: int) -> None:
    if not isinstance(condition, dict):
        raise RuleCompilationError("internal condition must be an object")
    if set(condition) == {"all"} or set(condition) == {"any"}:
        values = next(iter(condition.values()))
        if not isinstance(values, list):
            raise RuleCompilationError("internal group must contain an array")
        if depth >= 5 and values:
            raise RuleCompilationError("condition exceeds five nested levels")
        for child in values:
            _validate_condition(child, depth + 1)
        return
    if set(condition) == {"not"}:
        if depth >= 5:
            raise RuleCompilationError("condition exceeds five nested levels")
        _validate_condition(condition["not"], depth + 1)
        return
    if set(condition) not in ({"fact", "op"}, {"fact", "op", "value"}):
        raise RuleCompilationError("internal leaf schema mismatch")
    if not isinstance(condition["fact"], str) or condition["op"] not in {
        "eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"
    }:
        raise RuleCompilationError("internal leaf fact/operator invalid")
    op = condition["op"]
    has_value = "value" in condition
    if (op == "is_missing") == has_value:
        raise RuleCompilationError("internal missing operator value shape invalid")
    if op in {"gt", "gte", "lt", "lte"} and (not has_value or type(condition["value"]) is not int):
        raise RuleCompilationError("numeric operator requires an integer")
    if op in {"in", "not_in"} and (not has_value or not isinstance(condition["value"], list)):
        raise RuleCompilationError("membership operator requires an array")
    if op == "contains_any" and (not has_value or not isinstance(condition["value"], list) or any(not isinstance(v, str) for v in condition["value"])):
        raise RuleCompilationError("contains_any requires a string array")


def _resolve_fact(phrase: str) -> str:
    p = phrase.strip().lower()
    original = p
    p = re.sub(r"^(if|when|whether)\s+", "", p)
    p = re.sub(r"^(the current|this)\s+", "", p)
    p = re.sub(r"^the\s+", "", p)
    p = re.sub(r"\s+(?:is|are|was|were)\s*$", "", p)
    # Exact failed-login count phrasings, including C03/C08 and the conventional
    # full feature description.
    m = re.fullmatch(r"(?:the customer has )?failed to log in \d+ or more times in the (\d+) minutes before this event", p)
    if m and int(m.group(1)) in _WINDOW_FACTS["f.failed_logins_{N}m"]:
        return f"f.failed_logins_{m.group(1)}m"
    m = re.fullmatch(r"number of earlier logins of this same customer where login success was false in the (\d+) minutes before this event", p)
    if m and int(m.group(1)) in _WINDOW_FACTS["f.failed_logins_{N}m"]:
        return f"f.failed_logins_{m.group(1)}m"

    # A fact reference must start with a complete registered phrase. Choose the
    # longest complete phrase, and reject ties across facts rather than guessing.
    candidates: list[tuple[int, str]] = []
    for keyword, phrases in _FACT_PHRASES.items():
        for alias in phrases:
            a = alias.lower()
            if p == a or original == a:
                candidates.append((len(a), keyword))
    if candidates:
        longest = max(length for length, _ in candidates)
        facts = {fact for length, fact in candidates if length == longest}
        # Generic single-word cues are valid only as standalone fact names.
        if p.startswith("amount ") and any(w in p for w in ("failed login", "failed logins", "login")):
            facts.discard("event.amount")
        if len(facts) > 1:
            raise _AmbiguousFactError(f"ambiguous fact phrase: {phrase.strip()}")
        if len(facts) == 1:
            return next(iter(facts))

    # Variable windows for the closed sets.
    m = re.fullmatch(r"(?:number of earlier )?failed logins? of (?:this )?same customer(?: whose login success was false)? in (?:the\s+)?(\d+) minutes before this event", p)
    if m and int(m.group(1)) in _WINDOW_FACTS["f.failed_logins_{N}m"]:
        return f"f.failed_logins_{m.group(1)}m"
    has_all_outgoing_kinds = all(x in p for x in ("transfer", "mfs cash-out", "card payment", "bill payment"))
    m = re.fullmatch(r"number of (?:earlier )?outgoing payments.*?in (?:the\s+)?(\d+) minutes before this event", p) if has_all_outgoing_kinds and "same account" in p else None
    if m and int(m.group(1)) in _WINDOW_FACTS["f.out_count_{N}m"]:
        return f"f.out_count_{m.group(1)}m"
    m = re.fullmatch(r"sum of amounts.*?in (?:the\s+)?(\d+) minutes before this event", p) if has_all_outgoing_kinds and "same account" in p else None
    if m and int(m.group(1)) in _WINDOW_FACTS["f.out_sum_{N}m"]:
        return f"f.out_sum_{m.group(1)}m"

    raise RuleCompilationError(f"ambiguous or unsupported fact phrase: {phrase.strip()}")


def _phrase_present(text: str, phrase: str) -> bool:
    return re.search(r"(?<![\w])" + re.escape(phrase) + r"(?![\w])", text) is not None


def _parse_scalar(raw: str) -> Any:
    raw = raw.strip().rstrip(".,; ")
    if raw.startswith('"'):
        if len(raw) < 2 or not raw.endswith('"'):
            raise RuleCompilationError("unclosed quoted string")
        return raw[1:-1]
    if raw in ("true", "false"):
        return raw == "true"
    if raw == "null":
        return None
    string_match = re.fullmatch(r'the string\s+(".*")', raw, re.I | re.S)
    if string_match:
        return _parse_scalar(string_match.group(1))
    m = re.fullmatch(r"(?:the number\s+)?(-?\d+)(?:\s+(?:taka|minutes?|days?))?", raw, re.I)
    if m:
        return int(m.group(1))
    raise RuleCompilationError("value must be a digit number, Boolean, null, or exact quoted string")


def _parse_value_list(raw: str, strings_only: bool = False, enum_fact: str | None = None) -> list[Any]:
    # Parse enum list items independently so source order and duplicates survive.
    if enum_fact in _ENUMS:
        parts = _split_list(raw)
        vals: list[str] = []
        for part in parts:
            normalized = part.strip().lower().rstrip(".,; ")
            matches = [value for phrase, value in _ENUMS[enum_fact]
                       if normalized == phrase.lower()]
            if len(set(matches)) != 1:
                raise RuleCompilationError("enum list contains an unsupported or ambiguous item")
            vals.append(matches[0])
        return vals
    quoted = _quoted_strings(raw)
    if quoted:
        tokens: list[Any] = quoted
    else:
        parts = _split_list(raw)
        try:
            tokens = [_parse_scalar(p) for p in parts]
        except RuleCompilationError as exc:
            raise RuleCompilationError("list values must be explicitly and unambiguously typed") from exc
    if strings_only and any(not isinstance(v, str) for v in tokens):
        raise RuleCompilationError("contains_any accepts strings only")
    return tokens


def _quoted_strings(raw: str) -> list[str]:
    values = re.findall(r'"([^"\\]*(?:\\.[^"\\]*)*)"', raw)
    if not values:
        return []
    # Reject any unquoted non-separator material between tokens.
    residue = re.sub(r'"[^"\\]*(?:\\.[^"\\]*)*"', "", raw)
    residue = re.sub(r"(?i)\b(?:and|or|these|one of|none of)\b|[, :]", "", residue)
    if residue.strip():
        raise RuleCompilationError("unexpected text in value list")
    return values


__all__ = ["RuleCompilationError", "compile_rule", "compile_rules", "OPAQUE_MISSING_PREFIX"]
