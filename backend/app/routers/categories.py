"""Milestone 3: Categories, merchant mappings, custom rules, and classifier dry-run."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo import ASCENDING

from app.database import get_db, new_id, serialize_doc
from app.schemas import CategoryRuleCreate, CategoryTestRequest, MerchantMappingCreate
from app.security import get_current_user
from app.services.classifier import CATEGORIES_CATALOG, DEFAULT_MERCHANTS, classify_transaction
from app.services.extractor import extract_transaction_fields
from app.services.orchestrator import upsert_merchant_mapping

router = APIRouter(prefix="/api/categories", tags=["Categories"])


@router.get("")
async def list_categories(
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    merchants = (
        await db["merchant_mappings"]
        .find({"user_id": current_user["id"]})
        .sort("merchant_key", ASCENDING)
        .to_list(length=500)
    )
    rules = (
        await db["category_rules"]
        .find({"user_id": current_user["id"]})
        .sort("priority", ASCENDING)
        .to_list(length=500)
    )
    return {
        "categories": CATEGORIES_CATALOG,
        "default_merchant_count": len(DEFAULT_MERCHANTS),
        "user_merchants": [serialize_doc(m) for m in merchants],
        "user_rules": [serialize_doc(r) for r in rules],
    }


@router.get("/merchants")
async def list_merchant_mappings(
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    docs = (
        await db["merchant_mappings"]
        .find({"user_id": current_user["id"]})
        .sort("merchant_key", ASCENDING)
        .to_list(length=500)
    )
    return [serialize_doc(d) for d in docs if d]


@router.post("/merchants", status_code=status.HTTP_201_CREATED)
async def create_merchant_mapping(
    payload: MerchantMappingCreate,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    saved = await upsert_merchant_mapping(
        db,
        current_user["id"],
        payload.merchant,
        payload.category,
        payload.subcategory,
    )
    if not saved:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Merchant name produced an empty key.",
        )
    return saved


@router.delete("/merchants/{mapping_id}")
async def delete_merchant_mapping(
    mapping_id: str,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    res = await db["merchant_mappings"].delete_one(
        {"_id": mapping_id, "user_id": current_user["id"]}
    )
    if res.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Merchant mapping not found.",
        )
    return {"deleted": True, "id": mapping_id}


@router.get("/rules")
async def list_category_rules(
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    docs = (
        await db["category_rules"]
        .find({"user_id": current_user["id"]})
        .sort("priority", ASCENDING)
        .to_list(length=500)
    )
    return [serialize_doc(d) for d in docs if d]


@router.post("/rules", status_code=status.HTTP_201_CREATED)
async def create_category_rule(
    payload: CategoryRuleCreate,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    doc = {
        "_id": new_id(),
        "user_id": current_user["id"],
        "name": payload.name.strip(),
        "pattern": payload.pattern.strip(),
        "is_regex": payload.is_regex,
        "match_field": payload.match_field,
        "category": payload.category.strip(),
        "subcategory": payload.subcategory.strip() or "General",
        "transaction_type": payload.transaction_type,
        "priority": payload.priority,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db["category_rules"].insert_one(doc)
    return serialize_doc(doc) or {}


@router.delete("/rules/{rule_id}")
async def delete_category_rule(
    rule_id: str,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    res = await db["category_rules"].delete_one({"_id": rule_id, "user_id": current_user["id"]})
    if res.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Category rule not found.",
        )
    return {"deleted": True, "id": rule_id}


@router.post("/test")
async def test_classification(
    payload: CategoryTestRequest,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    extracted = extract_transaction_fields(
        source="test",
        raw_text=payload.text,
        payload={
            "type": payload.type,
            "merchant": payload.merchant,
            "item": payload.item,
            "description": payload.description or payload.text,
            "amount": payload.amount,
            "category": payload.category_override,
            "subcategory": payload.subcategory_override,
        },
        default_type=payload.type,
    )
    classification = await classify_transaction(db, current_user["id"], extracted)
    return {
        "extracted": extracted,
        "classification": classification,
    }
