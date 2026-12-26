"""High-fidelity async in-memory MongoDB test harness supporting $jsonSchema, unique indexes, and 2dsphere."""

from __future__ import annotations

import copy
import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pymongo import UpdateOne
from pymongo.errors import CollectionInvalid, DuplicateKeyError, WriteError


def _haversine_meters(lng1: float, lat1: float, lng2: float, lat2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _check_bson_type(value: Any, expected: str | list[str]) -> bool:
    types = expected if isinstance(expected, list) else [expected]
    for t in types:
        if t == "string" and isinstance(value, str):
            return True
        if t == "bool" and isinstance(value, bool):
            return True
        if t == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
            return True
        if t in ("int", "long") and isinstance(value, int) and not isinstance(value, bool):
            return True
        if t == "double" and isinstance(value, (int, float)) and not isinstance(value, bool):
            return True
        if t == "object" and isinstance(value, dict):
            return True
        if t == "array" and isinstance(value, list):
            return True
        if t == "null" and value is None:
            return True
        if t == "date" and isinstance(value, datetime):
            return True
    return False


def _validate_json_schema(doc: dict[str, Any], schema: dict[str, Any], path: str = "$") -> None:
    if "bsonType" in schema and not _check_bson_type(doc, schema["bsonType"]):
        raise WriteError(f"Document failed validation at {path}: expected {schema['bsonType']}", code=121)
    if "enum" in schema and doc not in schema["enum"]:
        raise WriteError(f"Document failed validation at {path}: {doc!r} not in {schema['enum']}", code=121)
    if isinstance(doc, str) and "minLength" in schema and len(doc) < schema["minLength"]:
        raise WriteError(f"Document failed validation at {path}: minLength {schema['minLength']}", code=121)
    if isinstance(doc, str) and "maxLength" in schema and len(doc) > schema["maxLength"]:
        raise WriteError(f"Document failed validation at {path}: maxLength {schema['maxLength']}", code=121)
    if isinstance(doc, (int, float)) and not isinstance(doc, bool):
        if "minimum" in schema and doc < schema["minimum"]:
            raise WriteError(f"Document failed validation at {path}: minimum {schema['minimum']}", code=121)
        if "maximum" in schema and doc > schema["maximum"]:
            raise WriteError(f"Document failed validation at {path}: maximum {schema['maximum']}", code=121)
    if isinstance(doc, dict):
        for req in schema.get("required", []):
            if req not in doc:
                raise WriteError(f"Document failed validation at {path}: missing required field '{req}'", code=121)
        props = schema.get("properties", {})
        for k, v in doc.items():
            if k in props:
                _validate_json_schema(v, props[k], f"{path}.{k}")
    if isinstance(doc, list):
        if "minItems" in schema and len(doc) < schema["minItems"]:
            raise WriteError(f"Document failed validation at {path}: minItems {schema['minItems']}", code=121)
        if "maxItems" in schema and len(doc) > schema["maxItems"]:
            raise WriteError(f"Document failed validation at {path}: maxItems {schema['maxItems']}", code=121)
        if "items" in schema:
            for idx, item in enumerate(doc):
                _validate_json_schema(item, schema["items"], f"{path}[{idx}]")


def _get_nested(doc: dict[str, Any], dotted_key: str) -> Any:
    curr: Any = doc
    for part in dotted_key.split("."):
        if isinstance(curr, dict) and part in curr:
            curr = curr[part]
        else:
            return None
    return curr


def _match_filter(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    for key, cond in query.items():
        if key == "$or":
            if not any(_match_filter(doc, sub) for sub in cond):
                return False
            continue
        if key == "$and":
            if not all(_match_filter(doc, sub) for sub in cond):
                return False
            continue
        val = _get_nested(doc, key)
        if isinstance(cond, dict):
            for op, target in cond.items():
                if op == "$in":
                    if isinstance(val, list):
                        if not any(v in target for v in val):
                            return False
                    elif val not in target:
                        return False
                elif op == "$nin":
                    if isinstance(val, list):
                        if any(v in target for v in val):
                            return False
                    elif val in target:
                        return False
                elif op == "$ne":
                    if val == target:
                        return False
                elif op == "$gte":
                    if val is None or val < target:
                        return False
                elif op == "$lte":
                    if val is None or val > target:
                        return False
                elif op == "$regex":
                    flags = re.IGNORECASE if "i" in cond.get("$options", "") else 0
                    if isinstance(val, list):
                        if not any(isinstance(x, str) and re.search(target, x, flags) for x in val):
                            return False
                    elif not isinstance(val, str) or not re.search(target, val, flags):
                        return False
                elif op == "$options":
                    continue
                elif op == "$near":
                    geom = target["$geometry"]
                    max_dist = target.get("$maxDistance", float("inf"))
                    if not isinstance(val, dict) or "coordinates" not in val:
                        return False
                    dist = _haversine_meters(
                        geom["coordinates"][0],
                        geom["coordinates"][1],
                        val["coordinates"][0],
                        val["coordinates"][1],
                    )
                    if dist > max_dist:
                        return False
                else:
                    raise NotImplementedError(f"Operator {op} not implemented in test harness")
        else:
            if isinstance(val, list):
                if cond not in val:
                    return False
            elif val != cond:
                return False
    return True


@dataclass
class _BulkResult:
    upserted_count: int = 0
    matched_count: int = 0
    modified_count: int = 0


@dataclass
class _InsertResult:
    inserted_id: Any


@dataclass
class _UpdateResult:
    matched_count: int
    modified_count: int
    upserted_id: Any = None


@dataclass
class _DeleteResult:
    deleted_count: int


class InMemoryCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs
        self._limit: int | None = None

    def sort(self, key_or_list: Any, direction: int = 1) -> InMemoryCursor:
        pairs = key_or_list if isinstance(key_or_list, list) else [(key_or_list, direction)]
        for field, order in reversed(pairs):
            self._docs.sort(key=lambda d: _get_nested(d, field) or "", reverse=(order < 0))
        return self

    def limit(self, n: int) -> InMemoryCursor:
        self._limit = n
        return self

    async def to_list(self, length: int | None = None) -> list[dict[str, Any]]:
        cap = self._limit if self._limit is not None else length
        items = self._docs[:cap] if cap is not None else self._docs
        return [copy.deepcopy(d) for d in items]

    def __aiter__(self):
        self._idx = 0
        self._items = self._docs[: self._limit] if self._limit is not None else self._docs
        return self

    async def __anext__(self) -> dict[str, Any]:
        if self._idx >= len(self._items):
            raise StopAsyncIteration
        item = copy.deepcopy(self._items[self._idx])
        self._idx += 1
        return item


class InMemoryCollection:
    def __init__(self, name: str, validator: dict | None = None) -> None:
        self.name = name
        self.validator = validator
        self.docs: list[dict[str, Any]] = []
        self.indexes: dict[str, dict[str, Any]] = {"_id_": {"key": [("_id", 1)], "unique": True}}
        self._seq = 0

    def _validate(self, doc: dict[str, Any]) -> None:
        if self.validator and "$jsonSchema" in self.validator:
            _validate_json_schema(doc, self.validator["$jsonSchema"])

    def _check_unique(self, candidate: dict[str, Any], ignore_idx: int | None = None) -> None:
        for idx_meta in self.indexes.values():
            if not idx_meta.get("unique"):
                continue
            fields = [f for f, _ in idx_meta["key"]]
            if fields == ["_id"]:
                continue
            cand_key = tuple(_get_nested(candidate, f) for f in fields)
            for i, existing in enumerate(self.docs):
                if ignore_idx is not None and i == ignore_idx:
                    continue
                if tuple(_get_nested(existing, f) for f in fields) == cand_key:
                    raise DuplicateKeyError(f"Duplicate key for {fields}: {cand_key}")

    async def create_indexes(self, index_models: list[Any]) -> list[str]:
        names: list[str] = []
        for model in index_models:
            doc = model.document
            name = doc["name"]
            self.indexes[name] = {
                "key": list(doc["key"].items()),
                "unique": bool(doc.get("unique", False)),
            }
            names.append(name)
        return names

    async def index_information(self) -> dict[str, Any]:
        return copy.deepcopy(self.indexes)

    async def insert_one(self, document: dict[str, Any]) -> _InsertResult:
        doc = copy.deepcopy(document)
        if "_id" not in doc:
            self._seq += 1
            doc["_id"] = f"{self.name}_{self._seq}"
        self._validate(doc)
        self._check_unique(doc)
        self.docs.append(doc)
        return _InsertResult(inserted_id=doc["_id"])

    async def find_one(self, query: dict[str, Any] | None = None, projection: dict[str, int] | None = None) -> dict[str, Any] | None:
        q = query or {}
        for d in self.docs:
            if _match_filter(d, q):
                return self._apply_projection(copy.deepcopy(d), projection)
        return None

    def find(self, query: dict[str, Any] | None = None, projection: dict[str, int] | None = None) -> InMemoryCursor:
        q = query or {}
        matched = [self._apply_projection(copy.deepcopy(d), projection) for d in self.docs if _match_filter(d, q)]
        if "$near" in str(q):
            near_target = self._extract_near(q)
            if near_target:
                lng, lat = near_target
                matched.sort(
                    key=lambda d: _haversine_meters(
                        lng, lat, d["location"]["coordinates"][0], d["location"]["coordinates"][1]
                    )
                )
        return InMemoryCursor(matched)

    @staticmethod
    def _extract_near(query: dict[str, Any]) -> tuple[float, float] | None:
        loc = query.get("location")
        if isinstance(loc, dict) and "$near" in loc:
            coords = loc["$near"]["$geometry"]["coordinates"]
            return coords[0], coords[1]
        return None

    @staticmethod
    def _apply_projection(doc: dict[str, Any], projection: dict[str, int] | None) -> dict[str, Any]:
        if not projection:
            return doc
        if projection.get("_id") == 0:
            doc.pop("_id", None)
        return doc

    async def update_one(self, query: dict[str, Any], update: dict[str, Any], upsert: bool = False) -> _UpdateResult:
        for i, existing in enumerate(self.docs):
            if _match_filter(existing, query):
                updated = copy.deepcopy(existing)
                if "$set" in update:
                    updated.update(copy.deepcopy(update["$set"]))
                self._validate(updated)
                self._check_unique(updated, ignore_idx=i)
                modified = int(updated != existing)
                self.docs[i] = updated
                return _UpdateResult(matched_count=1, modified_count=modified)

        if upsert:
            new_doc = copy.deepcopy(query)
            if "$set" in update:
                new_doc.update(copy.deepcopy(update["$set"]))
            self._seq += 1
            new_doc.setdefault("_id", f"{self.name}_{self._seq}")
            self._validate(new_doc)
            self._check_unique(new_doc)
            self.docs.append(new_doc)
            return _UpdateResult(matched_count=0, modified_count=0, upserted_id=new_doc["_id"])

        return _UpdateResult(matched_count=0, modified_count=0)

    async def update_many(self, query: dict[str, Any], update: dict[str, Any]) -> _UpdateResult:
        matched = 0
        modified = 0
        for i, existing in enumerate(self.docs):
            if _match_filter(existing, query):
                matched += 1
                updated = copy.deepcopy(existing)
                if "$set" in update:
                    updated.update(copy.deepcopy(update["$set"]))
                self._validate(updated)
                self._check_unique(updated, ignore_idx=i)
                if updated != existing:
                    modified += 1
                self.docs[i] = updated
        return _UpdateResult(matched_count=matched, modified_count=modified)

    async def delete_one(self, query: dict[str, Any]) -> _DeleteResult:
        for i, existing in enumerate(self.docs):
            if _match_filter(existing, query):
                self.docs.pop(i)
                return _DeleteResult(deleted_count=1)
        return _DeleteResult(deleted_count=0)

    async def delete_many(self, query: dict[str, Any]) -> _DeleteResult:
        before = len(self.docs)
        self.docs = [d for d in self.docs if not _match_filter(d, query)]
        return _DeleteResult(deleted_count=before - len(self.docs))

    async def count_documents(self, query: dict[str, Any] | None = None) -> int:
        q = query or {}
        return sum(1 for d in self.docs if _match_filter(d, q))

    async def bulk_write(self, operations: list[Any], ordered: bool = True) -> _BulkResult:
        result = _BulkResult()
        for op in operations:
            if isinstance(op, UpdateOne):
                res = await self.update_one(op._filter, op._doc, upsert=op._upsert)
                if res.upserted_id is not None:
                    result.upserted_count += 1
                else:
                    result.matched_count += res.matched_count
                    result.modified_count += res.modified_count
            else:
                raise NotImplementedError(f"Unsupported bulk operation: {type(op)}")
        return result


class InMemoryAsyncDatabase:
    """Drop-in async test double for pymongo.asynchronous.database.AsyncDatabase."""

    def __init__(self) -> None:
        self._collections: dict[str, InMemoryCollection] = {}

    def __getitem__(self, name: str) -> InMemoryCollection:
        if name not in self._collections:
            self._collections[name] = InMemoryCollection(name)
        return self._collections[name]

    async def list_collection_names(self) -> list[str]:
        return list(self._collections.keys())

    async def create_collection(self, name: str, **kwargs: Any) -> InMemoryCollection:
        if name in self._collections:
            raise CollectionInvalid(f"Collection {name} already exists")
        self._collections[name] = InMemoryCollection(name, validator=kwargs.get("validator"))
        return self._collections[name]

    async def command(self, cmd: Any) -> dict[str, Any]:
        if cmd == "ping":
            return {"ok": 1.0}
        if isinstance(cmd, dict) and "collMod" in cmd:
            name = cmd["collMod"]
            if name in self._collections:
                self._collections[name].validator = cmd.get("validator")
            return {"ok": 1.0}
        return {"ok": 1.0}
