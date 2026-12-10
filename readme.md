# Night Watch Backend (BYTE CITY AI Hackathon)

Real-time fraud detection backend and ledger system for the **BYTE CITY AI Hackathon (RUET CSE FEST 2K27)**. 

This service acts as the central bank engine for the simulated "Night Watch" environment. It processes thousands of concurrent events, maintains isolated session ledgers, handles out-of-order event delivery, and evaluates complex natural language fraud rules in real-time.

## 🏗️ Architecture Overview

The system is highly modular and split into three main components:

1. **Core Backend (`app/`)**: FastAPI server handling HTTP endpoints, sequence buffering, out-of-order gap timeouts, duplicate caching, and the ledger (balances, holds, freezes).
2. **Rule Engine (`app/engine/`)**: A deterministic evaluator that calculates 49+ historical features (e.g., "failed logins in the last 45 mins") and evaluates compiled JSON logic trees.
3. **Rule Compiler (`night_watch/`)**: A natural language parser that translates the Hackathon's controlled English rule texts (e.g., *"If the customer's SIM was swapped 60 minutes ago..."*) into strict JSON logic.

### Directory Structure
```text
night-watch-backend/
├── app/                  # FastAPI application
│   ├── main.py           # Entry point, HTTP endpoints, sequencing & locking
│   ├── core/             # Config and custom exceptions
│   ├── engine/           # Facts, features, and rule evaluator
│   └── integration/      # Interfaces and decision engine adapter
├── night_watch/          # Member 1's Natural Language Compiler
│   ├── rule_compiler.py  # Parses English text to JSON logic
│   └── facts.py          # Compiler-specific fact definitions
├── tests/                # Pytest suite (110+ tests)
├── compiler.py           # Bridge between the ruleset and the compiler
├── Night_Watch_Night_0.json # Official practice fixture
├── test_night0.py        # Integration test script for Night 0
├── requirements.txt      # Python dependencies
└── pytest.ini            # Pytest configuration