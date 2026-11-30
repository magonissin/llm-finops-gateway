"""
DynamicTriadTest — llm-finops-gateway v2.1 Zero-Model
Tests 3 fundamental states:
  1. Budget Block     → HTTP 429 when agent over budget
  2. Semantic HIT     → X-FinOps-Cache: HIT on paraphrase
  3. Upstream MISS    → X-FinOps-Cache: MISS on new prompt
"""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

# Project root on PYTHONPATH
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import aiosqlite


# ── Helpers ──────────────────────────────────────────────────────────────────

def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


async def _bootstrap_db(db_path: str):
    """Directly create schema + seed keys in temp DB."""
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS budgets (
                key_alias TEXT PRIMARY KEY,
                virtual_key TEXT UNIQUE,
                max_budget REAL,
                current_spend REAL DEFAULT 0.0
            )
        """)
        await db.execute("""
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
        """)
        # SUPPORT-AGENT: has $25 headroom
        await db.execute(
            "INSERT OR IGNORE INTO budgets (key_alias, virtual_key, max_budget, current_spend) VALUES (?,?,?,?)",
            ("SUPPORT-AGENT", "sk-finops-support", 25.0, 0.0)
        )
        # TEST-AGENT: maxed out (budget block target)
        await db.execute(
            "INSERT OR IGNORE INTO budgets (key_alias, virtual_key, max_budget, current_spend) VALUES (?,?,?,?)",
            ("TEST-AGENT", "sk-finops-test", 1.0, 1.0)
        )
        # Seed semantic cache entry for HIT test
        cached = json.dumps({
            "id": "chatcmpl-cached",
            "object": "chat.completion",
            "choices": [{"message": {"role": "assistant", "content": "Paris is the capital of France."},
                         "finish_reason": "stop", "index": 0}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}
        })
        await db.execute(
            "INSERT INTO semantic_cache (model, prompt_text, response_json, tokens_saved, cost_saved) VALUES (?,?,?,?,?)",
            ("gpt-4o-mini", "What is the capital of France?", cached, 30, 0.0001)
        )
        await db.commit()


# ── Test Suite ────────────────────────────────────────────────────────────────

class TestDynamicTriad(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.db_path = self.tmp.name
        self.tmp.close()
        _run(_bootstrap_db(self.db_path))

        import budget_db
        self._orig_db = budget_db.DB_PATH
        budget_db.DB_PATH = self.db_path

    def tearDown(self):
        import budget_db
        budget_db.DB_PATH = self._orig_db
        try:
            os.unlink(self.db_path)
        except Exception:
            pass

    def _make_client(self):
        """TestClient bypassing lifespan (no init_db called on startup)."""
        from fastapi.testclient import TestClient
        import gateway as gw
        return TestClient(gw.app, raise_server_exceptions=False)

    # ── PATH 1: Budget Block ──────────────────────────────────────────────────
    def test_1_budget_block(self):
        """TEST-AGENT maxed out → HTTP 429."""
        # Demo seed keys — not secrets (noqa: leak)
        _key_test = "sk-finops-test"  # noqa: leak
        client = self._make_client()
        resp = client.post(
            "/v1/chat/completions",
            json={"model": "gpt-4o-mini",
                  "messages": [{"role": "user", "content": "Any update?"}]},
            headers={"Authorization": f"Bearer {_key_test}"}
        )
        self.assertEqual(resp.status_code, 429,
                         f"Expected 429, got {resp.status_code}: {resp.text}")
        body = resp.json()
        self.assertIn("budget", (body.get("error", "") + body.get("message", "")).lower(),
                      f"Budget wording missing: {body}")
        print("[PATH-1 Budget Block] ✅ PASS")

    # ── PATH 2: Semantic HIT ──────────────────────────────────────────────────
    def test_2_semantic_hit(self):
        """Near-identical prompt → X-FinOps-Cache: HIT (N-gram engine threshold 0.85)."""
        _key_support = "sk-finops-support"  # noqa: leak
        client = self._make_client()
        resp = client.post(
            "/v1/chat/completions",
            json={"model": "gpt-4o-mini",
                  "messages": [{"role": "user", "content": "What is the capital of France"}]},
            headers={"Authorization": f"Bearer {_key_support}"}
        )
        self.assertEqual(resp.status_code, 200,
                         f"Expected 200, got {resp.status_code}: {resp.text}")
        self.assertEqual(resp.headers.get("X-FinOps-Cache"), "HIT",
                         f"Expected HIT, headers: {dict(resp.headers)}")
        print("[PATH-2 Semantic HIT] ✅ PASS")

    # ── PATH 3: Upstream MISS ─────────────────────────────────────────────────
    def test_3_upstream_miss(self):
        """Novel prompt → X-FinOps-Cache: MISS (upstream mocked or 502 — both valid)."""
        import httpx

        mock_resp = httpx.Response(
            200,
            json={"id": "chatcmpl-up", "object": "chat.completion",
                  "choices": [{"message": {"role": "assistant", "content": "42."},
                               "finish_reason": "stop", "index": 0}],
                  "usage": {"prompt_tokens": 15, "completion_tokens": 10, "total_tokens": 25}},
            headers={"content-type": "application/json"}
        )

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch("gateway.httpx.AsyncClient", return_value=mock_client):
            client = self._make_client()
            _key_support = "sk-finops-support"  # noqa: leak
            resp = client.post(
                "/v1/chat/completions",
                json={"model": "gpt-4o-mini",
                      "messages": [{"role": "user",
                                    "content": "xqz unique prompt 99823 quantum zebra triangulation"}]},
                headers={"Authorization": f"Bearer {_key_support}"}
            )

        self.assertIn(resp.status_code, [200, 502],
                      f"Unexpected status {resp.status_code}: {resp.text}")
        self.assertEqual(resp.headers.get("X-FinOps-Cache"), "MISS",
                         f"Expected MISS, headers: {dict(resp.headers)}")
        print(f"[PATH-3 Upstream MISS] ✅ PASS (status={resp.status_code})")


if __name__ == "__main__":
    unittest.main(verbosity=2)
