from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import uvicorn
import asyncio
from dataclasses import dataclass, field
from typing import Dict

app = FastAPI()

# ==========================================
# 1. MODELS & STATE
# ==========================================

@dataclass
class Account:
    balance: int
    frozen: bool = False

@dataclass
class SessionState:
    current_seq: int = 0
    accounts: Dict[str, Account] = field(default_factory=dict)
    processed_events: Dict[int, dict] = field(default_factory=dict) # seq -> response
    buffer: Dict[int, dict] = field(default_factory=dict)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    gap_timeout_ms: int = 1500
    
    # To handle concurrent out-of-order requests waiting for their turn
    wait_events: Dict[int, asyncio.Event] = field(default_factory=dict)

# Global registry for isolated sessions
SESSIONS: Dict[str, SessionState] = {}

# ==========================================
# 2. API ENDPOINTS
# ==========================================

@app.get("/health")
async def health():
    return {"status": "ok"}

@app.post("/decide")
async def decide(request: Request):
    try:
        event = await request.json()
        response = await process_event(event)
        return JSONResponse(content=response, status_code=200)
    except Exception as e:
        print(f"Error processing event: {e}")
        return JSONResponse(content={"error": "Internal processing error"}, status_code=400)

# ==========================================
# 3. EVENT SEQUENCING & BUFFERING
# ==========================================

async def process_event(event: dict) -> dict:
    session_id = event["session_id"]
    seq = event["seq"]
    event_type = event["type"]

    # --- SESSION START ---
    if event_type == "SESSION_START":
        state = SessionState()
        state.gap_timeout_ms = event.get("config", {}).get("gap_timeout_ms", 1500)
        
        # Initialize balances
        for acc in event["config"]["accounts"]:
            state.accounts[acc["account_id"]] = Account(balance=acc["balance"])
        
        # Base ACK response
        ack_response = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
        state.processed_events[seq] = ack_response
        state.current_seq = seq
        SESSIONS[session_id] = state
        return ack_response

    if session_id not in SESSIONS:
        return {"error": "Session not initialized"}

    state = SESSIONS[session_id]

    async with state.lock:
        # 1. Duplicate Check (Return exact same response)
        if seq in state.processed_events:
            return state.processed_events[seq]

        # 2. Out-of-order handling: Buffer the event
        if seq > state.current_seq + 1:
            state.buffer[seq] = event
            if seq not in state.wait_events:
                state.wait_events[seq] = asyncio.Event()
        
        # 3. Process if it's our turn
        if seq == state.current_seq + 1:
            response = await execute_business_logic(event, state)
            state.processed_events[seq] = response
            state.current_seq = seq
            
            if seq in state.wait_events:
                state.wait_events[seq].set()
                del state.wait_events[seq]
            
            await flush_buffer(state)
            return response

    # 4. Wait for turn (if we buffered it)
    wait_event = state.wait_events.get(seq)
    if wait_event:
        try:
            await asyncio.wait_for(wait_event.wait(), timeout=state.gap_timeout_ms / 1000.0)
            return state.processed_events[seq]
        except asyncio.TimeoutError:
            # Gap timeout expired! The previous event is lost. Force-process.
            async with state.lock:
                if seq in state.buffer:
                    response = await execute_business_logic(event, state)
                    state.processed_events[seq] = response
                    state.current_seq = seq
                    del state.buffer[seq]
                    del state.wait_events[seq]
                    await flush_buffer(state)
                    return response

    return {"error": "Unknown state"}

async def flush_buffer(state: SessionState):
    """Processes any buffered events that are now in sequence."""
    while state.current_seq + 1 in state.buffer:
        next_seq = state.current_seq + 1
        event = state.buffer.pop(next_seq)
        
        response = await execute_business_logic(event, state)
        state.processed_events[next_seq] = response
        state.current_seq = next_seq
        
        if next_seq in state.wait_events:
            state.wait_events[next_seq].set()
            del state.wait_events[next_seq]

# ==========================================
# 4. BUSINESS LOGIC & LEDGER
# ==========================================

async def execute_business_logic(event: dict, state: SessionState) -> dict:
    event_type = event["type"]
    
    # Default base response format (Required by Section 8)
    response = {
        "decision": "ACK",
        "reason_codes": ["NONE"],
        "matched_rules": [],
        "actions": []
    }

    # ---------------------------------------------------------
    # 🔌 INTEGRATION POINT FOR TEAMMATES (MEMBER 1 & 2)
    # Here is where you will eventually call the Rule Engine to evaluate `event`.
    # decision = evaluate_rules(event, state)
    # if decision == "BLOCK": return {...}
    # ---------------------------------------------------------

    # --- MONEY OUT (TRANSFERS, CASHOUTS, BILLS) ---
    if event_type in ["TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"]:
        acc_id = event["account_id"]
        amount = event["amount"]
        
        if acc_id in state.accounts:
            account = state.accounts[acc_id]
            
            # Rule check: Frozen accounts cannot send money
            if account.frozen:
                return {"decision": "BLOCK", "reason_codes": ["ACCOUNT_FROZEN"], "matched_rules": [], "actions": []}
            
            # Rule check: Sufficient funds
            if account.balance >= amount:
                account.balance -= amount
                response["decision"] = "APPROVE"
                response["balance_after"] = account.balance
            else:
                return {"decision": "BLOCK", "reason_codes": ["INSUFFICIENT_FUNDS"], "matched_rules": [], "actions": []}

    # --- MONEY IN (SALARIES, REMITTANCES) ---
    elif event_type in ["SALARY_CREDIT", "REMITTANCE_IN"]:
        acc_id = event["account_id"]
        amount = event["amount"]
        if acc_id in state.accounts:
            state.accounts[acc_id].balance += amount
            response["decision"] = "APPROVE"
            response["balance_after"] = state.accounts[acc_id].balance

    # --- ANALYST VERDICTS ---
    elif event_type == "ANALYST_VERDICT":
        ref_seq = event["ref_seq"]
        verdict = event["verdict"]
        original_event = state.processed_events.get(ref_seq)
        
        # If the analyst says it's fraud, reverse the money and freeze the account
        if verdict == "FRAUD" and original_event:
            acc_id = original_event.get("account_id")
            amount = original_event.get("amount", 0)
            if acc_id and acc_id in state.accounts:
                state.accounts[acc_id].balance += amount # Revert transaction
                state.accounts[acc_id].frozen = True   # Freeze account
                
    return response

# ==========================================
# 5. RUN SERVER
# ==========================================
if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, workers=1)