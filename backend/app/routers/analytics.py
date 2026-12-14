"""Milestone 7: Dashboard analytics, cashflow series, and monthly category budgets."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo import ASCENDING

from app.database import get_db, new_id, serialize_doc
from app.schemas import BudgetUpsertRequest
from app.security import get_current_user

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta
    return total // 12, (total % 12) + 1


def _month_str(year: int, month: int) -> str:
    return f"{year:04d}-{month:02d}"


@router.get("/dashboard")
async def get_dashboard_analytics(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    months: int = Query(default=6, ge=3, le=12),
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    today = date.today()
    target_month = month or _month_str(today.year, today.month)
    t_year, t_month = int(target_month[:4]), int(target_month[5:7])

    # Build ordered list of month keys for cashflow chart
    cashflow_keys: list[str] = []
    for offset in range(-(months - 1), 1):
        y, m = _shift_month(t_year, t_month, offset)
        cashflow_keys.append(_month_str(y, m))

    earliest_month = cashflow_keys[0]
    txs = await (
        db["transactions"]
        .find({"user_id": current_user["id"]})
        .to_list(length=10000)
    )

    monthly_income = 0.0
    monthly_expense = 0.0
    monthly_tx_count = 0
    category_totals: dict[str, dict[str, Any]] = defaultdict(lambda: {"total": 0.0, "count": 0})
    subcategory_totals: dict[str, float] = defaultdict(float)
    merchant_totals: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"merchant": "", "total": 0.0, "count": 0}
    )
    cashflow_map: dict[str, dict[str, float]] = {
        k: {"income": 0.0, "expense": 0.0} for k in cashflow_keys
    }

    for tx in txs:
        tx_date = str(tx.get("date") or "")
        tx_month = tx_date[:7]
        tx_type = tx.get("type", "expense")
        amt = float(tx.get("amount", 0.0))

        if tx_month in cashflow_map:
            if tx_type == "income":
                cashflow_map[tx_month]["income"] += amt
            else:
                cashflow_map[tx_month]["expense"] += amt

        if tx_month == target_month:
            monthly_tx_count += 1
            if tx_type == "income":
                monthly_income += amt
            else:
                monthly_expense += amt
                cat = tx.get("category") or "Uncategorized"
                sub = tx.get("subcategory") or "General"
                category_totals[cat]["total"] += amt
                category_totals[cat]["count"] += 1
                subcategory_totals[f"{cat} · {sub}"] += amt

                merch = (tx.get("merchant") or tx.get("item") or "Unknown").strip()
                m_key = merch.lower()
                merchant_totals[m_key]["merchant"] = merch
                merchant_totals[m_key]["total"] += amt
                merchant_totals[m_key]["count"] += 1

    net_savings = round(monthly_income - monthly_expense, 2)
    savings_rate = round((net_savings / monthly_income) * 100.0, 1) if monthly_income > 0 else 0.0

    category_breakdown = [
        {
            "category": cat,
            "total": round(info["total"], 2),
            "count": info["count"],
            "percentage": round((info["total"] / monthly_expense) * 100.0, 1)
            if monthly_expense > 0
            else 0.0,
        }
        for cat, info in sorted(category_totals.items(), key=lambda kv: kv[1]["total"], reverse=True)
    ]

    top_subcategories = [
        {"label": label, "total": round(total, 2)}
        for label, total in sorted(subcategory_totals.items(), key=lambda kv: kv[1], reverse=True)[:6]
    ]

    top_merchants = [
        {
            "merchant": info["merchant"],
            "total": round(info["total"], 2),
            "count": info["count"],
        }
        for info in sorted(merchant_totals.values(), key=lambda x: x["total"], reverse=True)[:6]
    ]

    cashflow_series = [
        {
            "month": m_key,
            "income": round(cashflow_map[m_key]["income"], 2),
            "expense": round(cashflow_map[m_key]["expense"], 2),
            "net": round(cashflow_map[m_key]["income"] - cashflow_map[m_key]["expense"], 2),
        }
        for m_key in cashflow_keys
    ]

    # Budgets evaluation
    budget_docs = (
        await db["budgets"]
        .find({"user_id": current_user["id"]})
        .sort("category", ASCENDING)
        .to_list(length=200)
    )
    budgets_status: list[dict[str, Any]] = []
    for b in budget_docs:
        sb = serialize_doc(b) or {}
        cat = sb.get("category", "")
        limit_val = float(sb.get("monthly_limit", 0.0))
        spent = round(category_totals.get(cat, {}).get("total", 0.0), 2)
        pct = round((spent / limit_val) * 100.0, 1) if limit_val > 0 else 0.0
        if pct > 100.0:
            health = "exceeded"
        elif pct >= 80.0:
            health = "warning"
        else:
            health = "healthy"
        budgets_status.append(
            {
                "id": sb.get("id"),
                "category": cat,
                "monthly_limit": round(limit_val, 2),
                "spent": spent,
                "remaining": round(limit_val - spent, 2),
                "percentage": pct,
                "status": health,
            }
        )

    pending_count = await db["pending_confirmations"].count_documents(
        {"user_id": current_user["id"], "status": "pending"}
    )

    return {
        "month": target_month,
        "window_start": earliest_month,
        "kpis": {
            "monthly_income": round(monthly_income, 2),
            "monthly_expense": round(monthly_expense, 2),
            "net_savings": net_savings,
            "savings_rate": savings_rate,
            "transaction_count": monthly_tx_count,
            "pending_confirmations": pending_count,
        },
        "cashflow": cashflow_series,
        "category_breakdown": category_breakdown,
        "top_merchants": top_merchants,
        "top_subcategories": top_subcategories,
        "budgets": budgets_status,
    }


@router.get("/budgets")
async def list_budgets(
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    docs = (
        await db["budgets"]
        .find({"user_id": current_user["id"]})
        .sort("category", ASCENDING)
        .to_list(length=200)
    )
    return [serialize_doc(d) for d in docs if d]


@router.post("/budgets", status_code=status.HTTP_201_CREATED)
async def upsert_budget(
    payload: BudgetUpsertRequest,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    cat = payload.category.strip()
    now = datetime.now(timezone.utc).isoformat()
    existing = await db["budgets"].find_one({"user_id": current_user["id"], "category": cat})
    if existing:
        await db["budgets"].update_one(
            {"_id": existing["_id"]},
            {"$set": {"monthly_limit": round(float(payload.monthly_limit), 2), "updated_at": now}},
        )
        updated = await db["budgets"].find_one({"_id": existing["_id"]})
        return serialize_doc(updated) or {}

    doc = {
        "_id": new_id(),
        "user_id": current_user["id"],
        "category": cat,
        "monthly_limit": round(float(payload.monthly_limit), 2),
        "created_at": now,
        "updated_at": now,
    }
    await db["budgets"].insert_one(doc)
    return serialize_doc(doc) or {}


@router.delete("/budgets/{budget_id}")
async def delete_budget(
    budget_id: str,
    db: Any = Depends(get_db),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    res = await db["budgets"].delete_one({"_id": budget_id, "user_id": current_user["id"]})
    if res.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Budget not found.",
        )
    return {"deleted": True, "id": budget_id}
