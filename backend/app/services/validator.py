"""Stage 3: Validation and duplicate transaction detection."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from app.database import serialize_doc
from app.services.extractor import normalize_merchant_key


async def validate_and_check_duplicates(
    db: Any,
    user_id: str,
    draft: dict[str, Any],
    exclude_transaction_id: str | None = None,
) -> dict[str, Any]:
    """
    Validate amount & ISO date and detect likely duplicates (±1 day, matching amount/type/merchant).
    Returns {"is_valid": bool, "errors": list[str], "warnings": list[str], "duplicates": list[dict]}.
    """
    errors: list[str] = []
    warnings: list[str] = []
    duplicates: list[dict[str, Any]] = []

    amount = draft.get("amount")
    try:
        numeric_amount = float(amount)
    except (TypeError, ValueError):
        numeric_amount = 0.0

    if numeric_amount <= 0:
        errors.append("Amount must be greater than zero.")

    raw_date = str(draft.get("date") or "").strip()
    parsed_date: date | None = None
    try:
        parsed_date = datetime.strptime(raw_date, "%Y-%m-%d").date()
    except ValueError:
        errors.append("Date must be a valid ISO date (YYYY-MM-DD).")

    if not str(draft.get("item") or "").strip() and not str(draft.get("merchant") or "").strip():
        warnings.append("Missing both item and merchant name; please verify before approving.")

    confidence = float(draft.get("confidence", 1.0))
    if confidence < 0.6:
        warnings.append(
            f"Low classification confidence ({int(confidence * 100)}%); review the suggested category."
        )

    if numeric_amount > 0 and parsed_date is not None:
        min_date = (parsed_date - timedelta(days=1)).isoformat()
        max_date = (parsed_date + timedelta(days=1)).isoformat()
        tx_type = draft.get("type", "expense")
        merchant_key = draft.get("merchant_key") or normalize_merchant_key(draft.get("merchant"))

        candidates = await (
            db["transactions"]
            .find(
                {
                    "user_id": user_id,
                    "type": tx_type,
                    "date": {"$gte": min_date, "$lte": max_date},
                }
            )
            .to_list(length=100)
        )

        for cand in candidates:
            if exclude_transaction_id and str(cand.get("_id")) == exclude_transaction_id:
                continue
            cand_amount = float(cand.get("amount", 0.0))
            if abs(cand_amount - numeric_amount) > 0.01:
                continue
            cand_mk = cand.get("merchant_key") or normalize_merchant_key(cand.get("merchant"))
            # Match if both merchant keys match, or if one/both are empty
            if merchant_key and cand_mk and merchant_key != cand_mk:
                continue
            s_cand = serialize_doc(cand)
            if s_cand:
                duplicates.append(
                    {
                        "id": s_cand["id"],
                        "date": s_cand.get("date"),
                        "amount": s_cand.get("amount"),
                        "merchant": s_cand.get("merchant"),
                        "item": s_cand.get("item"),
                        "category": s_cand.get("category"),
                    }
                )

        if duplicates:
            warnings.append(
                f"Potential duplicate detected: {len(duplicates)} matching transaction(s) within ±1 day."
            )

    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "duplicates": duplicates,
    }
