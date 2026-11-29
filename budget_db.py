import aiosqlite
import os
import hashlib
import json

DB_PATH = os.path.join(os.path.dirname(__file__), "finops_gateway.db")

async def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        # Tabela 1: Controle de Orçamento e Chaves Virtuais
        await db.execute('''
            CREATE TABLE IF NOT EXISTS budgets (
                key_alias TEXT PRIMARY KEY,
                virtual_key TEXT UNIQUE,
                max_budget REAL,
                current_spend REAL DEFAULT 0.0
            )
        ''')
        # Tabela 2: Cache de Respostas (Evita requisições idênticas em loops)
        await db.execute('''
            CREATE TABLE IF NOT EXISTS response_cache (
                payload_hash TEXT PRIMARY KEY,
                model TEXT,
                response_json TEXT,
                tokens_saved INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Seed inicial de exemplo (Demo)
        default_agents = [
            ("SUPPORT-AGENT", "sk-finops-support", 25.0),
            ("N8N-SCRAPER", "sk-finops-n8n", 50.0),
            ("RESEARCHER", "sk-finops-researcher", 15.0),
            ("TEST-AGENT", "sk-finops-test", 1.0)
        ]
        for alias, key, budget in default_agents:
            await db.execute('''
                INSERT OR IGNORE INTO budgets (key_alias, virtual_key, max_budget)
                VALUES (?, ?, ?)
            ''', (alias, key, budget))
        await db.commit()

async def get_budget_status(virtual_key: str) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            'SELECT key_alias, max_budget, current_spend FROM budgets WHERE virtual_key = ?',
            (virtual_key,)
        ) as cursor:
            row = await cursor.fetchone()
            if row:
                return {
                    "key_alias": row[0],
                    "max_budget": row[1],
                    "current_spend": row[2]
                }
            return None

async def add_spend_by_alias(key_alias: str, cost: float):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('''
            UPDATE budgets
            SET current_spend = current_spend + ?
            WHERE key_alias = ?
        ''', (cost, key_alias))
        await db.commit()

# --- Funções de Cache de Respostas ---

def compute_payload_hash(model: str, messages: list) -> str:
    """Calcula hash determinístico do payload de mensagens."""
    normalized = json.dumps({"model": model, "messages": messages}, sort_keys=True)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

async def get_cached_response(payload_hash: str) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            'SELECT response_json, tokens_saved FROM response_cache WHERE payload_hash = ?',
            (payload_hash,)
        ) as cursor:
            row = await cursor.fetchone()
            if row:
                return {
                    "response": json.loads(row[0]),
                    "tokens_saved": row[1]
                }
            return None

async def save_cached_response(payload_hash: str, model: str, response: dict, tokens_saved: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('''
            INSERT OR REPLACE INTO response_cache (payload_hash, model, response_json, tokens_saved)
            VALUES (?, ?, ?, ?)
        ''', (payload_hash, model, json.dumps(response), tokens_saved))
        await db.commit()
