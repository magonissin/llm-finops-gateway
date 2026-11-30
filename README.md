<div align="center">

<img src="assets/banner.svg" alt="LLM FinOps Gateway" width="800"/>

<br/>
<br/>

<img src="assets/demo.svg" alt="FinOps Terminal Demo" width="800"/>

</div>

> **v2.1 — Zero-Model Edition** · No PyTorch · No sentence-transformers · Instant startup · Port `8780`
>
> Pure Python N-gram semantic engine — 2.5 GB lighter, deploys anywhere with just 4 pip packages.

---

## ⚡ The Problem It Solves

Multi-agent frameworks loop. They re-evaluate the same system prompts, analyze identical web pages, and retry failed commands.
A single runaway script in **n8n**, **CrewAI** or an autonomous coding session can burn **$500+ in OpenAI/Anthropic credits overnight**.

**LLM FinOps Gateway** sits between your agents and your LLM provider and guarantees:

1. **Hard Budget Ceilings** — If an agent reaches its max dollar limit, the request is blocked *before* it touches your credit card.
2. **Zero-Model Semantic Cache** — Similar prompts (N-gram cosine ≥ 0.85, no PyTorch) return in **< 5ms at $0.00**, cutting 30–50% of token bills.
3. **Real-time Telemetry** — `GET /finops/report` shows tokens saved, cost saved in USD, and per-agent budget consumption live.
4. **Zero Code Changes** — 100% OpenAI API compatible. Just change `base_url`.

---

## 🚀 Quick Start (30 Seconds)

### 1. Clone & Install

```bash
git clone https://github.com/magonissin/llm-finops-gateway.git
cd llm-finops-gateway
pip install -r requirements.txt
```

> **Requirements (4 packages, zero ML frameworks):**
> `fastapi` · `uvicorn` · `httpx` · `aiosqlite`

### 2. Configure Upstream

```bash
# Linux / macOS
export UPSTREAM_API_URL="https://openrouter.ai/api/v1"
export UPSTREAM_API_KEY="sk-or-your-key-here"

# Windows PowerShell
$env:UPSTREAM_API_URL = "https://openrouter.ai/api/v1"
$env:UPSTREAM_API_KEY = "sk-or-your-key-here"
```

> Works with any OpenAI-compatible provider: OpenRouter, OpenAI, Azure, LiteLLM, Ollama, etc.

### 3. Start the Gateway

```bash
uvicorn gateway:app --host 0.0.0.0 --port 8780
```

Or directly:

```bash
python gateway.py
```

Gateway starts at **`http://localhost:8780`**

### 4. Point Your Agents Here

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:8780/v1",
    api_key="<YOUR_VIRTUAL_KEY>"  # Virtual key tracked in local SQLite
)

response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Analyze this data..."}]
)
print(response.choices[0].message.content)
```

---

## 🌐 Where to Use It

| Tool | How It Protects You |
| :--- | :--- |
| **n8n / Make Workflows** | Set FinOps Gateway as the OpenAI node endpoint. No more surprise $1,000 bills from infinite webhook retries. |
| **Claude Code & OpenCode** | Point your terminal coding agent to `localhost:8780`. Restrict daily budget to $10. |
| **CrewAI / AutoGen / Swarms** | Eliminates repeated inter-agent chatter by serving cached consensus in < 5ms. |
| **Cursor / VS Code (Teams)** | Issue separate virtual keys to devs with pre-allocated budgets. |
| **Custom Telegram Bots** | Per-bot budget control and cached FAQ replies at $0.00. |
| **Ollama / LM Studio** | Unified audit layer — same semantic cache works for local and cloud upstreams. |

---

## 🔑 Pre-configured Demo Keys

Your gateway ships with a zero-setup SQLite database (`finops_gateway.db`) seeded automatically on first run:

| Alias | Hard Budget |
| :--- | :--- |
| `SUPPORT-AGENT` | **$25.00** |
| `N8N-SCRAPER` | **$50.00** |
| `RESEARCHER` | **$15.00** |
| `TEST-AGENT` | **$1.00** |

> **Replace demo keys:** Edit `budget_db.py` → `init_db()` default agents, or `INSERT` directly into `finops_gateway.db` via any SQLite client.

---

## 📊 Telemetry API

```bash
curl http://localhost:8780/finops/report
```

```json
{
  "cache_hits": 138,
  "tokens_saved": 195600,
  "cost_saved_usd": 0.0978,
  "total_cache_entries": 42,
  "agents": [
    {"alias": "N8N-SCRAPER", "max_budget": 50.0, "current_spend": 12.4}
  ]
}
```

---

## 🔧 Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `UPSTREAM_API_URL` | `https://openrouter.ai/api/v1` | Your LLM provider base URL |
| `UPSTREAM_API_KEY` | _(empty)_ | Provider API key (optional if using virtual keys) |
| `SEMANTIC_THRESHOLD` | `0.85` | Cosine similarity threshold for cache HITs |
| `PORT` | `8780` | Gateway listen port |
| `HOST` | `0.0.0.0` | Gateway bind address |

---

## 🏗️ Architecture

```
Your Agent / App
      │
      ▼  POST /v1/chat/completions  +  Authorization: Bearer <virtual_key>
┌─────────────────────────────────────┐
│         LLM FinOps Gateway          │
│                                     │
│  1. Pre-flight Budget Guard         │  → 429 if agent over budget
│  2. Zero-Model Semantic Cache       │  → HIT: return in < 5ms, $0.00
│  3. Transparent Upstream Proxy      │  → MISS: forward + store in cache
└─────────────────────────────────────┘
      │
      ▼  OpenAI-compatible upstream
 OpenRouter / OpenAI / Azure / Ollama
```

---

## 🧪 Running Tests

```bash
# Install test dependency (included in fastapi extras)
pip install pytest pytest-mock

# Run DynamicTriadTest (Budget Block + Semantic HIT + Upstream MISS)
PYTHONPATH=. pytest tests/ -v
```

Expected output:
```
tests/test_finops.py::TestDynamicTriad::test_1_budget_block   PASSED  [PATH-1 Budget Block] ✅
tests/test_finops.py::TestDynamicTriad::test_2_semantic_hit   PASSED  [PATH-2 Semantic HIT] ✅
tests/test_finops.py::TestDynamicTriad::test_3_upstream_miss  PASSED  [PATH-3 Upstream MISS] ✅
```

---

## 📦 Project Structure

```
llm-finops-gateway/
├── gateway.py          # FastAPI app — main proxy & budget guard
├── budget_db.py        # SQLite async — budget control + semantic cache store
├── engine.py           # Zero-Model N-gram similarity engine (pure Python)
├── telemetry.py        # /finops/report endpoint router
├── requirements.txt    # 4 packages — no ML frameworks
├── tests/
│   └── test_finops.py  # DynamicTriadTest (3 critical paths)
└── assets/
    ├── banner.svg
    └── demo.svg
```

---

## 📄 License

Licensed under the [Apache 2.0 License](LICENSE).
