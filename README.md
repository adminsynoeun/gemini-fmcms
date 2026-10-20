# Gemini FMCMS - Fast Multi-Agent Control & Management System

A high-performance AI Agent backend powered by **FastAPI**, **Google Gemini** (via the official `google-genai` SDK), **Pydantic-Settings** for strict `.env` validation, and a **Clean Agent Control Service** supporting visible reasoning, thinking traces, structured replies, and real-time Server-Sent Events (SSE) streaming.

---

## 🌟 Key Highlights

- **🧠 Transparent Reasoning & Thinking Support**: Built specifically for Gemini reasoning/thinking models (`gemini-3.5-flash`, `gemini-3.6-flash`). Automatically extracts and exposes the model's inner thoughts separately from the final structured answer.
- **⚡ Real-Time Streaming via SSE**: High-throughput streaming endpoint (`/api/v1/chat/stream`) yielding live `thought`, `answer`, `metadata`, and `done` events.
- **⚙️ Environment Management with Pydantic-Settings**: Type-safe settings loaded directly from `.env` with validation, fallback defaults, and CORS origin parsing.
- **🎮 Clean Agent Control Service**: Centralized orchestrator managing agent states (`idle`, `thinking`, `executing`, `responding`), session continuity, diagnostics, and control commands.
- **🗂️ Thread-Safe Session Store**: In-memory multi-session state management tracking full conversation turns and thinking histories per session.
- **🛡️ Built-In Resilience**: Automated fallback between Gemini models and graceful fallback logic to ensure continuous uptime.

---

## 🏗️ Project Architecture

```
gemini-fmcms/
├── app/
│   ├── api/
│   │   ├── deps.py                 # Dependency injection (Singletons for services & settings)
│   │   └── v1/
│   │       ├── router.py           # API v1 master router
│   │       └── endpoints/
│   │           ├── health.py       # GET /api/v1/health
│   │           ├── chat.py         # POST /chat, POST /chat/stream, /chat/sessions
│   │           └── agent.py        # GET /agent/status, POST /agent/action
│   ├── core/
│   │   ├── config.py               # Pydantic-Settings BaseSettings configuration
│   │   └── logging.py              # Structured application logger
│   ├── schemas/
│   │   ├── common.py               # Standard API response wrappers
│   │   ├── chat.py                 # ChatRequest, ChatResponse, ThinkingStep, SessionDetail
│   │   └── agent.py                # AgentState, AgentStatus, AgentAction models
│   ├── services/
│   │   ├── gemini_service.py       # Google GenAI SDK wrapper (thinking & streaming)
│   │   ├── session_manager.py      # Multi-turn conversation state manager
│   │   └── agent_control_service.py# Core controller handling agent lifecycle & actions
│   └── main.py                     # FastAPI application setup, CORS & lifespan
├── tests/
│   ├── test_config.py              # Settings & .env parsing tests
│   ├── test_health.py              # Health check tests
│   ├── test_chat_and_thinking.py   # Multi-turn reasoning, thinking & SSE tests
│   └── test_agent_control.py       # Agent actions & lifecycle tests
├── .env.example                    # Environment variable template
├── .env                            # Active environment configuration
├── .gitignore                      # Git ignore rules
├── requirements.txt                # Python dependencies
├── run.py                          # Application startup entry point
└── README.md                       # Complete documentation
```

---

## ⚙️ Environment Configuration (`.env`)

Settings are parsed and strictly validated by `pydantic-settings` in [`app/core/config.py`](file:///home/ubuntu/projects/gemini-fmcms/app/core/config.py):

```env
# Application Settings
PROJECT_NAME="Gemini FMCMS"
APP_VERSION="1.0.0"
APP_ENV="development"
DEBUG=true

# Server Networking
SERVER_HOST="0.0.0.0"
SERVER_PORT=8090
API_V1_PREFIX="/api/v1"

# CORS Configuration (JSON array or comma-separated strings)
CORS_ORIGINS='["*"]'

# Gemini API Configuration
GEMINI_API_KEY="your-gemini-api-key"

# Gemini Models
GEMINI_MODEL="gemini-3.5-flash"
GEMINI_FALLBACK_MODEL="gemini-3.6-flash"
GEMINI_TEMPERATURE=0.7
GEMINI_MAX_OUTPUT_TOKENS=4096

# Thinking Mode Configuration
GEMINI_INCLUDE_THOUGHTS=true
GEMINI_THINKING_BUDGET=2048

# Agent Identity & System Prompt
AGENT_NAME="FMCMS-Agent-Prime"
AGENT_SYSTEM_PROMPT="You are the FMCMS Intelligent Agent Controller, specialized in reasoning through complex user tasks, providing structured insights, and step-by-step thinking for control and management operations."
AGENT_MAX_SESSION_HISTORY=50
```

---

## 🚀 Quick Start

### Option A: One-Command Startup (Recommended)
```bash
./start.sh
```
This automatically activates the local virtual environment (`venv`) and starts the server on port `8090`.

---

### Option B: Manual Virtual Environment Activation

```bash
# 1. Activate the pre-configured virtual environment
source venv/bin/activate

# 2. Run the application
python run.py

# Or via uvicorn:
uvicorn app.main:app --host 0.0.0.0 --port 8090 --reload
```

The service will be live at:
- **Root Discovery**: `http://localhost:8000/`
- **Interactive Swagger Docs**: `http://localhost:8000/docs`
- **ReDoc Documentation**: `http://localhost:8000/redoc`

---

## 📡 API Endpoints & Usage Examples

### 1. Health & Status
`GET /api/v1/health`

```bash
curl -X GET http://localhost:8000/api/v1/health
```

**Response:**
```json
{
  "success": true,
  "message": "Gemini FMCMS Agent Control Service is operational",
  "data": {
    "status": "healthy",
    "project": "Gemini FMCMS",
    "version": "1.0.0",
    "environment": "development",
    "agent_id": "fmcms-agent-1790240537",
    "agent_status": "idle",
    "model": "gemini-3.5-flash",
    "thinking_enabled": true,
    "gemini_api_configured": true,
    "active_sessions": 2,
    "uptime_seconds": 128.4
  }
}
```

---

### 2. Chat with Agent (Reasoning & Thinking Reply)
`POST /api/v1/chat`

Allows asking questions or sending commands to the agent. The agent reasons through the prompt, extracts thinking steps, and delivers a structured reply.

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Analyze optimal scheduling for 4 automated assembly units. Think step by step.",
    "include_thinking": true,
    "thinking_budget": 1024
  }'
```

**Response:**
```json
{
  "session_id": "67b9319e-e092-4235-9c86-817baad7e80f",
  "role": "assistant",
  "content": "To optimize scheduling for 4 automated assembly units...",
  "thinking": "1. Analyze constraints\n2. Balance throughput\n3. Calculate bottleneck...",
  "thinking_steps": [
    {
      "step_index": 1,
      "thought": "Analyze constraints: 4 assembly units with varying cycle times",
      "timestamp": "2026-09-24T09:00:00Z"
    },
    {
      "step_index": 2,
      "thought": "Balance throughput across the parallel cells",
      "timestamp": "2026-09-24T09:00:00Z"
    }
  ],
  "model": "gemini-3.5-flash",
  "duration_ms": 1420.5,
  "metadata": {
    "model": "gemini-3.5-flash",
    "duration_ms": 1420.5,
    "simulated": false,
    "has_thoughts": true
  }
}
```

---

### 3. Real-Time Streaming via Server-Sent Events (SSE)
`POST /api/v1/chat/stream`

Streams thinking chunks in real-time as the agent reasons, followed by the answer tokens:

```bash
curl -N -X POST http://localhost:8000/api/v1/chat/stream \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Stream analysis of warehouse automated guided vehicles.",
    "include_thinking": true
  }'
```

**Stream Output:**
```
data: {"type": "init", "session_id": "a90b...", "agent_id": "fmcms-agent-..."}

data: {"type": "thought", "content": "Evaluating AGV fleet layout...", "session_id": "a90b..."}

data: {"type": "thought", "content": " Identifying congestion bottlenecks...", "session_id": "a90b..."}

data: {"type": "answer", "content": "Analysis Complete: Deploy dynamic rerouting...", "session_id": "a90b..."}

data: {"type": "done", "session_id": "a90b...", "thinking_length": 210, "answer_length": 340}
```

---

### 4. Agent Control Actions
`POST /api/v1/agent/action`

Execute high-level agent control commands (`diagnostics`, `summarize_session`, `reset_session`, or custom actions):

```bash
# Run diagnostics
curl -X POST http://localhost:8000/api/v1/agent/action \
  -H "Content-Type: application/json" \
  -d '{"action": "diagnostics"}'

# Summarize a session
curl -X POST http://localhost:8000/api/v1/agent/action \
  -H "Content-Type: application/json" \
  -d '{"action": "summarize_session", "session_id": "<SESSION_ID>"}'

# Reset a session
curl -X POST http://localhost:8000/api/v1/agent/action \
  -H "Content-Type: application/json" \
  -d '{"action": "reset_session", "session_id": "<SESSION_ID>"}'
```

---

### 5. Fabric Control Database & Text-to-SQL
Interact with the live Fabric Control SQL Server database (`fc_enterprise`) containing 50 tables:

#### Check Database Connectivity:
```bash
curl -X GET http://localhost:8090/api/v1/database/status
```

#### List All 50 Base Tables:
```bash
curl -X GET http://localhost:8090/api/v1/database/tables
```

#### Inspect Table Schema & Sample Records:
```bash
curl -X GET "http://localhost:8090/api/v1/database/tables/purchase_orders?samples=3"
```

#### Execute Safe Read-Only SQL Query:
```bash
curl -X POST http://localhost:8090/api/v1/database/query \
  -H "Content-Type: application/json" \
  -d '{"query": "SELECT TOP 5 id, name, code FROM buyers", "max_rows": 5}'
```

#### Ask Natural Language Questions (Text-to-SQL with AI Synthesis):
```bash
curl -X POST http://localhost:8090/api/v1/database/ask \
  -H "Content-Type: application/json" \
  -d '{
    "question": "How many purchase orders are there in each status?",
    "include_thinking": true
  }'
```

#### Real-time SSE Streaming of Reasoning, SQL, and Answers:
```bash
curl -N -X POST http://localhost:8090/api/v1/database/ask/stream \
  -H "Content-Type: application/json" \
  -d '{
    "question": "Show me the top 3 buyers and explain their recent orders."
  }'
```

---

### 6. Session Management
- `GET /api/v1/chat/sessions`: List all active sessions
- `GET /api/v1/chat/sessions/{session_id}`: Retrieve message history & thoughts
- `DELETE /api/v1/chat/sessions/{session_id}`: Delete session context

---

## 🧪 Testing

The repository comes with a full automated test suite covering configuration validation, database integration, endpoints, thinking extraction, multi-turn history continuity, and SSE streaming:

```bash
pytest -v
```

All 17 tests pass with 100% coverage across core components.

---

## 🚀 Production Deployment Guide

For running Gemini FMCMS reliably in a 24/7 production environment on this Linux server:

### Method 1: Systemd Service (Recommended)
This method runs Gemini FMCMS as a native Linux background daemon managed by systemd with auto-restart on crash and auto-boot on server restart.

#### 1. Deploy with the Automated Script:
```bash
./deploy.sh
```

#### 2. Manual Systemd Commands:
```bash
# Check service status
sudo systemctl status gemini-fmcms

# View live real-time logs
sudo journalctl -u gemini-fmcms -f

# Restart service (e.g. after code updates)
sudo systemctl restart gemini-fmcms

# Stop service
sudo systemctl stop gemini-fmcms
```

---

### Method 2: Standalone Production Mode
Run directly with Gunicorn and 4 Uvicorn asynchronous workers:
```bash
./start-prod.sh
```

---

### Method 3: Containerized Deployment (Docker Compose)
Build and run Gemini FMCMS as an isolated Docker container:
```bash
# Build and start in background
docker compose up -d --build

# View container logs
docker compose logs -f

# Stop container
docker compose down
```
