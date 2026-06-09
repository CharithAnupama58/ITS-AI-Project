# 🍃 LeafIQ Enterprise

**AI-powered bought-leaf management analytics platform**

A production-grade internal tool for Sri Lankan tea factories — lets staff query the MySQL bought-leaf database in plain English via a ChatGPT-style interface, with full agent workflow tracing and business dashboards.

---

## Stack

| Layer | Technology |
|-------|-----------|
| UI | Streamlit 1.35 |
| API | FastAPI + Uvicorn |
| Orchestration | LangGraph 0.1 |
| LLM | Groq · `llama-3.1-8b-instant` (free tier) |
| Database | MySQL 8.x |
| Auth | JWT (python-jose) |

---

## Project structure

```
leafiq/
├── Frontend/
│   ├── app.py                  # Entry point
│   ├── pages/
│   │   ├── chat.py             # Chat Assistant
│   │   ├── db.py               # DB Explorer
│   │   ├── schema.py           # Schema Visualiser
│   │   ├── analytics.py        # Analytics Dashboard
│   │   ├── history.py          # Query History
│   │   ├── agents.py           # Agent Monitor
│   │   ├── audit.py            # Audit Logs
│   │   └── settings.py         # Settings
│   ├── components/
│   │   └── common.py           # Shared UI components
│   ├── services/
│   │   └── api_client.py       # HTTP client for FastAPI
│   └── state/
│       └── session.py          # st.session_state management
│
├── Backend/
│   ├── api/
│   │   └── main.py             # FastAPI app + all endpoints
│   ├── agents/
│   │   └── agents.py           # 5 LangChain-Groq agents
│   ├── workflow/
│   │   └── graph.py            # LangGraph state machine
│   ├── db/
│   │   └── connection.py       # MySQL pool + schema introspection
│   └── core/
│       └── config.py           # Settings from .env
│
├── tests/
│   └── integration/
│       └── test_workflow.py    # Pytest suite (mocked DB + LLM)
│
├── requirements.txt
├── .env.example
└── start.sh
```

---

## Quick start

### 1. Prerequisites

- Python 3.11+
- MySQL 8.x running with the bought-leaf database imported
- Groq API key (free at https://console.groq.com)

### 2. Configure

```bash
cp .env.example .env
# Edit .env:
#   DB_HOST, DB_NAME, DB_USER, DB_PASSWORD
#   GROQ_API_KEY
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Start

```bash
# Both services at once:
bash start.sh

# Or separately:
uvicorn Backend.api.main:app --reload --port 8000
streamlit run Frontend/app.py --server.port 8501
```

### 5. Login

| Username | Password | Role |
|----------|----------|------|
| admin | admin123 | Admin |
| analyst | analyst123 | Analyst |

Open http://localhost:8501

---

## Agent pipeline

```
User question
     │
     ▼
Intent Agent        → classifies query type, extracts entities
     │
     ▼
Schema Agent        → identifies MySQL tables + join hints from schema
     │
     ▼
SQL Agent           → generates safe SELECT query (Groq llama-3.1-8b-instant)
     │
     ▼
Validator Agent     → checks safety (no writes, has LIMIT, syntactically OK)
     │
     ▼
MySQL Execution     → runs query, returns rows
     │
     ▼
Response Agent      → writes business-friendly answer with insights
```

---

## Key domain tables

| Table | Purpose |
|-------|---------|
| `supplier` | Tea leaf suppliers (farmers) — 65 columns |
| `greenleafsupply` | Daily leaf deliveries with weight, date, leaftype |
| `route` | Collection routes |
| `agent` | Field agents / collectors |
| `processinfo` | Monthly payment run records |
| `processsettings` | Payment calculation settings |
| `isues` | Deductions (loans, advances) against suppliers |
| `paymentaddition` | Additions to supplier payments |
| `payordersavingdeduction` | Savings deductions |
| `weighttypededuction` | Weight deduction types (bag, moisture, etc.) |
| `leaftype` | Leaf grades (normal, A, B) |

---

## Running tests

```bash
pytest tests/ -v
```

Tests mock both MySQL and Groq so they run without credentials.

---

## Example queries

- "Which suppliers delivered the highest leaf volume this month?"
- "Show leaf collection trends by route for the past 3 months"
- "What is the total net weight received per leaf type today?"
- "List all active agents and their assigned routes"
- "Which suppliers have outstanding deductions above LKR 10,000?"
- "Show the average kg per delivery by route for Q2"

---

## Notes on Groq free tier

`llama-3.1-8b-instant` has rate limits on the free tier (~30 requests/min, 6000 tokens/min).
Each chat question triggers up to 5 agent calls. For heavy usage, upgrade to a paid plan
or add request throttling in `Backend/workflow/graph.py`.
