<div align="center">

<img src="assets/banner.svg" alt="LLM FinOps Gateway" width="800"/>

<br/>
<br/>

<img src="assets/demo.svg" alt="FinOps Terminal Demo" width="800"/>

</div>

---

## ⚡ The Problem It Solves

Multi-agent frameworks loop. They re-evaluate the same system prompts, analyze identical web pages, and retry failed commands. 
A single runaway script in **n8n**, **CrewAI** or an autonomous coding session can burn **$500+ in OpenAI/Anthropic credits overnight**.

**LLM FinOps Gateway** sits between your agents and your LLM provider to guarantee:
1. **Hard Budget Ceilings:** If an agent reaches its max allowed dollar limit, it is blocked immediately *before* the request touches your credit card.
2. **Instant Local Cache (SHA-256):** Identical prompts return in **<5ms at $0.00 cost**, cutting 30% to 50% of multi-agent token bills.
3. **Zero Code Changes:** 100% OpenAI API compatible. Just change the `base_url`.

---

## 🚀 Where to Use It (SOTA 2027 Ecosystem)

| Tool | How It Protects You |
| :--- | :--- |
| **n8n / Make Workflows** | Put FinOps Gateway as the OpenAI node endpoint. No more surprise $1,000 bills from infinite webhook retries. |
| **Claude Code & OpenCode** | Point your terminal coding agent to `localhost:8088`. Restrict daily development budget to $10. |
| **CrewAI / AutoGen / Swarms** | Eliminates repeated inter-agent chatter by serving cached consensus in 4ms. |
| **Cursor / VS Code (Teams)** | Issue separate virtual keys to interns/junior devs with pre-allocated budgets. |
| **OpenBot & Custom Telegram Bots** | Any bot that calls an OpenAI-compatible endpoint gets instant budget control per bot instance and cached FAQ replies at $0.00. |
| **Hermes / Ollama / LM Studio** | Running local models? Use FinOps Gateway as a unified audit layer — same SHA-256 cache works whether the upstream is cloud or local. |

---

## 🛠️ Quick Start (30 Seconds)

### 1. Clone & Install
```bash
git clone https://github.com/your-username/llm-finops-gateway.git
cd llm-finops-gateway
pip install -r requirements.txt
```

### 2. Configure Upstream (Optional)
By default, it routes to OpenRouter. Set your favorite provider in environment variables:
```bash
# Windows PowerShell
$env:UPSTREAM_API_URL="https://openrouter.ai/api/v1"
$env:UPSTREAM_API_KEY="sk-or-your-key-here"

# Linux / Mac
export UPSTREAM_API_URL="https://openrouter.ai/api/v1"
export UPSTREAM_API_KEY="sk-or-your-key-here"
```

### 3. Run the Gateway
```bash
python gateway.py
```
*Gateway starts at `http://localhost:8088`.*

---

## 💻 How to Connect Any App

Just change your SDK `base_url` and use your designated FinOps Virtual Key:

### Python (OpenAI SDK)
```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:8088/v1",
    api_key="sk-finops-support" # Virtual key tracked in your local SQLite DB
)

response = client.chat.completions.create(
    model="deepseek/deepseek-chat",
    messages=[{"role": "user", "content": "Analyze this data..."}]
)
print(response.choices[0].message.content)
```

### cURL
```bash
curl http://localhost:8088/v1/chat/completions \
  -H "Authorization: Bearer sk-finops-n8n" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gpt-4o",
    "messages": [{"role": "user", "content": "ping"}]
  }'
```

---

## 📊 Pre-configured Virtual Keys (Demo Seed)

Your gateway ships with a zero-setup local database (`finops_gateway.db`):

| Agent Key Alias | Virtual Key | Hard Budget Ceiling |
| :--- | :--- | :--- |
| `SUPPORT-AGENT` | `sk-finops-support` | **$25.00** |
| `N8N-SCRAPER` | `sk-finops-n8n` | **$50.00** |
| `RESEARCHER` | `sk-finops-researcher` | **$15.00** |
| `TEST-AGENT` | `sk-finops-test` | **$1.00** |

*Modify limits or add custom agent keys directly in `budget_db.py` or via standard SQLite.*

---

## 🛡️ License & Commercial Consulting

Licensed under the MIT License. Built for rock-solid local and enterprise execution.

Need custom agent scaffolding, enterprise SLA monitoring, or private cloud deployment?  
Contact our engineering team: `contact@neuralclaw.io`
