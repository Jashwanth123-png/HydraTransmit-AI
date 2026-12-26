"""Async MongoDB Atlas client and schema/index initializer using PyMongo AsyncMongoClient."""

from __future__ import annotations

import logging
from typing import Any

from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import CollectionInvalid, OperationFailure

from app.config import get_settings
from app.db.schemas import COLLECTION_INDEXES, COLLECTION_VALIDATORS, REQUIRED_COLLECTIONS

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Manages lifecycle of PyMongo's native AsyncMongoClient."""

    def __init__(self) -> None:
        self.client: AsyncMongoClient | None = None
        self.db: AsyncDatabase | None = None

    async def connect(self, uri: str | None = None, db_name: str | None = None) -> AsyncDatabase:
        """Connect to MongoDB using AsyncMongoClient and ensure schemas/indexes."""
        settings = get_settings()
        resolved_uri = (uri if uri is not None else settings.mongodb_uri).strip()
        resolved_db = (db_name if db_name is not None else settings.mongodb_db).strip() or "hydratransit_ai"

        if not resolved_uri:
            raise RuntimeError("MONGODB_URI is not configured in environment variables.")

        self.client = AsyncMongoClient(
            resolved_uri,
            serverSelectionTimeoutMS=8000,
            connectTimeoutMS=8000,
        )
        self.db = self.client[resolved_db]
        await self.db.command("ping")
        await ensure_collections_and_indexes(self.db)
        return self.db

    async def close(self) -> None:
        """Close the AsyncMongoClient cleanly."""
        if self.client is not None:
            await self.client.close()
            self.client = None
            self.db = None

    async def ping(self) -> bool:
        """Return True if database responds to ping."""
        if self.db is None:
            return False
        try:
            await self.db.command("ping")
            return True
        except Exception:
            return False


db_manager = DatabaseManager()


async def ensure_collections_and_indexes(db: Any) -> dict[str, list[str]]:
    """Create collections with $jsonSchema validation (or apply collMod) and create all indexes."""
    existing = set(await db.list_collection_names())
    created_indexes: dict[str, list[str]] = {}

    for name in REQUIRED_COLLECTIONS:
        validator = COLLECTION_VALIDATORS[name]
        if name not in existing:
            try:
                await db.create_collection(
                    name,
                    validator=validator,
                    validationLevel="strict",
                    validationAction="error",
                )
            except CollectionInvalid:
                pass
        else:
            try:
                await db.command(
                    {
                        "collMod": name,
                        "validator": validator,
                        "validationLevel": "strict",
                        "validationAction": "error",
                    }
                )
            except OperationFailure as exc:
                logger.warning("Could not collMod validator for %s: %s", name, exc)

        indexes = COLLECTION_INDEXES.get(name, [])
        if indexes:
            created = await db[name].create_indexes(indexes)
            created_indexes[name] = list(created)
        else:
            created_indexes[name] = []

    return created_indexes


async def get_db() -> AsyncDatabase:
    """FastAPI dependency returning active database instance."""
    if db_manager.db is None:
        raise RuntimeError("Database connection is not initialized.")
    return db_manager.db
