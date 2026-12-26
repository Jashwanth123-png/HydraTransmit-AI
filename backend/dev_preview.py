"""Local development preview launcher using seeded in-memory MongoDB with persistent local user store."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any
import uvicorn

from app.config import get_settings
from app.db.client import db_manager, get_db
from app.db.seed import seed_database
from app.main import app
from tests.in_memory_db import InMemoryAsyncDatabase

PERSISTED_COLLECTIONS = ("users", "admins", "journeys", "checklists", "reminders", "feedback")
STORE_PATH = Path(__file__).resolve().parent / ".local_store.json"


def _save_store(db: InMemoryAsyncDatabase) -> None:
    payload: dict[str, list[dict[str, Any]]] = {}
    for name in PERSISTED_COLLECTIONS:
        coll = db._collections.get(name)
        if coll is not None:
            payload[name] = coll.docs
    tmp_path = STORE_PATH.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    tmp_path.replace(STORE_PATH)


def _load_store(db: InMemoryAsyncDatabase) -> None:
    if not STORE_PATH.exists():
        return
    try:
        payload = json.loads(STORE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return
    if not isinstance(payload, dict):
        return
    for name in PERSISTED_COLLECTIONS:
        docs = payload.get(name)
        if isinstance(docs, list):
            coll = db[name]
            coll.docs = docs
            coll._seq = len(docs)


def _attach_persistence(db: InMemoryAsyncDatabase) -> None:
    for name in PERSISTED_COLLECTIONS:
        coll = db[name]
        orig_insert = coll.insert_one
        orig_update = coll.update_one
        orig_delete_one = coll.delete_one
        orig_delete_many = coll.delete_many

        async def _insert_one(doc: dict[str, Any], _fn=orig_insert):
            res = await _fn(doc)
            _save_store(db)
            return res

        async def _update_one(query: dict[str, Any], update: dict[str, Any], upsert: bool = False, _fn=orig_update):
            res = await _fn(query, update, upsert=upsert)
            _save_store(db)
            return res

        async def _delete_one(query: dict[str, Any], _fn=orig_delete_one):
            res = await _fn(query)
            _save_store(db)
            return res

        async def _delete_many(query: dict[str, Any], _fn=orig_delete_many):
            res = await _fn(query)
            _save_store(db)
            return res

        coll.insert_one = _insert_one  # type: ignore[method-assign]
        coll.update_one = _update_one  # type: ignore[method-assign]
        coll.delete_one = _delete_one  # type: ignore[method-assign]
        coll.delete_many = _delete_many  # type: ignore[method-assign]


async def _init_preview_db() -> None:
    settings = get_settings()
    if settings.mongodb_uri:
        db = await db_manager.connect()
        if await db["stops"].count_documents({"city_id": "hyderabad"}) == 0:
            await seed_database(db)
        return

    mem_db = InMemoryAsyncDatabase()
    await seed_database(mem_db)
    _load_store(mem_db)
    _attach_persistence(mem_db)
    db_manager.db = mem_db

    async def _override_db():
        return mem_db

    app.dependency_overrides[get_db] = _override_db


def main() -> None:
    asyncio.run(_init_preview_db())
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    main()
