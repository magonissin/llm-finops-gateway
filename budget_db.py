import aiosqlite
import os
import json
import numpy as np

DB_PATH = os.path.join(os.path.dirname(__file__), "finops_gateway.db")

async def init_db():
    db_dir = os.path.dirname(DB_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        # WAL mode: reduces write lock contention under concurrent requests
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA synchronous=NORMAL")
        # Table 1: Virtual Keys & Budget Control
        await db.execute('''
            CREATE TABLE IF NOT EXISTS budgets (
                key_alias TEXT PRIMARY KEY,
                virtual_key TEXT UNIQUE,
                max_budget REAL,
                current_spend REAL DEFAULT 0.0
            )
        ''')
        # Table 2: Semantic Cache (embedding BLOB + cosine similarity lookup)
        await db.execute('''
            CREATE TABLE IF NOT EXISTS semantic_cache (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                model TEXT,
                prompt_text TEXT,
                embedding BLOB NOT NULL,
                response_json TEXT NOT NULL,
                tokens_saved INTEGER DEFAULT 0,
                cost_saved REAL DEFAULT 0.0,
                hit_count INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Table 3: Legacy exact cache (kept for 1-version transition)
        await db.execute('''
            CREATE TABLE IF NOT EXISTS response_cache (
                payload_hash TEXT PRIMARY KEY,
                model TEXT,
                response_json TEXT,
                tokens_saved INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Seed demo virtual keys
        default_agents = [
            ("SUPPORT-AGENT",  "sk-finops-support",    25.0),
            ("N8N-SCRAPER",    "sk-finops-n8n",        50.0),
            ("RESEARCHER",     "sk-finops-researcher", 15.0),
            ("TEST-AGENT",     "sk-finops-test",        1.0),
        ]
        for alias, key, budget in default_agents:
            await db.execute('''
                INSERT OR IGNORE INTO budgets (key_alias, virtual_key, max_budget)
                VALUES (?, ?, ?)
            ''', (alias, key, budget))
        await db.commit()


# ── Budget helpers ────────────────────────────────────────────────────────────

async def get_budget_status(virtual_key: str) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            'SELECT key_alias, max_budget, current_spend FROM budgets WHERE virtual_key = ?',
            (virtual_key,)
        ) as cursor:
            row = await cursor.fetchone()
            return {"key_alias": row[0], "max_budget": row[1], "current_spend": row[2]} if row else None


async def add_spend_by_alias(key_alias: str, cost: float):
    """Atomic debit: only updates if still within budget. Returns True if debited."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA journal_mode=WAL")
        cursor = await db.execute('''
            UPDATE budgets
            SET current_spend = current_spend + ?
            WHERE key_alias = ?
              AND (max_budget = 0 OR current_spend + ? <= max_budget)
        ''', (cost, key_alias, cost))
        await db.commit()
        return cursor.rowcount > 0  # False = budget exceeded during the request


# ── Semantic Cache ────────────────────────────────────────────────────────────

def _cosine_similarity(a: bytes, b: bytes) -> float:
    """Fast cosine similarity between two float32 numpy blobs."""
    va = np.frombuffer(a, dtype=np.float32)
    vb = np.frombuffer(b, dtype=np.float32)
    denom = np.linalg.norm(va) * np.linalg.norm(vb)
    return float(np.dot(va, vb) / denom) if denom > 0 else 0.0


async def find_semantic_match(emb_bytes: bytes, threshold: float = 0.96) -> dict | None:
    """
    Linear scan of semantic_cache. Returns the best match above threshold.
    Scales to ~10k entries without issue. For >100k entries: migrate to sqlite-vec or Qdrant.
    """
    best = None
    best_sim = threshold - 0.001  # must beat threshold to qualify

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            'SELECT id, embedding, response_json, tokens_saved, cost_saved FROM semantic_cache'
        ) as cursor:
            async for row in cursor:
                cache_id, stored_emb, response_json, tokens_saved, cost_saved = row
                sim = _cosine_similarity(emb_bytes, stored_emb)
                if sim > best_sim:
                    best_sim = sim
                    best = {
                        "id": cache_id,
                        "similarity": sim,
                        "response": json.loads(response_json),
                        "tokens_saved": tokens_saved,
                        "cost_saved": cost_saved,
                    }
    return best


async def save_embedding(
    model: str,
    prompt_text: str,
    emb_bytes: bytes,
    response: dict,
    tokens_saved: int,
    cost_saved: float,
):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('''
            INSERT INTO semantic_cache
                (model, prompt_text, embedding, response_json, tokens_saved, cost_saved)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (model, prompt_text, emb_bytes, json.dumps(response), tokens_saved, cost_saved))
        await db.commit()


async def increment_hit_count(cache_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            'UPDATE semantic_cache SET hit_count = hit_count + 1 WHERE id = ?',
            (cache_id,)
        )
        await db.commit()


# ── Telemetry helpers ─────────────────────────────────────────────────────────

async def get_telemetry() -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute('''
            SELECT
                COALESCE(SUM(hit_count), 0),
                COALESCE(SUM(tokens_saved * hit_count), 0),
                COALESCE(SUM(cost_saved * hit_count), 0),
                COUNT(*)
            FROM semantic_cache
        ''') as cursor:
            row = await cursor.fetchone()
            total_hits, total_tokens, total_cost, total_entries = row

        agents = []
        async with db.execute(
            'SELECT key_alias, current_spend, max_budget FROM budgets ORDER BY current_spend DESC'
        ) as cursor:
            async for r in cursor:
                alias, spend, budget = r
                pct = round((spend / budget * 100), 1) if budget > 0 else 0.0
                agents.append({
                    "agent": alias,
                    "spend_usd": round(spend, 4),
                    "budget_usd": budget,
                    "pct_used": pct,
                })

        return {
            "cache_entries": total_entries,
            "total_cache_hits": total_hits,
            "total_tokens_saved": total_tokens,
            "total_cost_saved_usd": round(total_cost, 4),
            "cache_hit_rate_note": "Hit rate tracked per-request in X-FinOps-Cache headers",
            "agents": agents,
        }
