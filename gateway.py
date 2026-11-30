from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
import asyncio
import httpx
import logging
import os
import uvicorn
import budget_db
from telemetry import router as telemetry_router

logger = logging.getLogger("finops")

# ── Config ────────────────────────────────────────────────────────────────────
UPSTREAM_URL     = os.environ.get("UPSTREAM_API_URL", "https://openrouter.ai/api/v1")
UPSTREAM_API_KEY = os.environ.get("UPSTREAM_API_KEY", "")
CACHE_THRESHOLD  = float(os.environ.get("SEMANTIC_THRESHOLD", "0.85"))
PORT             = int(os.environ.get("PORT", "8780"))
HOST             = os.environ.get("HOST", "0.0.0.0")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await budget_db.init_db()
    logger.info("[FinOps] Gateway ready — Zero-Model Semantic Cache & Pre-flight Budget Guard active.")
    yield


app = FastAPI(
    title="LLM FinOps Gateway",
    description="Pre-flight Budget Guard + Zero-Model Semantic Cache for AI Agents",
    version="2.1.0",
    lifespan=lifespan,
)
app.include_router(telemetry_router)


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {
        "status": "online",
        "version": "2.1.0",
        "engine": "LLM FinOps Gateway SOTA 2027 (Zero-Model)",
        "semantic_cache": "active",
        "threshold": CACHE_THRESHOLD,
    }


# ── Main proxy ────────────────────────────────────────────────────────────────

@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    # 1. Virtual key auth (optional transparent mode if empty)
    auth_header = request.headers.get("Authorization", "")
    virtual_key = auth_header.replace("Bearer ", "").strip()

    budget = await budget_db.get_budget_status(virtual_key) if virtual_key else None
    agent_name = budget["key_alias"] if budget else "ANONYMOUS"

    # 2. Pre-flight budget guard
    if budget:
        max_budget = budget["max_budget"]
        current_spend = budget["current_spend"]
        if max_budget > 0 and current_spend >= max_budget:
            return JSONResponse(
                status_code=429,
                content={
                    "error": "Budget Limit Exceeded",
                    "agent": agent_name,
                    "current_spend": current_spend,
                    "max_budget": max_budget,
                    "message": f"Agent '{agent_name}' was blocked by Pre-flight FinOps to protect your bill.",
                }
            )

    body = await request.json()
    model = body.get("model", "default")
    messages = body.get("messages", [])

    # 3. Semantic Cache lookup
    prompt_text = " ".join(
        m.get("content", "") for m in messages
        if isinstance(m.get("content"), str)
    ).strip()

    if prompt_text:
        hit = await budget_db.find_semantic_match(prompt_text, model=model, threshold=CACHE_THRESHOLD)
        if hit:
            await budget_db.increment_hit_count(hit["id"])
            return JSONResponse(
                content=hit["response"],
                headers={
                    "X-FinOps-Cache": "HIT",
                    "X-FinOps-Similarity": str(round(hit["similarity"], 4)),
                    "X-FinOps-Tokens-Saved": str(hit["tokens_saved"]),
                    "X-FinOps-Cost-Saved": f"${hit['cost_saved']:.4f}",
                    "X-FinOps-Agent": agent_name,
                }
            )

    # 4. Transparent upstream proxy
    headers = {"Content-Type": "application/json"}
    if UPSTREAM_API_KEY:
        headers["Authorization"] = f"Bearer {UPSTREAM_API_KEY}"
    else:
        headers["Authorization"] = auth_header

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                f"{UPSTREAM_URL.rstrip('/')}/chat/completions",
                json=body,
                headers=headers,
            )
    except Exception as exc:
        return JSONResponse(
            status_code=502,
            content={"error": "Upstream Connection Failed", "detail": str(exc)}
        )

    if resp.status_code != 200:
        return JSONResponse(status_code=resp.status_code, content=resp.json())

    response_data = resp.json()

    # 5. Calculate cost & debit budget
    usage = response_data.get("usage", {})
    prompt_tokens = usage.get("prompt_tokens", 0)
    completion_tokens = usage.get("completion_tokens", 0)
    total_tokens = usage.get("total_tokens", prompt_tokens + completion_tokens)

    # Estimate cost ($0.0015 / 1k tokens baseline)
    cost = round((total_tokens / 1000.0) * 0.0015, 6)

    if budget:
        await budget_db.add_spend_by_alias(agent_name, cost)

    # 6. Store in semantic cache
    if prompt_text:
        await budget_db.save_semantic_entry(
            model=model,
            prompt_text=prompt_text,
            response=response_data,
            tokens_saved=total_tokens,
            cost_saved=cost,
        )

    return JSONResponse(
        content=response_data,
        headers={
            "X-FinOps-Cache": "MISS",
            "X-FinOps-Cost": f"${cost:.6f}",
            "X-FinOps-Tokens": str(total_tokens),
            "X-FinOps-Agent": agent_name,
        }
    )


if __name__ == "__main__":
    uvicorn.run("gateway:app", host=HOST, port=PORT, reload=False)
