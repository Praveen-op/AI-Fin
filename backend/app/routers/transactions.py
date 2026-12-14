"""Milestone 2: Transaction search, filtering, update, delete, and CSV export."""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pymongo import DESCENDING

from app.database import get_db, serialize_doc
from app.schemas import TransactionUpdateRequest
from app.security import get_current_user
from app.services.extractor import normalize_merchant_key
from app.services.validator import validate_and_check_duplicates

router = APIRouter(prefix="/api/transactions", tags=["Transactions"])


def _build_transaction_query(
    user_id: str,
    q: str | None = None,
    tx_type: str | None = None,
    category: str | None = None,
    subcategory: str | None = None,
    merchant: str | None = None,
    source: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
) -> dict[str, Any]:
    query: dict[str, Any] = {"user_id": user_id}
    if tx_type in ("expense", "income"):
        query["type"] = tx_type
    if category:
        query["category"] = category
    if subcategory:
        query["subcategory"] = subcategory
    if source:
        query["source"] = source
    if merchant:
        query["merchant"] = {"$regex": re.escape(merchant), "$options": "i"}
    if start_date or end_date:
        date_filter: dict[str, Any] = {}
        if start_date:
            date_filter["$gte"] = start_date
        if end_date:
            date_filter["$lte"] = end_date
        query["date"] = date_filter
    if min_amount is not None or max_amount is not None:
        amt_filter: dict[str, Any] = {}
        if min_amount is not None:
            amt_filter["$gte"] = min_amount
        if max_amount is not None:
            amt_filter["$lte"] = max_amount
        query["amount"] = amt_filter
    if q:
        escaped = re.escape(q.strip())
        query["$or"] = [
            {"item": {"$regex": escaped, "$options": "i"}},
            {"merchant": {"$regex": escaped, "$options": "i"}},
            {"description": {"$regex": escaped, "$options": "i"}},
            {"category": {"$regex": escaped, "$options": "i"}},
            {"subcategory": {"$regex": escaped, "$options": "i"}},
        ]
    return query


@router.get("")
async def list_transactions(
    q: str | None = Query(default=None),
    type: str | None = Query(default=None),
    category: str | None = Query(default=None),
    subcategory: str | None = Query(default=None),
    merchant: str | None = Query(default=None),
    source: str | None = Query(default=None),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    min_amount: float | None = Query(default=None),
    max_amount: float | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    query = _build_transaction_query(
        user_id=current_user["id"],
        q=q,
        tx_type=type,
        category=category,
        subcategory=subcategory,
        merchant=merchant,
        source=source,
        start_date=start_date,
        end_date=end_date,
        min_amount=min_amount,
        max_amount=max_amount,
    )
    total = await db["transactions"].count_documents(query)
    docs = (
        await db["transactions"]
        .find(query)
        .sort([("date", DESCENDING), ("created_at", DESCENDING)])
        .skip(offset)
        .limit(limit)
        .to_list(length=limit)
    )
    items = [serialize_doc(d) for d in docs]
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/export/csv")
async def export_transactions_csv(
    q: str | None = Query(default=None),
    type: str | None = Query(default=None),
    category: str | None = Query(default=None),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> Response:
    query = _build_transaction_query(
        user_id=current_user["id"],
        q=q,
        tx_type=type,
        category=category,
        start_date=start_date,
        end_date=end_date,
    )
    docs = (
        await db["transactions"]
        .find(query)
        .sort([("date", DESCENDING), ("created_at", DESCENDING)])
        .to_list(length=5000)
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "ID",
            "Date",
            "Type",
            "Amount",
            "Merchant",
            "Item",
            "Category",
            "Subcategory",
            "Source",
            "Description",
        ]
    )
    for d in docs:
        s = serialize_doc(d) or {}
        writer.writerow(
            [
                s.get("id", ""),
                s.get("date", ""),
                s.get("type", ""),
                f"{float(s.get('amount', 0)):.2f}",
                s.get("merchant", ""),
                s.get("item", ""),
                s.get("category", ""),
                s.get("subcategory", ""),
                s.get("source", ""),
                s.get("description", ""),
            ]
        )

    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="fintrack_transactions.csv"'},
    )


@router.patch("/{tx_id}")
async def update_transaction(
    tx_id: str,
    payload: TransactionUpdateRequest,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    existing = await db["transactions"].find_one({"_id": tx_id, "user_id": current_user["id"]})
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transaction not found.",
        )

    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if "merchant" in updates:
        updates["merchant"] = updates["merchant"].strip()
        updates["merchant_key"] = normalize_merchant_key(updates["merchant"])
    if "amount" in updates:
        updates["amount"] = round(float(updates["amount"]), 2)

    merged = {**existing, **updates}
    validation = await validate_and_check_duplicates(
        db, current_user["id"], merged, exclude_transaction_id=tx_id
    )
    if not validation["is_valid"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="; ".join(validation["errors"]),
        )

    updates["updated_at"] = datetime.now(timezone.utc).isoformat()
    await db["transactions"].update_one({"_id": tx_id}, {"$set": updates})
    updated = await db["transactions"].find_one({"_id": tx_id})
    return serialize_doc(updated) or {}


@router.delete("/{tx_id}")
async def delete_transaction(
    tx_id: str,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    res = await db["transactions"].delete_one({"_id": tx_id, "user_id": current_user["id"]})
    if res.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transaction not found.",
        )
    return {"deleted": True, "id": tx_id}
