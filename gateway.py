from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import httpx
import os
import uvicorn
from contextlib import asynccontextmanager
import budget_db

# Upstream padrão: pode ser OpenRouter, DeepSeek, LiteLLM local ou OpenAI
UPSTREAM_URL = os.environ.get("UPSTREAM_API_URL", "https://openrouter.ai/api/v1")
UPSTREAM_API_KEY = os.environ.get("UPSTREAM_API_KEY", "")

@asynccontextmanager
async def lifespan(app: FastAPI):
    await budget_db.init_db()
    yield

app = FastAPI(
    title="LLM FinOps Gateway",
    description="Zero-Overengineering Pre-flight Budget & Cache Gateway for AI Agents",
    version="1.0.0",
    lifespan=lifespan
)

@app.get("/health")
async def health():
    return {"status": "online", "engine": "LLM FinOps Gateway SOTA 2027"}

@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    # 1. Autenticação e Verificação da Chave Virtual
    auth_header = request.headers.get("Authorization", "")
    virtual_key = auth_header.replace("Bearer ", "").strip()
    
    budget = await budget_db.get_budget_status(virtual_key)
    if not budget:
        # Se a chave não existir na tabela, recusa imediatamente
        return JSONResponse(
            status_code=401,
            content={"error": "Unauthorized: Virtual Key not registered in FinOps Gateway."}
        )
    
    agent_name = budget["key_alias"]
    max_budget = budget["max_budget"]
    current_spend = budget["current_spend"]

    # 2. Barreira Financeira Pre-flight (Evita loop de gastos descontrolados)
    if max_budget > 0 and current_spend >= max_budget:
        return JSONResponse(
            status_code=429,
            content={
                "error": "Budget Limit Exceeded",
                "agent": agent_name,
                "current_spend": current_spend,
                "max_budget": max_budget,
                "message": f"Agent '{agent_name}' was blocked by Pre-flight FinOps to protect your bill."
            }
        )

    body = await request.json()
    model = body.get("model", "default")
    messages = body.get("messages", [])

    # 3. Short-circuit de Cache (Zero Latência e Custo $0.00 se requisição for idêntica)
    payload_hash = budget_db.compute_payload_hash(model, messages)
    cached = await budget_db.get_cached_response(payload_hash)
    if cached:
        return JSONResponse(
            content=cached["response"],
            headers={
                "X-FinOps-Cache": "HIT",
                "X-FinOps-Tokens-Saved": str(cached["tokens_saved"]),
                "X-FinOps-Agent": agent_name
            }
        )

    # 4. Repasse Transparente para o Upstream
    headers = {"Content-Type": "application/json"}
    if UPSTREAM_API_KEY:
        headers["Authorization"] = f"Bearer {UPSTREAM_API_KEY}"
    else:
        # Repassa o mesmo header se o upstream usar chave do próprio cliente
        headers["Authorization"] = auth_header

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                f"{UPSTREAM_URL}/chat/completions",
                json=body,
                headers=headers
            )
            data = resp.json()

            # 5. Se sucesso, salvar no cache e atualizar telemetria de gastos
            if resp.status_code == 200:
                usage = data.get("usage", {})
                total_tokens = usage.get("total_tokens", 0)
                
                # Exemplo simples de custo estimado (~$0.50 por 1M tokens)
                estimated_cost = (total_tokens / 1_000_000) * 0.50
                await budget_db.add_spend_by_alias(agent_name, estimated_cost)
                
                # Salvar no cache
                await budget_db.save_cached_response(payload_hash, model, data, total_tokens)

            return JSONResponse(
                status_code=resp.status_code,
                content=data,
                headers={"X-FinOps-Cache": "MISS", "X-FinOps-Agent": agent_name}
            )

    except Exception as e:
        return JSONResponse(
            status_code=502,
            content={"error": "Bad Gateway", "details": str(e)}
        )

if __name__ == "__main__":
    uvicorn.run("gateway:app", host="0.0.0.0", port=8088, reload=False)
