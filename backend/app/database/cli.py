import asyncio
import sys

from app.database.schema_sync import ensure_v1_1_schema
from app.database.session import AsyncSessionLocal, Base, async_engine
from app.database.seed import seed_database


async def init_and_seed() -> None:
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(ensure_v1_1_schema)
    async with AsyncSessionLocal() as session:
        result = await seed_database(session)
        print(f"[NEUAURA DB] Initialized & seeded: {result}")


async def seed_only() -> None:
    async with AsyncSessionLocal() as session:
        result = await seed_database(session)
        print(f"[NEUAURA DB] Seeded: {result}")


def main() -> None:
    action = sys.argv[1] if len(sys.argv) > 1 else "init"
    if action == "init":
        asyncio.run(init_and_seed())
    elif action == "seed":
        asyncio.run(seed_only())
    else:
        print(f"Unknown command: {action}. Use init | seed")
        sys.exit(1)


if __name__ == "__main__":
    main()
