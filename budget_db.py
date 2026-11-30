"""
Budget database and Semantic Cache SQLite storage for LLM FinOps Gateway.
Uses Zero-Model N-gram semantic similarity engine (engine.py).
Zero PyTorch, zero sentence-transformers.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
import aiosqlite

from engine import SemanticSimilarityEngine

DB_PATH = os.path.join(os.path.dirname(__file__), "finops_gateway.db")
_engine = SemanticSimilarityEngine(threshold=0.85)


async def init_db():
    db_dir = os.path.dirname(DB_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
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

        # Table 2: Semantic Cache
        await db.execute('''
            CREATE TABLE IF NOT EXISTS semantic_cache (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                model TEXT,
                prompt_text TEXT NOT NULL,
                response_json TEXT NOT NULL,
                tokens_saved INTEGER DEFAULT 0,
                cost_saved REAL DEFAULT 0.0,
                hit_count INTEGER DEFAULT 0,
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

async def get_budget_status(virtual_key: str) -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            'SELECT key_alias, max_budget, current_spend FROM budgets WHERE virtual_key = ?',
            (virtual_key,)
        ) as cursor:
            row = await cursor.fetchone()
            return {"key_alias": row[0], "max_budget": row[1], "current_spend": row[2]} if row else None


async def add_spend_by_alias(key_alias: str, cost: float) -> bool:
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
        return cursor.rowcount > 0


# ── Semantic Cache (Zero-Model) ───────────────────────────────────────────────

async def find_semantic_match(prompt_text: str, model: str, threshold: float = 0.85) -> Optional[dict]:
    """
    Scans recent semantic_cache entries using pure Python zero-model similarity engine.
    Returns best match dict or None.
    """
    clean_prompt = prompt_text.strip()
    if not clean_prompt:
        return None

    best = None
    best_sim = threshold - 0.001

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            'SELECT id, prompt_text, response_json, tokens_saved, cost_saved FROM semantic_cache WHERE model = ? ORDER BY id DESC LIMIT 500',
            (model,)
        ) as cursor:
            async for row in cursor:
                cache_id, stored_prompt, response_json, tokens_saved, cost_saved = row
                sim = _engine.compute_similarity(clean_prompt, stored_prompt)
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


async def save_semantic_entry(
    model: str,
    prompt_text: str,
    response: dict,
    tokens_saved: int = 0,
    cost_saved: float = 0.0,
):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('''
            INSERT INTO semantic_cache
                (model, prompt_text, response_json, tokens_saved, cost_saved)
            VALUES (?, ?, ?, ?, ?)
        ''', (model, prompt_text.strip(), json.dumps(response), tokens_saved, cost_saved))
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
                COALESCE(SUM(cost_saved * hit_count), 0.0)
            FROM semantic_cache
        ''') as cursor:
            row = await cursor.fetchone()
            hits, tokens_saved, cost_saved = row

        async with db.execute('SELECT COUNT(*) FROM semantic_cache') as cursor:
            total_entries = (await cursor.fetchone())[0]

        async with db.execute('SELECT key_alias, max_budget, current_spend FROM budgets') as cursor:
            agents = [
                {"alias": r[0], "max_budget": r[1], "current_spend": r[2]}
                async for r in cursor
            ]

    return {
        "cache_hits": hits,
        "tokens_saved": tokens_saved,
        "cost_saved_usd": round(cost_saved, 4),
        "total_cache_entries": total_entries,
        "agents": agents,
    }


def compute_payload_hash(model: str, messages: list) -> str:
    """Legacy exact hash helper for backward compatibility."""
    import hashlib
    raw = json.dumps({"model": model, "messages": messages}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()
