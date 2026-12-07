"""
Standalone Database Sync Script for OpsPulse B1
Usage:
    py -3.12 sync_database.py
    py -3.12 sync_database.py --schema ik_op_c00001
    py -3.12 sync_database.py --all
"""

import sys
import os
import asyncio
import argparse
import logging
from pathlib import Path
from dotenv import load_dotenv

# Ensure app is importable
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

# Load .env
env_path = BASE_DIR / "app" / ".env"
if not env_path.exists():
    env_path = BASE_DIR / ".env"
load_dotenv(dotenv_path=env_path)

from app.database.connection import init_db, get_db_pool
from app.scheduler.scheduler import sync_one_tenant, get_tenants

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger("sync_database")


async def main():
    parser = argparse.ArgumentParser(description="OpsPulse B1 - Database Sync Tool")
    parser.add_argument(
        "--schema",
        type=str,
        default=None,
        help="Specify tenant schema_id (e.g. ik_op_c00001). If omitted, prompts or syncs all."
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Sync all registered tenants in the database"
    )

    args = parser.parse_args()

    print("=" * 60)
    print(" OpsPulse B1 - Full Database Synchronization")
    print("=" * 60)

    # 1. Initialize Database Pool
    print("[1/3] Connecting to database...")
    await init_db()
    pool = await get_db_pool()

    # 2. Identify Tenants to sync
    async with pool.acquire() as conn:
        all_tenants = await get_tenants(conn)
        available_schemas = [t["schema_id"] for t in all_tenants]

    if not available_schemas:
        print("❌ No active tenant schemas found in ik_opspulse_b1.ik_config")
        return

    print(f"Found {len(available_schemas)} tenant(s): {', '.join(available_schemas)}")

    if args.schema:
        if args.schema not in available_schemas:
            print(f"❌ Error: Specified schema '{args.schema}' is not in registered tenants: {available_schemas}")
            return
        target_schemas = [args.schema]
    elif args.all or len(available_schemas) == 1:
        target_schemas = available_schemas
    else:
        print(f"Available schemas: {available_schemas}")
        print("Defaulting to syncing all schemas. (Use --schema <id> to specify a single schema)")
        target_schemas = available_schemas

    # 3. Execute Sync
    print(f"\n[2/3] Starting synchronization for: {target_schemas}")
    for schema_id in target_schemas:
        print(f"\n--- Syncing Tenant: {schema_id} ---")
        try:
            async with pool.acquire() as conn:
                await sync_one_tenant(conn, schema_id)
            print(f"✅ Master sync finished for {schema_id}")
        except Exception as e:
            print(f"❌ Sync failed for {schema_id}: {e}")

    print("\n[3/3] Synchronization completed!")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
