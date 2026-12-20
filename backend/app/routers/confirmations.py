"""Milestone 6: Confirmation queue review, approve, reject, and batch approve-all."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo import DESCENDING

from app.database import get_db, serialize_doc
from app.schemas import ConfirmationApproveRequest, TransactionUpdateRequest
from app.security import get_current_user
from app.services.classifier import normalize_merchant_key
from app.services.orchestrator import approve_confirmation_item
from app.services.validator import validate_and_check_duplicates

router = APIRouter(prefix="/api/confirmations", tags=["Confirmations"])


@router.get("")
async def list_confirmations(
    status_filter: str = Query(default="pending", alias="status"),
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    query: dict[str, Any] = {"user_id": current_user["id"]}
    if status_filter != "all":
        query["status"] = status_filter
    docs = (
        await db["pending_confirmations"]
        .find(query)
        .sort("created_at", DESCENDING)
        .to_list(length=200)
    )
    items = [serialize_doc(d) for d in docs]
    return {"items": items, "total": len(items)}


@router.post("/approve-all")
async def approve_all_confirmations(
    save_merchant_mapping: bool = True,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    pending = (
        await db["pending_confirmations"]
        .find({"user_id": current_user["id"], "status": "pending"})
        .to_list(length=500)
    )
    approved: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for item in pending:
        conf_id = str(item["_id"])
        try:
            res = await approve_confirmation_item(
                db,
                current_user["id"],
                conf_id,
                overrides=None,
                save_merchant_mapping=save_merchant_mapping,
            )
            approved.append(res["transaction"])
        except HTTPException as exc:
            skipped.append({"id": conf_id, "reason": exc.detail})

    return {
        "approved_count": len(approved),
        "skipped_count": len(skipped),
        "approved_transactions": approved,
        "skipped": skipped,
    }


@router.post("/{confirmation_id}/approve")
async def approve_confirmation(
    confirmation_id: str,
    payload: ConfirmationApproveRequest | None = None,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    overrides = payload.model_dump() if payload else {}
    save_map = overrides.pop("save_merchant_mapping", True)
    return await approve_confirmation_item(
        db,
        current_user["id"],
        confirmation_id,
        overrides=overrides,
        save_merchant_mapping=bool(save_map),
    )


@router.patch("/{confirmation_id}")
async def update_pending_confirmation(
    confirmation_id: str,
    payload: TransactionUpdateRequest,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    conf = await db["pending_confirmations"].find_one(
        {"_id": confirmation_id, "user_id": current_user["id"]}
    )
    if not conf:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pending confirmation not found.",
        )
    if conf.get("status") != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Confirmation is already {conf.get('status')}.",
        )

    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if "merchant" in updates:
        updates["merchant"] = updates["merchant"].strip()
        updates["merchant_key"] = normalize_merchant_key(updates["merchant"])
    if "amount" in updates:
        updates["amount"] = round(float(updates["amount"]), 2)

    merged = {**conf, **updates}
    validation = await validate_and_check_duplicates(db, current_user["id"], merged)
    if not validation["is_valid"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="; ".join(validation["errors"]),
        )

    updates["errors"] = validation["errors"]
    updates["warnings"] = validation["warnings"]
    updates["duplicates"] = validation["duplicates"]
    updates["updated_at"] = datetime.now(timezone.utc).isoformat()
    await db["pending_confirmations"].update_one({"_id": confirmation_id}, {"$set": updates})
    updated = await db["pending_confirmations"].find_one({"_id": confirmation_id})
    return serialize_doc(updated) or {}


@router.post("/{confirmation_id}/reject")
async def reject_confirmation(
    confirmation_id: str,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    conf = await db["pending_confirmations"].find_one(
        {"_id": confirmation_id, "user_id": current_user["id"]}
    )
    if not conf:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pending confirmation not found.",
        )
    if conf.get("status") != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Confirmation is already {conf.get('status')}.",
        )

    now = datetime.now(timezone.utc).isoformat()
    await db["pending_confirmations"].update_one(
        {"_id": confirmation_id},
        {"$set": {"status": "rejected", "reviewed_at": now}},
    )
    return {"rejected": True, "id": confirmation_id}
