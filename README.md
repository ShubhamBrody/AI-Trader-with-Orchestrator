# AI Trader with Orchestrator

Autonomous AI trading system for Indian stock markets (NSE) via **Upstox** broker. Multi-agent architecture with live candle analysis, risk management, and a real-time web dashboard.

## Architecture

```
┌─────────────┐    ┌──────────────┐    ┌─────────────────┐    ┌───────────────┐
│   Scout      │───▶│ Market       │───▶│  Risk Manager   │───▶│ Trade         │
│   Agent      │    │ Analyst      │    │  (Validation)   │    │ Executor      │
│ (Stock Pick) │    │ (Signals)    │    │                 │    │ (Orders)      │
└─────────────┘    └──────────────┘    └─────────────────┘    └───────────────┘
       │                  │                    │                      │
       └──────────────────┴────────────────────┴──────────────────────┘
                              Redis Event Bus
                                    │
                              ┌─────┴─────┐
                              │ Dashboard  │
                              │ (Next.js)  │
                              └───────────┘
```

### Agents

| Agent | Purpose | LLM |
|-------|---------|-----|
| **Scout** | Pre-market stock screening (NIFTY50/BANKNIFTY universe) | GitHub Models (GPT-4o-mini) |
| **Market Analyst** | Real-time candle analysis, pattern detection, signal generation | Ollama (local, qwen3:8b) |
| **Risk Manager** | 9-point trade validation, position sizing, experience-based confidence | Programmatic |
| **Trade Executor** | Order placement, SL/TP management, trailing stops, EOD squareoff | Programmatic |

## Quick Start

### Prerequisites
- Python 3.11+
- Node.js 20+
- Redis
- Ollama (with `qwen3:8b` model)
- Upstox developer account

### 1. Clone & Setup

```bash
# Copy env file and fill in your keys
cp .env.example .env

# Backend
cd backend
pip install -r requirements.txt

# Frontend
cd ../frontend
npm install
```

### 2. Configure

Edit `backend/config.yaml` — set your capital, risk limits, and trading mode (`sandbox` or `live`).

Edit `.env` — add your Upstox API key/secret and GitHub token.

### 3. Pull Ollama Model

```bash
ollama pull qwen3:8b
```

### 4. Start Services

```bash
# Terminal 1: Redis
redis-server

# Terminal 2: Backend
cd backend
uvicorn backend.main:app --reload

# Terminal 3: Frontend
cd frontend
npm run dev
```

Or with Docker:
```bash
docker compose up -d
```

### 5. Authenticate with Upstox

1. Open `http://localhost:3000`
2. Click "Login with Upstox" or navigate to `/api/auth/login-url`
3. Complete OAuth2 flow
4. Token is cached for the trading day

## Dashboard

Access at `http://localhost:3000`:

- **Status Bar** — Capital, P&L, charges, market status
- **Stock Cards** — Today's AI-picked stocks with scores
- **Agent Monitor** — Real-time agent status (IDLE/RUNNING/ERROR)
- **Positions Table** — Live open positions with P&L
- **P&L Chart** — 30-day performance histogram
- **Trade Log** — All trades with entry/exit/confidence
- **Emergency STOP** — Instantly close all positions and halt trading

## Safety

- **Sandbox mode** available for paper trading
- **Daily loss limit** halts trading automatically
- **Consecutive loss cooldown** pauses after streaks
- **Charge-aware** P&L always accounts for brokerage + STT + GST
- **Emergency stop** button on dashboard
- **15:15 auto-squareoff** for all intraday positions

## Project Structure

```
├── backend/
│   ├── agents/          # 4 trading agents + base class
│   ├── analysis/        # Indicators, patterns, signals, screener
│   ├── api/routes/      # FastAPI REST endpoints
│   ├── core/            # Config, events, orchestrator
│   ├── db/              # SQLite models & trade log
│   ├── llm/             # Ollama + GitHub Models clients
│   ├── upstox/          # Upstox SDK wrappers
│   └── main.py          # FastAPI entry point
├── frontend/
│   └── src/
│       ├── app/         # Next.js pages
│       ├── components/  # React dashboard components
│       └── hooks/       # WebSocket hook
├── docker-compose.yml
├── .env.example
└── README.md
```

## ⚠️ Disclaimer

This system trades with **real money**. Use at your own risk. Always start in sandbox mode. The authors are not responsible for any financial losses.
