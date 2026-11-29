from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
from sentence_transformers import SentenceTransformer
from concurrent.futures import ThreadPoolExecutor
import asyncio
import httpx
import os
import uvicorn
import budget_db
from telemetry import router as telemetry_router

# ── Config ────────────────────────────────────────────────────────────────────
UPSTREAM_URL     = os.environ.get("UPSTREAM_API_URL", "https://openrouter.ai/api/v1")
UPSTREAM_API_KEY = os.environ.get("UPSTREAM_API_KEY", "")
CACHE_THRESHOLD  = float(os.environ.get("SEMANTIC_THRESHOLD", "0.90"))

# Loaded once at startup — stays in RAM (~80MB, CPU-only)
embedder: SentenceTransformer = None
_executor = ThreadPoolExecutor(max_workers=2)   # offloads CPU-bound encode() from event loop


def _encode_sync(text: str):
    """CPU-bound — runs in thread pool, never blocks the async event loop."""
    return embedder.encode(text).astype("float32").tobytes()


async def _encode(text: str) -> bytes:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(_executor, _encode_sync, text)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global embedder
    print("[FinOps] Loading sentence-transformers (all-MiniLM-L6-v2)...")
    embedder = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
    await budget_db.init_db()
    print("[FinOps] Gateway ready — semantic cache active.")
    yield
    _executor.shutdown(wait=False)


app = FastAPI(
    title="LLM FinOps Gateway",
    description="Pre-flight Budget Guard + Semantic Cache (cosine ≥ 0.90) for AI Agents",
    version="2.0.0",
    lifespan=lifespan,
)
app.include_router(telemetry_router)


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {
        "status": "online",
        "version": "2.0.0",
        "engine": "LLM FinOps Gateway SOTA 2027",
        "semantic_cache": "active",
        "threshold": CACHE_THRESHOLD,
    }


# ── Main proxy ────────────────────────────────────────────────────────────────

@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    # 1. Virtual key auth
    auth_header = request.headers.get("Authorization", "")
    virtual_key = auth_header.replace("Bearer ", "").strip()

    budget = await budget_db.get_budget_status(virtual_key)
    if not budget:
        return JSONResponse(
            status_code=401,
            content={"error": "Unauthorized: Virtual Key not registered in FinOps Gateway."}
        )

    agent_name   = budget["key_alias"]
    max_budget   = budget["max_budget"]
    current_spend = budget["current_spend"]

    # 2. Pre-flight budget guard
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

    body     = await request.json()
    model    = body.get("model", "default")
    messages = body.get("messages", [])

    # 3. Semantic Cache lookup
    prompt_text = " ".join(
        m.get("content", "") for m in messages
        if isinstance(m.get("content"), str)
    ).strip()

    if prompt_text:
        emb_bytes  = await _encode(prompt_text)          # non-blocking, runs in thread pool
        hit        = await budget_db.find_semantic_match(emb_bytes, threshold=CACHE_THRESHOLD)

        if hit:
            await budget_db.increment_hit_count(hit["id"])
            return JSONResponse(
                content=hit["response"],
                headers={
                    "X-FinOps-Cache":        "HIT",
                    "X-FinOps-Similarity":   str(round(hit["similarity"], 4)),
                    "X-FinOps-Tokens-Saved": str(hit["tokens_saved"]),
                    "X-FinOps-Cost-Saved":   f"${hit['cost_saved']:.4f}",
                    "X-FinOps-Agent":        agent_name,
                }
            )
    else:
        emb_bytes = None

    # 4. Transparent upstream proxy
    headers = {"Content-Type": "application/json"}
    if UPSTREAM_API_KEY:
        headers["Authorization"] = f"Bearer {UPSTREAM_API_KEY}"
    else:
        headers["Authorization"] = auth_header

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                f"{UPSTREAM_URL}/chat/completions",
                json=body,
                headers=headers,
            )
            data = resp.json()

            # 5. On success: save embedding + update spend telemetry
            if resp.status_code == 200 and emb_bytes is not None:
                usage         = data.get("usage", {})
                total_tokens  = usage.get("total_tokens", 0)
                estimated_cost = (total_tokens / 1_000_000) * 0.50   # ~$0.50/1M tokens

                await budget_db.add_spend_by_alias(agent_name, estimated_cost)
                await budget_db.save_embedding(
                    model, prompt_text, emb_bytes, data, total_tokens, estimated_cost
                )

            return JSONResponse(
                status_code=resp.status_code,
                content=data,
                headers={
                    "X-FinOps-Cache": "MISS",
                    "X-FinOps-Agent": agent_name,
                }
            )

    except Exception as e:
        return JSONResponse(
            status_code=502,
            content={"error": "Bad Gateway", "details": str(e)}
        )


if __name__ == "__main__":
    uvicorn.run("gateway:app", host="0.0.0.0", port=8088, reload=False)
