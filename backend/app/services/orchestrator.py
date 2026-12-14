"""Stage 4: Pipeline orchestrator and confirmation queue persistence."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status

from app.database import new_id, serialize_doc
from app.services.classifier import classify_transaction
from app.services.extractor import extract_transaction_fields, normalize_merchant_key
from app.services.validator import validate_and_check_duplicates


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def run_unified_pipeline(
    db: Any,
    user_id: str,
    *,
    source: str,
    raw_text: str = "",
    payload: dict[str, Any] | None = None,
    default_type: str = "expense",
    auto_confirm: bool = False,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Execute the 4-stage Unified Transaction Pipeline:
      1. Extract & normalize
      2. Classify
      3. Validate & check duplicates
      4. Persist as confirmed transaction (if auto_confirm & valid) or pending confirmation
    """
    extracted = extract_transaction_fields(
        source=source,
        raw_text=raw_text,
        payload=payload,
        default_type=default_type,
    )
    classified = await classify_transaction(db, user_id, extracted)

    candidate = {
        "type": extracted["type"],
        "amount": extracted["amount"],
        "item": extracted["item"],
        "merchant": extracted["merchant"],
        "merchant_key": extracted["merchant_key"],
        "date": extracted["date"],
        "description": extracted["description"],
        "category": classified["category"],
        "subcategory": classified["subcategory"],
        "confidence": classified["confidence"],
        "classification_source": classified["classification_source"],
        "matched_rule": classified["matched_rule"],
        "source": source,
    }

    validation = await validate_and_check_duplicates(db, user_id, candidate)
    if metadata and metadata.get("ocr_note"):
        validation["warnings"].insert(0, str(metadata["ocr_note"]))

    if auto_confirm and validation["is_valid"]:
        now = _utc_now_iso()
        tx_doc = {
            "_id": new_id(),
            "user_id": user_id,
            "type": candidate["type"],
            "amount": round(float(candidate["amount"]), 2),
            "item": candidate["item"],
            "merchant": candidate["merchant"],
            "merchant_key": candidate["merchant_key"],
            "date": candidate["date"],
            "description": candidate["description"],
            "category": candidate["category"],
            "subcategory": candidate["subcategory"],
            "confidence": candidate["confidence"],
            "classification_source": candidate["classification_source"],
            "source": source,
            "warnings": validation["warnings"],
            "duplicates": validation["duplicates"],
            "created_at": now,
            "updated_at": now,
        }
        await db["transactions"].insert_one(tx_doc)
        return {
            "status": "confirmed",
            "transaction": serialize_doc(tx_doc),
            "confirmation": None,
            "validation": validation,
        }

    now = _utc_now_iso()
    conf_doc = {
        "_id": new_id(),
        "user_id": user_id,
        "status": "pending",
        "source": source,
        "raw_text": raw_text,
        "metadata": metadata or {},
        "type": candidate["type"],
        "amount": candidate["amount"],
        "item": candidate["item"],
        "merchant": candidate["merchant"],
        "merchant_key": candidate["merchant_key"],
        "date": candidate["date"],
        "description": candidate["description"],
        "category": candidate["category"],
        "subcategory": candidate["subcategory"],
        "confidence": candidate["confidence"],
        "classification_source": candidate["classification_source"],
        "matched_rule": candidate["matched_rule"],
        "errors": validation["errors"],
        "warnings": validation["warnings"],
        "duplicates": validation["duplicates"],
        "created_at": now,
        "reviewed_at": None,
    }
    await db["pending_confirmations"].insert_one(conf_doc)
    return {
        "status": "pending_confirmation",
        "transaction": None,
        "confirmation": serialize_doc(conf_doc),
        "validation": validation,
    }


async def upsert_merchant_mapping(
    db: Any,
    user_id: str,
    merchant: str,
    category: str,
    subcategory: str = "General",
) -> dict[str, Any] | None:
    """Create or update a user's merchant -> category mapping."""
    merchant_key = normalize_merchant_key(merchant)
    if not merchant_key:
        return None
    now = _utc_now_iso()
    existing = await db["merchant_mappings"].find_one(
        {"user_id": user_id, "merchant_key": merchant_key}
    )
    if existing:
        await db["merchant_mappings"].update_one(
            {"_id": existing["_id"]},
            {
                "$set": {
                    "merchant_name": merchant.strip(),
                    "category": category,
                    "subcategory": subcategory or "General",
                    "updated_at": now,
                }
            },
        )
        updated = await db["merchant_mappings"].find_one({"_id": existing["_id"]})
        return serialize_doc(updated)

    doc = {
        "_id": new_id(),
        "user_id": user_id,
        "merchant_key": merchant_key,
        "merchant_name": merchant.strip(),
        "category": category,
        "subcategory": subcategory or "General",
        "created_at": now,
        "updated_at": now,
    }
    await db["merchant_mappings"].insert_one(doc)
    return serialize_doc(doc)


async def approve_confirmation_item(
    db: Any,
    user_id: str,
    confirmation_id: str,
    overrides: dict[str, Any] | None = None,
    save_merchant_mapping: bool = True,
) -> dict[str, Any]:
    """Apply optional edits, validate, optionally learn merchant mapping, and promote to transactions."""
    conf = await db["pending_confirmations"].find_one(
        {"_id": confirmation_id, "user_id": user_id}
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

    edits = {k: v for k, v in (overrides or {}).items() if v is not None}
    tx_type = edits.get("type", conf.get("type", "expense"))
    amount = edits.get("amount", conf.get("amount", 0.0))
    item = str(edits.get("item", conf.get("item", ""))).strip()
    merchant = str(edits.get("merchant", conf.get("merchant", ""))).strip()
    merchant_key = normalize_merchant_key(merchant)
    tx_date = str(edits.get("date", conf.get("date", ""))).strip()
    description = str(edits.get("description", conf.get("description", ""))).strip()
    category = str(edits.get("category", conf.get("category", "Uncategorized"))).strip()
    subcategory = str(edits.get("subcategory", conf.get("subcategory", "General"))).strip()

    candidate = {
        "type": tx_type,
        "amount": amount,
        "item": item,
        "merchant": merchant,
        "merchant_key": merchant_key,
        "date": tx_date,
        "description": description,
        "category": category,
        "subcategory": subcategory,
        "confidence": 1.0 if "category" in edits else conf.get("confidence", 0.8),
    }

    validation = await validate_and_check_duplicates(db, user_id, candidate)
    if not validation["is_valid"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="; ".join(validation["errors"]),
        )

    # Auto-save merchant mapping if merchant is present and mapping requested
    learned_mapping = None
    if save_merchant_mapping and merchant_key and category and category != "Uncategorized":
        learned_mapping = await upsert_merchant_mapping(db, user_id, merchant, category, subcategory)

    now = _utc_now_iso()
    tx_doc = {
        "_id": new_id(),
        "user_id": user_id,
        "type": tx_type,
        "amount": round(float(amount), 2),
        "item": item or (f"Purchase at {merchant}" if merchant else "Transaction"),
        "merchant": merchant,
        "merchant_key": merchant_key,
        "date": tx_date,
        "description": description,
        "category": category,
        "subcategory": subcategory or "General",
        "confidence": 1.0 if "category" in edits else conf.get("confidence", 0.8),
        "classification_source": "user_confirmed" if "category" in edits else conf.get("classification_source", "pipeline"),
        "source": conf.get("source", "manual"),
        "created_at": now,
        "updated_at": now,
    }
    await db["transactions"].insert_one(tx_doc)
    await db["pending_confirmations"].update_one(
        {"_id": confirmation_id},
        {
            "$set": {
                "status": "approved",
                "reviewed_at": now,
                "approved_transaction_id": tx_doc["_id"],
            }
        },
    )

    return {
        "transaction": serialize_doc(tx_doc),
        "learned_mapping": learned_mapping,
        "confirmation_id": confirmation_id,
    }
