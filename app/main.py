import os
import asyncio
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from dataclasses import dataclass, field
from typing import Dict, Any

from app.core.config import Settings
from app.integration.decision_service import build_decision_engine, DecisionEngine
from app.integration.interfaces import DecisionContext

@dataclass
class Account:
    balance: int
    frozen: bool = False

@dataclass
class SessionState:
    current_seq: int = 0
    accounts: Dict[str, Account] = field(default_factory=dict)
    processed_events: Dict[int, dict] = field(default_factory=dict)
    buffer: Dict[int, dict] = field(default_factory=dict)
    history: list = field(default_factory=list)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    gap_timeout_ms: int = 1500
    wait_events: Dict[int, asyncio.Event] = field(default_factory=dict)
    current_rules: Any = None

def create_app(settings: Settings = None, compiler=None):
    if settings is None:
        settings = Settings.from_env()
    
    app = FastAPI()
    SESSIONS: Dict[str, SessionState] = {}
    engine = build_decision_engine(settings.decision_engine)

    # Load the compiler dynamically if configured
       # Load the compiler dynamically if configured
    compile_func = None
    if compiler:
        # Prioritize the compiler explicitly passed in (used by tests)
        compile_func = compiler.compile_ruleset
    elif settings.rule_compiler:
        # Fallback to the environment variable (used by production)
        from importlib import import_module
        mod_name, func_name = settings.rule_compiler.split(":")
        compile_func = getattr(import_module(mod_name), func_name)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.post("/decide")
    async def decide(request: Request):
        try:
            event = await request.json()
            session_id = event.get("session_id")
            seq = event.get("seq")
            event_type = event.get("type")

            if event_type == "SESSION_START":
                state = SessionState()
                state.gap_timeout_ms = event.get("config", {}).get("gap_timeout_ms", 1500)
                for acc in event["config"]["accounts"]:
                    state.accounts[acc["account_id"]] = Account(balance=acc["balance"])
                
                if compile_func:
                    try:
                        state.current_rules = compile_func(event["config"].get("rules", {}))
                    except Exception:
                        return JSONResponse(status_code=422, content={"error": "COMPILATION_FAILED"})

                ack = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
                state.processed_events[seq] = ack
                state.current_seq = seq
                state.history.append(event)
                SESSIONS[session_id] = state
                return JSONResponse(content=ack)

            if session_id not in SESSIONS:
                return JSONResponse(status_code=400, content={"error": "UNKNOWN_SESSION"})

            state = SESSIONS[session_id]

            async with state.lock:
                if seq in state.processed_events:
                    return JSONResponse(content=state.processed_events[seq])

                if seq > state.current_seq + 1:
                    state.buffer[seq] = event
                    if seq not in state.wait_events:
                        state.wait_events[seq] = asyncio.Event()

                if seq == state.current_seq + 1:
                    response = await execute_business_logic(event, state, engine, compile_func)
                    state.processed_events[seq] = response
                    state.current_seq = seq
                    state.history.append(event)
                    
                    if seq in state.wait_events:
                        state.wait_events[seq].set()
                        del state.wait_events[seq]
                    
                    await flush_buffer(state, engine, compile_func)
                    return JSONResponse(content=response)

            wait_event = state.wait_events.get(seq)
            if wait_event:
                try:
                    await asyncio.wait_for(wait_event.wait(), timeout=state.gap_timeout_ms / 1000.0)
                    return JSONResponse(content=state.processed_events[seq])
                except asyncio.TimeoutError:
                    async with state.lock:
                        if seq in state.buffer:
                            response = await execute_business_logic(event, state, engine, compile_func)
                            state.processed_events[seq] = response
                            state.current_seq = seq
                            state.history.append(event)
                            del state.buffer[seq]
                            del state.wait_events[seq]
                            await flush_buffer(state, engine, compile_func)
                            return JSONResponse(content=response)

            if seq <= state.current_seq:
                return JSONResponse(content={"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []})

            return JSONResponse(status_code=400, content={"error": "UNKNOWN_STATE"})
        except Exception as e:
            print(f"Error: {e}")
            return JSONResponse(status_code=400, content={"error": "MALFORMED_JSON"})

    return app

async def flush_buffer(state: SessionState, engine, compile_func):
    while state.current_seq + 1 in state.buffer:
        next_seq = state.current_seq + 1
        event = state.buffer.pop(next_seq)
        response = await execute_business_logic(event, state, engine, compile_func)
        state.processed_events[next_seq] = response
        state.current_seq = next_seq
        state.history.append(event)
        
        if next_seq in state.wait_events:
            state.wait_events[next_seq].set()
            del state.wait_events[next_seq]

async def execute_business_logic(event: dict, state: SessionState, engine: DecisionEngine, compile_func) -> dict:
    event_type = event["type"]
    
    if event_type == "RULES_UPDATE":
        if compile_func:
            try:
                state.current_rules = compile_func(event.get("rules", {}))
            except Exception:
                return {"error": "COMPILATION_FAILED"}
        return {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}

    response = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}

    if event_type in ["TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"]:
        acc_id = event["account_id"]
        amount = event["amount"]
        account = state.accounts.get(acc_id)
        
        if account and not account.frozen and account.balance >= amount:
            ctx = DecisionContext(
                available_balance=account.balance,
                history=state.history,
                confirmed_fraudsters=frozenset(),
                beneficiary_events=[e for e in state.history if e["type"] == "BENEFICIARY_ADD"],
                account_customer_ids={k: k for k in state.accounts.keys()}
            )
            
            res = engine.evaluate(event, state.current_rules, ctx)
            
            account.balance -= amount
            
            response = {
                "decision": res.decision,
                "reason_codes": res.reason_codes,
                "matched_rules": res.matched_rules,
                "actions": [{"action": "FREEZE_ACCOUNT"}] if res.freeze else [],
                "facts": res.facts,
                "balance_after": account.balance
            }
            
            if res.freeze:
                account.frozen = True
        else:
            response = {"decision": "BLOCK", "reason_codes": ["INSUFFICIENT_FUNDS"], "matched_rules": [], "actions": []}

    elif event_type in ["SALARY_CREDIT", "REMITTANCE_IN"]:
        account = state.accounts.get(event["account_id"])
        if account:
            account.balance += event["amount"]
            response["balance_after"] = account.balance

    elif event_type == "ANALYST_VERDICT":
        ref_seq = event["ref_seq"]
        verdict = event["verdict"]
        original = state.processed_events.get(ref_seq)
        if verdict == "FRAUD" and original and "balance_after" in original:
            acc_id = state.history[ref_seq - 1].get("account_id")
            if acc_id in state.accounts:
                state.accounts[acc_id].frozen = True

    return response

app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)