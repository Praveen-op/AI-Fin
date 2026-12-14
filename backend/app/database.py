"""Database abstraction supporting MongoDB (PyMongo Async) and an in-memory mock DB."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.errors import DuplicateKeyError

from app.config import settings


def new_id() -> str:
    """Generate a MongoDB-compatible 24-char hex ObjectId string."""
    return str(ObjectId())


def serialize_doc(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """Convert a MongoDB document into a JSON-serializable dict with string `id`."""
    if doc is None:
        return None
    out = dict(doc)
    raw_id = out.pop("_id", None)
    if raw_id is not None:
        out["id"] = str(raw_id)
    return out


def _get_nested(doc: dict[str, Any], key: str) -> Any:
    parts = key.split(".")
    cur: Any = doc
    for part in parts:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _matches_condition(value: Any, cond: Any) -> bool:
    if isinstance(cond, dict):
        for op, target in cond.items():
            if op == "$gte":
                if value is None or value < target:
                    return False
            elif op == "$gt":
                if value is None or value <= target:
                    return False
            elif op == "$lte":
                if value is None or value > target:
                    return False
            elif op == "$lt":
                if value is None or value >= target:
                    return False
            elif op == "$ne":
                if value == target:
                    return False
            elif op == "$in":
                if value not in target:
                    return False
            elif op == "$nin":
                if value in target:
                    return False
            elif op == "$regex":
                flags = re.IGNORECASE if "i" in cond.get("$options", "") else 0
                if value is None or not re.search(target, str(value), flags):
                    return False
            elif op == "$options":
                continue
            else:
                if value != cond:
                    return False
        return True
    return value == cond


def _matches_filter(doc: dict[str, Any], filt: dict[str, Any] | None) -> bool:
    if not filt:
        return True
    for key, cond in filt.items():
        if key == "$or":
            if not any(_matches_filter(doc, sub) for sub in cond):
                return False
        elif key == "$and":
            if not all(_matches_filter(doc, sub) for sub in cond):
                return False
        else:
            val = _get_nested(doc, key)
            if not _matches_condition(val, cond):
                return False
    return True


@dataclass
class MockInsertOneResult:
    inserted_id: Any


@dataclass
class MockUpdateResult:
    matched_count: int
    modified_count: int
    upserted_id: Any = None


@dataclass
class MockDeleteResult:
    deleted_count: int


class MockCursor:
    """Async cursor mimicking PyMongo's AsyncCursor."""

    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs
        self._sort_spec: list[tuple[str, int]] = []
        self._skip = 0
        self._limit: int | None = None

    def sort(self, key_or_list: str | list[tuple[str, int]], direction: int = ASCENDING) -> MockCursor:
        if isinstance(key_or_list, str):
            self._sort_spec = [(key_or_list, direction)]
        else:
            self._sort_spec = list(key_or_list)
        return self

    def skip(self, n: int) -> MockCursor:
        self._skip = max(0, n)
        return self

    def limit(self, n: int) -> MockCursor:
        self._limit = n if n and n > 0 else None
        return self

    async def to_list(self, length: int | None = None) -> list[dict[str, Any]]:
        docs = [copy.deepcopy(d) for d in self._docs]
        if self._sort_spec:
            for field, direction in reversed(self._sort_spec):
                reverse = direction == DESCENDING
                docs.sort(key=lambda d: (d.get(field) is None, d.get(field, "")), reverse=reverse)
        if self._skip:
            docs = docs[self._skip :]
        effective_limit = self._limit
        if length is not None and (effective_limit is None or length < effective_limit):
            effective_limit = length
        if effective_limit is not None:
            docs = docs[:effective_limit]
        return docs


class MockCollection:
    """In-memory async collection supporting core MongoDB CRUD and unique indexes."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._docs: list[dict[str, Any]] = []
        self._unique_indexes: list[list[str]] = []

    async def create_index(self, keys: str | list[tuple[str, int]], unique: bool = False, **_: Any) -> str:
        if isinstance(keys, str):
            field_names = [keys]
        else:
            field_names = [k for k, _ in keys]
        if unique and field_names not in self._unique_indexes:
            self._unique_indexes.append(field_names)
        return "_".join(field_names)

    def _check_unique(self, candidate: dict[str, Any], exclude_id: Any = None) -> None:
        for fields in self._unique_indexes:
            key_tuple = tuple(candidate.get(f) for f in fields)
            for existing in self._docs:
                if exclude_id is not None and existing.get("_id") == exclude_id:
                    continue
                if tuple(existing.get(f) for f in fields) == key_tuple:
                    raise DuplicateKeyError(f"Duplicate key on {fields}: {key_tuple}")

    async def find_one(self, filt: dict[str, Any] | None = None) -> dict[str, Any] | None:
        for doc in self._docs:
            if _matches_filter(doc, filt):
                return copy.deepcopy(doc)
        return None

    def find(self, filt: dict[str, Any] | None = None) -> MockCursor:
        matched = [d for d in self._docs if _matches_filter(d, filt)]
        return MockCursor(matched)

    async def insert_one(self, document: dict[str, Any]) -> MockInsertOneResult:
        doc = copy.deepcopy(document)
        if "_id" not in doc:
            doc["_id"] = new_id()
        self._check_unique(doc)
        self._docs.append(doc)
        return MockInsertOneResult(inserted_id=doc["_id"])

    async def update_one(
        self, filt: dict[str, Any], update: dict[str, Any], upsert: bool = False
    ) -> MockUpdateResult:
        for idx, doc in enumerate(self._docs):
            if _matches_filter(doc, filt):
                updated = copy.deepcopy(doc)
                if "$set" in update:
                    for k, v in update["$set"].items():
                        updated[k] = copy.deepcopy(v)
                if "$unset" in update:
                    for k in update["$unset"]:
                        updated.pop(k, None)
                if "$inc" in update:
                    for k, delta in update["$inc"].items():
                        updated[k] = updated.get(k, 0) + delta
                self._check_unique(updated, exclude_id=doc["_id"])
                self._docs[idx] = updated
                return MockUpdateResult(matched_count=1, modified_count=1)

        if upsert:
            new_doc: dict[str, Any] = {}
            for k, v in filt.items():
                if not k.startswith("$") and not isinstance(v, dict):
                    new_doc[k] = copy.deepcopy(v)
            if "$set" in update:
                for k, v in update["$set"].items():
                    new_doc[k] = copy.deepcopy(v)
            if "$setOnInsert" in update:
                for k, v in update["$setOnInsert"].items():
                    new_doc.setdefault(k, copy.deepcopy(v))
            if "_id" not in new_doc:
                new_doc["_id"] = new_id()
            self._check_unique(new_doc)
            self._docs.append(new_doc)
            return MockUpdateResult(matched_count=0, modified_count=0, upserted_id=new_doc["_id"])

        return MockUpdateResult(matched_count=0, modified_count=0)

    async def delete_one(self, filt: dict[str, Any]) -> MockDeleteResult:
        for idx, doc in enumerate(self._docs):
            if _matches_filter(doc, filt):
                self._docs.pop(idx)
                return MockDeleteResult(deleted_count=1)
        return MockDeleteResult(deleted_count=0)

    async def delete_many(self, filt: dict[str, Any] | None = None) -> MockDeleteResult:
        if not filt:
            count = len(self._docs)
            self._docs.clear()
            return MockDeleteResult(deleted_count=count)
        kept = [d for d in self._docs if not _matches_filter(d, filt)]
        deleted = len(self._docs) - len(kept)
        self._docs = kept
        return MockDeleteResult(deleted_count=deleted)

    async def count_documents(self, filt: dict[str, Any] | None = None) -> int:
        if not filt:
            return len(self._docs)
        return sum(1 for d in self._docs if _matches_filter(d, filt))


class MockDatabase:
    """In-memory database mapping collection names to MockCollection instances."""

    def __init__(self) -> None:
        self._collections: dict[str, MockCollection] = {}

    def __getitem__(self, name: str) -> MockCollection:
        if name not in self._collections:
            self._collections[name] = MockCollection(name)
        return self._collections[name]

    def reset(self) -> None:
        self._collections.clear()


class DatabaseManager:
    """Manages active database handle (in-memory mock or MongoDB)."""

    def __init__(self) -> None:
        self._client: AsyncMongoClient | None = None
        self._mock_db = MockDatabase()
        self._indexes_initialized = False

    @property
    def is_mock(self) -> bool:
        return settings.use_mock_db

    def get_db(self) -> Any:
        if self.is_mock:
            return self._mock_db
        if self._client is None:
            self._client = AsyncMongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000)
        return self._client[settings.mongodb_db]

    async def init_indexes(self) -> None:
        if self._indexes_initialized and not self.is_mock:
            return
        db = self.get_db()
        await db["users"].create_index("email", unique=True)
        await db["transactions"].create_index([("user_id", ASCENDING), ("date", DESCENDING)])
        await db["transactions"].create_index([("user_id", ASCENDING), ("category", ASCENDING)])
        await db["pending_confirmations"].create_index([("user_id", ASCENDING), ("status", ASCENDING)])
        await db["merchant_mappings"].create_index(
            [("user_id", ASCENDING), ("merchant_key", ASCENDING)], unique=True
        )
        await db["category_rules"].create_index([("user_id", ASCENDING), ("priority", ASCENDING)])
        await db["budgets"].create_index([("user_id", ASCENDING), ("category", ASCENDING)], unique=True)
        self._indexes_initialized = True

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None

    def reset_mock(self) -> None:
        self._mock_db.reset()
        self._indexes_initialized = False


db_manager = DatabaseManager()


async def get_db() -> Any:
    """FastAPI dependency returning the active database handle."""
    await db_manager.init_indexes()
    return db_manager.get_db()
