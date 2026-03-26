"""Seed test memories with varied ages to exercise ALL pipeline stages.

Creates a test user, seeds memory blocks, and inserts 30 memory_items
across 6 age brackets. Then embeds them and runs test queries to verify
hybrid search, temporal decay, RRF, and MMR are all exercised.

Usage:
    uv run python scripts/seed_test_memories.py
"""

import asyncio
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid7

import httpx

# Add src/ to path so we can import app modules
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

API_BASE = "http://localhost:8000"
ADMIN_KEY = "your-secret-api-key-here"
TEST_EMAIL = "teste-seed@corinthians.com"
TEST_NAME = "Lucas Seed Test"

# Memory items organized by theme and age
SEED_MEMORIES: list[dict[str, str | int]] = [
    # --- Today (0 days) — Corinthians ---
    {"text": "O Corinthians ganhou o jogo de ontem por 3 a 1 contra o Palmeiras.", "age_days": 0},
    {"text": "Yuri Alberto fez dois gols no clássico do Corinthians.", "age_days": 0},
    {"text": "A Arena Corinthians estava lotada com 45 mil torcedores.", "age_days": 0},
    {"text": "O Corinthians é o líder do Campeonato Paulista 2026.", "age_days": 0},
    {"text": "O próximo jogo do Timão é contra o Santos no domingo.", "age_days": 0},

    # --- 1 week (7 days) — Python programming ---
    {"text": "Lucas está estudando FastAPI para um projeto novo no trabalho.", "age_days": 7},
    {"text": "Ele prefere usar Python 3.14 com type hints em tudo.", "age_days": 7},
    {"text": "Lucas trabalha como programador Python em São Paulo.", "age_days": 7},
    {"text": "Ele usa asyncio e SQLAlchemy no projeto do trabalho.", "age_days": 7},
    {"text": "Lucas quer aprender Rust mas por enquanto foca em Python.", "age_days": 7},

    # --- 1 month (30 days) — São Paulo city ---
    {"text": "Lucas mora no bairro Vila Madalena em São Paulo.", "age_days": 30},
    {"text": "Ele gosta de ir ao Parque Ibirapuera nos finais de semana.", "age_days": 30},
    {"text": "O restaurante favorito dele fica na Rua Augusta.", "age_days": 30},
    {"text": "Lucas pega metrô linha verde para ir ao trabalho.", "age_days": 30},
    {"text": "Ele acha o trânsito de São Paulo insuportável.", "age_days": 30},

    # --- 3 months (90 days) — Food preferences ---
    {"text": "Lucas adora sushi, especialmente salmão grelhado.", "age_days": 90},
    {"text": "A comida favorita dele é pizza de calabresa.", "age_days": 90},
    {"text": "Ele não come carne vermelha, só frango e peixe.", "age_days": 90},
    {"text": "Lucas gosta de cozinhar massa italiana em casa.", "age_days": 90},
    {"text": "Ele toma café preto sem açúcar todo dia de manhã.", "age_days": 90},

    # --- 6 months (180 days) — Music & entertainment ---
    {"text": "Lucas gosta de rock brasileiro, especialmente Legião Urbana.", "age_days": 180},
    {"text": "Ele assistiu todos os filmes do Marvel no cinema.", "age_days": 180},
    {"text": "O podcast favorito dele é sobre tecnologia e startups.", "age_days": 180},
    {"text": "Lucas toca violão desde os 15 anos.", "age_days": 180},
    {"text": "Ele está assistindo a série The Last of Us na HBO.", "age_days": 180},

    # --- 1 year (365 days) — Old personal facts ---
    {"text": "Lucas se formou em Ciência da Computação na USP.", "age_days": 365},
    {"text": "Ele tem um gato chamado Byte.", "age_days": 365},
    {"text": "Lucas nasceu em Campinas mas mudou para SP com 18 anos.", "age_days": 365},
    {"text": "Ele corria maratona mas parou por causa do joelho.", "age_days": 365},
    {"text": "Lucas tem 28 anos e é solteiro.", "age_days": 365},
]


async def main() -> None:
    async with httpx.AsyncClient(base_url=API_BASE, timeout=30.0) as client:
        headers = {"X-API-Key": ADMIN_KEY}

        # 1. Create or find test user
        print("=== Creating test user ===")
        resp = await client.post(
            "/v1/users",
            headers=headers,
            json={"display_name": TEST_NAME, "email": TEST_EMAIL, "timezone": "America/Sao_Paulo"},
        )
        if resp.status_code in (200, 201):
            user_data = resp.json()
            user_id = user_data["user"]["id"]
            user_key = user_data["api_key"]
            print(f"  Created user: {user_id}")
        elif resp.status_code == 409:
            print("  User already exists, looking up...")
            # Find existing user
            resp2 = await client.get("/v1/users", headers=headers)
            users = resp2.json()
            user_list = users if isinstance(users, list) else users.get("users", [])
            user_id = None
            for u in user_list:
                if u.get("email") == TEST_EMAIL:
                    user_id = u["id"]
                    break
            if not user_id:
                print("  ERROR: Could not find existing user")
                return
            # Re-gen key for existing user
            resp3 = await client.post(f"/v1/users/{user_id}/regenerate-key", headers=headers)
            if resp3.status_code in (200, 201):
                user_key = resp3.json().get("api_key", ADMIN_KEY)
            else:
                user_key = ADMIN_KEY
            print(f"  Found user: {user_id}")
        else:
            print(f"  ERROR: {resp.status_code} {resp.text}")
            return

        user_headers = {"X-API-Key": user_key}

        # 2. Check memory blocks
        print("\n=== Checking memory blocks ===")
        resp = await client.get("/v1/users/me/memory-blocks", headers=user_headers)
        blocks = resp.json()
        for b in blocks.get("blocks", []):
            print(f"  [{b['label']}] {len(b['value'])} chars")

        # 3. Seed memory items with varied ages via direct DB insert
        print(f"\n=== Seeding {len(SEED_MEMORIES)} memory items ===")
        import asyncpg

        conn = await asyncpg.connect("postgresql://postgres:postgres@localhost:5432/nicks_api")

        now = datetime.now(UTC)
        inserted = 0
        item_ids: list[str] = []

        for mem in SEED_MEMORIES:
            item_id = str(uuid7())
            created = now - timedelta(days=int(mem["age_days"]))

            await conn.execute(
                """
                INSERT INTO memory_items (id, user_id, type, text, created_at)
                VALUES ($1, $2, 'archival', $3, $4)
                ON CONFLICT DO NOTHING
                """,
                item_id,
                user_id,
                mem["text"],
                created,
            )
            item_ids.append(item_id)
            inserted += 1
            age = mem["age_days"]
            print(f"  [{age:>3}d] {str(mem['text'])[:60]}...")

        print(f"  Inserted: {inserted} items")

        # 4. Embed all items using the embedding endpoint
        print("\n=== Embedding items ===")
        embed_client = httpx.AsyncClient(base_url="http://localhost:8200", timeout=30.0)

        batch_size = 10
        embedded = 0
        for i in range(0, len(SEED_MEMORIES), batch_size):
            batch = SEED_MEMORIES[i : i + batch_size]
            texts = [str(m["text"]) for m in batch]

            resp = await embed_client.post(
                "/v1/embeddings",
                json={"input": texts, "model": "nomic-embed-text"},
            )
            if resp.status_code != 200:
                print(f"  ERROR embedding batch {i}: {resp.status_code}")
                continue

            embeddings = resp.json()["data"]
            for j, emb_data in enumerate(embeddings):
                item_id = item_ids[i + j]
                embedding = emb_data["embedding"]

                await conn.execute(
                    """
                    UPDATE memory_items
                    SET embedding = $1::vector, embedding_model = 'nomic-embed-text'
                    WHERE id = $2
                    """,
                    str(embedding),
                    item_id,
                )
                embedded += 1

        await embed_client.aclose()
        print(f"  Embedded: {embedded}/{len(SEED_MEMORIES)} items")

        # 5. Verify counts
        total = await conn.fetchval(
            "SELECT count(*) FROM memory_items WHERE user_id = $1", user_id
        )
        with_emb = await conn.fetchval(
            "SELECT count(*) FROM memory_items WHERE user_id = $1 AND embedding IS NOT NULL",
            user_id,
        )
        with_fts = await conn.fetchval(
            "SELECT count(*) FROM memory_items WHERE user_id = $1 AND fts_vector IS NOT NULL",
            user_id,
        )
        print(f"\n=== DB Stats ===")
        print(f"  Total: {total}, Embedded: {with_emb}, FTS indexed: {with_fts}")

        await conn.close()

        # 6. Test queries — send messages and check pipeline
        print("\n=== Test Queries ===")
        test_queries = [
            ("Corinthians", "Should trigger: FTS (PT) + semantic → hybrid RRF + MMR (many similar)"),
            ("programação Python", "Should trigger: hybrid + temporal decay (old vs new)"),
            ("comida favorita", "Should trigger: semantic + temporal decay (90-day items)"),
        ]

        for query, expected in test_queries:
            print(f"\n  Query: '{query}'")
            print(f"  Expected: {expected}")

            resp = await client.post(
                "/v1/messages",
                headers=user_headers,
                json={"content": query},
            )
            if resp.status_code not in (200, 201):
                print(f"  ERROR: {resp.status_code} {resp.text}")
                continue

            run_id = resp.json()["run"]["id"]

            # Wait for completion
            for _ in range(30):
                status_resp = await client.get(f"/v1/runs/{run_id}", headers=headers)
                status = status_resp.json()["status"]
                if status in ("completed", "failed"):
                    duration = status_resp.json().get("metadata", {}).get("duration_ms", "?")
                    print(f"  Status: {status} ({duration}ms)")
                    break
                await asyncio.sleep(3)
            else:
                print("  TIMEOUT waiting for run")

        print("\n=== Done! Check server logs for pipeline= entries ===")
        print("  grep 'recall_memories_found' in logs to see pipeline stages hit")


if __name__ == "__main__":
    asyncio.run(main())
