"""AI Financial Data Assistant: grounded MongoDB retrieval + Ollama qwen2.5 / Python modes."""

from __future__ import annotations

import asyncio
import calendar
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

import requests
from pymongo import DESCENDING

from app.config import settings
from app.database import serialize_doc
from app.services.classifier import CATEGORIES_CATALOG
from app.services.extractor import MONTH_NAMES
from app.services.tamil_translator import contains_tamil, translate_tamil_to_english

CURRENCY_SYMBOLS = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
}

CATEGORY_ALIASES: dict[str, str] = {
    "food": "Food & Dining",
    "dining": "Food & Dining",
    "restaurant": "Food & Dining",
    "restaurants": "Food & Dining",
    "coffee": "Food & Dining",
    "groceries": "Groceries",
    "grocery": "Groceries",
    "vegetables": "Groceries",
    "produce": "Groceries",
    "transport": "Transportation",
    "transportation": "Transportation",
    "transit": "Transportation",
    "fuel": "Transportation",
    "petrol": "Transportation",
    "housing": "Housing & Utilities",
    "utilities": "Housing & Utilities",
    "utility": "Housing & Utilities",
    "rent": "Housing & Utilities",
    "electricity": "Housing & Utilities",
    "shopping": "Shopping",
    "entertainment": "Entertainment",
    "health": "Healthcare",
    "healthcare": "Healthcare",
    "medical": "Healthcare",
    "pharmacy": "Healthcare",
    "travel": "Travel",
    "personal care": "Personal Care",
    "fitness": "Personal Care",
    "gym": "Personal Care",
    "education": "Education",
    "salary": "Salary & Income",
    "income": "Salary & Income",
}

STOPWORDS = {
    "what", "are", "is", "was", "were", "my", "the", "a", "an", "in", "on", "at", "for", "of",
    "to", "from", "by", "with", "this", "last", "next", "current", "month", "months", "week",
    "weeks", "year", "years", "today", "yesterday", "all", "time", "how", "much", "many",
    "did", "do", "does", "i", "spend", "spent", "spending", "expense", "expenses", "income",
    "earned", "earn", "received", "show", "list", "get", "give", "me", "find", "total", "sum",
    "summary", "breakdown", "category", "categories", "merchant", "merchants", "top", "budget",
    "budgets", "status", "over", "under", "above", "below", "greater", "less", "than",
    "transaction", "transactions", "items", "item", "pending", "confirmation", "confirmations",
    "queue", "savings", "rate", "net", "cashflow", "vs", "compare", "about", "please", "tell",
    "any", "have", "am", "bought", "paid", "rupees", "dollars", "euros", "inr", "usd", "eur",
    "highest", "biggest", "largest", "most", "expensive", "average", "avg", "mean",
    "count", "hi", "hello", "hey", "help",
}


def format_money(value: float, currency: str = "USD") -> str:
    sym = CURRENCY_SYMBOLS.get(currency, "$")
    num = float(value or 0.0)
    sign = "-" if num < 0 else ""
    return f"{sign}{sym}{abs(num):,.2f}"


def _month_bounds(year: int, month: int) -> tuple[str, str]:
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1).isoformat(), date(year, month, last_day).isoformat()


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    idx = (year * 12 + (month - 1)) + delta
    return idx // 12, (idx % 12) + 1


def _resolve_ollama_model(available_models: list[str], configured: str) -> str | None:
    if not available_models:
        return None
    if configured in available_models:
        return configured
    cfg_base = configured.split(":")[0].lower()
    for m in available_models:
        if m.lower() == configured.lower() or m.lower().startswith(f"{cfg_base}:"):
            return m
    for m in available_models:
        if "qwen2.5" in m.lower():
            return m
    for m in available_models:
        if "qwen" in m.lower():
            return m
    return available_models[0]


def _clean_bearer_key(raw_key: str) -> str:
    key = (raw_key or "").strip().strip('"').strip("'").strip()
    if key.lower().startswith("bearer "):
        key = key[7:].strip()
    return key


def _qwen_proxy_headers() -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "ngrok-skip-browser-warning": "true",
    }
    clean_key = _clean_bearer_key(settings.qwen_api_key)
    if clean_key:
        headers["Authorization"] = f"Bearer {clean_key}"
        headers["X-API-Key"] = clean_key
    return headers


def get_ollama_status() -> dict[str, Any]:
    """
    Probe remote Colab Qwen proxy (/health) when QWEN_API_URL or QWEN_API_KEY is configured,
    otherwise probe local Ollama (/api/tags).
    """
    configured = settings.ollama_model
    proxy_url = settings.qwen_api_url.rstrip("/")
    use_proxy = bool(proxy_url or settings.qwen_api_key)
    base_url = proxy_url or settings.ollama_base_url.rstrip("/")

    if use_proxy:
        clean_key = _clean_bearer_key(settings.qwen_api_key)
        try:
            resp = requests.get(f"{base_url}/health", headers=_qwen_proxy_headers(), timeout=4.0)
            if resp.status_code == 401:
                if not clean_key:
                    raise RuntimeError(
                        "QWEN_API_KEY is empty/missing in .env (save .env and restart uvicorn)."
                    )
                raise RuntimeError(
                    "Colab Qwen API rejected QWEN_API_KEY (401 Unauthorized). Check token in .env and restart uvicorn."
                )
            resp.raise_for_status()
            payload = resp.json() if "application/json" in resp.headers.get("content-type", "") else {}
            model_name = str(payload.get("model") or configured)
            return {
                "ollama_running": True,
                "provider": "colab-qwen-api",
                "base_url": base_url,
                "configured_model": configured,
                "active_qwen_model": model_name,
                "available_models": [model_name],
                "qwen_ready": True,
            }
        except Exception as exc:
            return {
                "ollama_running": False,
                "provider": "colab-qwen-api",
                "base_url": base_url,
                "configured_model": configured,
                "active_qwen_model": None,
                "available_models": [],
                "qwen_ready": False,
                "error": str(exc),
            }

    try:
        resp = requests.get(f"{base_url}/api/tags", timeout=2.5)
        resp.raise_for_status()
        payload = resp.json()
        models = [str(m.get("name", "")) for m in payload.get("models", []) if m.get("name")]
        active = _resolve_ollama_model(models, configured)
        return {
            "ollama_running": True,
            "provider": "ollama",
            "base_url": base_url,
            "configured_model": configured,
            "active_qwen_model": active,
            "available_models": models,
            "qwen_ready": active is not None,
        }
    except Exception as exc:
        return {
            "ollama_running": False,
            "provider": "ollama",
            "base_url": base_url,
            "configured_model": configured,
            "active_qwen_model": None,
            "available_models": [],
            "qwen_ready": False,
            "error": str(exc),
        }


def _parse_timeframe(
    text_lower: str,
    default_month: str | None = None,
    today: date | None = None,
) -> tuple[str | None, str | None, str]:
    ref = today or date.today()

    if "all time" in text_lower or "overall" in text_lower or "all transactions" in text_lower:
        return None, None, "All time"
    if "yesterday" in text_lower:
        y = (ref - timedelta(days=1)).isoformat()
        return y, y, "Yesterday"
    if "today" in text_lower:
        t = ref.isoformat()
        return t, t, "Today"
    if "this week" in text_lower:
        start = ref - timedelta(days=ref.weekday())
        return start.isoformat(), ref.isoformat(), "This week"
    if "last week" in text_lower:
        this_mon = ref - timedelta(days=ref.weekday())
        last_mon = this_mon - timedelta(days=7)
        last_sun = this_mon - timedelta(days=1)
        return last_mon.isoformat(), last_sun.isoformat(), "Last week"

    n_months = re.search(r"\blast\s+(\d+)\s+months?\b", text_lower)
    if n_months:
        n = max(1, min(24, int(n_months.group(1))))
        sy, sm = _shift_month(ref.year, ref.month, -(n - 1))
        start_s, _ = _month_bounds(sy, sm)
        _, end_s = _month_bounds(ref.year, ref.month)
        return start_s, end_s, f"Last {n} months"

    if "last month" in text_lower or "previous month" in text_lower:
        ly, lm = _shift_month(ref.year, ref.month, -1)
        s, e = _month_bounds(ly, lm)
        return s, e, f"{ly:04d}-{lm:02d}"

    if "this year" in text_lower:
        return f"{ref.year:04d}-01-01", f"{ref.year:04d}-12-31", f"Year {ref.year}"

    iso_month = re.search(r"\b(20\d{2}-\d{2})\b", text_lower)
    if iso_month:
        ym = iso_month.group(1)
        s, e = _month_bounds(int(ym[:4]), int(ym[5:7]))
        return s, e, ym

    for m_name, m_num in MONTH_NAMES.items():
        m_hit = re.search(rf"\b{re.escape(m_name)}\b(?:\s+(20\d{{2}}))?", text_lower)
        if m_hit:
            yr = int(m_hit.group(1)) if m_hit.group(1) else ref.year
            s, e = _month_bounds(yr, m_num)
            return s, e, f"{yr:04d}-{m_num:02d}"

    # Default to selected dashboard month or current month
    if default_month and re.fullmatch(r"\d{4}-\d{2}", default_month):
        s, e = _month_bounds(int(default_month[:4]), int(default_month[5:7]))
        return s, e, default_month

    s, e = _month_bounds(ref.year, ref.month)
    return s, e, f"{ref.year:04d}-{ref.month:02d}"


def _parse_question(question: str, default_month: str | None = None) -> dict[str, Any]:
    raw = (question or "").strip()
    translated_note = None
    normalized = raw
    if contains_tamil(raw):
        tr = translate_tamil_to_english(raw)
        normalized = tr["english_text"] or raw
        translated_note = normalized

    low = normalized.lower()
    start_date, end_date, period_label = _parse_timeframe(low, default_month=default_month)

    # Category matching
    matched_category: str | None = None
    for cat in CATEGORIES_CATALOG:
        if cat.lower() in low:
            matched_category = cat
            break
    if not matched_category:
        for alias, cat in CATEGORY_ALIASES.items():
            if re.search(rf"\b{re.escape(alias)}\b", low):
                matched_category = cat
                break

    # Numeric thresholds
    min_amount: float | None = None
    max_amount: float | None = None
    m_min = re.search(r"\b(?:above|over|more\s+than|greater\s+than)\s*(?:[$₹€£]|rs\.?)?\s*(\d+(?:\.\d+)?)", low)
    if m_min:
        min_amount = float(m_min.group(1))
    m_max = re.search(r"\b(?:below|under|less\s+than)\s*(?:[$₹€£]|rs\.?)?\s*(\d+(?:\.\d+)?)", low)
    if m_max:
        max_amount = float(m_max.group(1))

    # Intent detection
    if re.fullmatch(r"(?:hi|hello|hey|help|vanakkam|வணக்கம்)[!.]*", low):
        intent = "greeting"
    elif any(w in low for w in ("pending", "confirm", "approval", "queue")):
        intent = "pending_confirmations"
    elif any(w in low for w in ("budget", "limit", "exceeded", "overspend")):
        intent = "budget_status"
    elif any(w in low for w in ("cashflow", "savings", "income vs", "vs expense", "net")):
        intent = "cashflow_summary"
    elif any(w in low for w in ("highest", "biggest", "largest", "most expensive", "max expense")):
        intent = "highest_expense"
    elif any(w in low for w in ("average", "avg", "mean")):
        intent = "average_expense"
    elif any(w in low for w in ("merchant", "merchants", "store", "stores", "vendor")) and "at " not in low:
        intent = "merchant_summary"
    elif any(w in low for w in ("by category", "category breakdown", "categories", "top categories")):
        intent = "category_breakdown"
    elif any(w in low for w in ("income", "salary", "earned", "payroll")) and "expense" not in low:
        intent = "monthly_income"
    elif any(w in low for w in ("show", "list", "find", "recent", "history")) and "how much" not in low:
        intent = "list_transactions"
    else:
        intent = "monthly_expenses"

    # Extract specific merchant/item keyword if user asked about a specific item/merchant
    keyword: str | None = None
    m_for = re.search(r"\b(?:on|at|for|about|called|named)\s+([a-z0-9][a-z0-9\s&'.\-]{1,35})", low)
    if m_for:
        cand_words = [
            w for w in re.split(r"\s+", m_for.group(1).strip())
            if w and w not in STOPWORDS and not w.isdigit()
        ]
        # Skip if the candidate is just the category name
        cand = " ".join(cand_words).strip()
        if cand and (not matched_category or cand.lower() not in matched_category.lower()):
            if cand not in CATEGORY_ALIASES:
                keyword = cand

    if not keyword and intent in ("monthly_expenses", "list_transactions") and not matched_category:
        # Check remaining non-stopword nouns (e.g., "carrot", "beans", "starbucks")
        tokens = [t for t in re.findall(r"[a-z0-9']+", low) if t not in STOPWORDS and not t.isdigit()]
        tokens = [t for t in tokens if t not in MONTH_NAMES]
        if len(tokens) == 1 and len(tokens[0]) >= 3:
            keyword = tokens[0]

    return {
        "raw_question": raw,
        "normalized_question": normalized,
        "translated_from_tamil": translated_note,
        "intent": intent,
        "start_date": start_date,
        "end_date": end_date,
        "period_label": period_label,
        "category": matched_category,
        "keyword": keyword,
        "min_amount": min_amount,
        "max_amount": max_amount,
    }


async def _retrieve_grounded_data(
    db: Any,
    user_id: str,
    parsed: dict[str, Any],
    currency: str,
) -> dict[str, Any]:
    tx_query: dict[str, Any] = {"user_id": user_id}
    if parsed["start_date"] or parsed["end_date"]:
        date_filt: dict[str, Any] = {}
        if parsed["start_date"]:
            date_filt["$gte"] = parsed["start_date"]
        if parsed["end_date"]:
            date_filt["$lte"] = parsed["end_date"]
        tx_query["date"] = date_filt

    period_txs = (
        await db["transactions"]
        .find(tx_query)
        .sort([("date", DESCENDING), ("created_at", DESCENDING)])
        .to_list(length=2000)
    )

    total_income = 0.0
    total_expense = 0.0
    cat_totals: dict[str, float] = defaultdict(float)
    cat_counts: dict[str, int] = defaultdict(int)
    merch_totals: dict[str, dict[str, Any]] = defaultdict(lambda: {"name": "", "total": 0.0, "count": 0})

    for tx in period_txs:
        amt = float(tx.get("amount", 0.0))
        if tx.get("type") == "income":
            total_income += amt
        else:
            total_expense += amt
            cat = tx.get("category") or "Uncategorized"
            cat_totals[cat] += amt
            cat_counts[cat] += 1
            merch = (tx.get("merchant") or tx.get("item") or "Unknown").strip()
            mk = merch.lower()
            merch_totals[mk]["name"] = merch
            merch_totals[mk]["total"] += amt
            merch_totals[mk]["count"] += 1

    # Filter matching subset based on intent, category, keyword, and thresholds
    intent = parsed["intent"]
    filtered: list[dict[str, Any]] = []
    for tx in period_txs:
        if intent == "monthly_income" and tx.get("type") != "income":
            continue
        if (
            intent in ("monthly_expenses", "category_breakdown", "merchant_summary", "highest_expense", "average_expense")
            and tx.get("type") != "expense"
        ):
            continue
        if parsed["category"] and tx.get("category") != parsed["category"]:
            continue
        amt = float(tx.get("amount", 0.0))
        if parsed["min_amount"] is not None and amt < parsed["min_amount"]:
            continue
        if parsed["max_amount"] is not None and amt > parsed["max_amount"]:
            continue
        if parsed["keyword"]:
            kw = parsed["keyword"].lower()
            hay = " ".join(
                [
                    str(tx.get("item") or ""),
                    str(tx.get("merchant") or ""),
                    str(tx.get("description") or ""),
                    str(tx.get("subcategory") or ""),
                ]
            ).lower()
            if kw not in hay:
                continue
        s_tx = serialize_doc(tx)
        if s_tx:
            filtered.append(s_tx)

    matching_total = round(sum(float(t.get("amount", 0.0)) for t in filtered), 2)
    net_savings = round(total_income - total_expense, 2)
    savings_rate = round((net_savings / total_income) * 100.0, 1) if total_income > 0 else 0.0

    category_breakdown = [
        {
            "category": cat,
            "total": round(tot, 2),
            "count": cat_counts[cat],
            "percentage": round((tot / total_expense) * 100.0, 1) if total_expense > 0 else 0.0,
        }
        for cat, tot in sorted(cat_totals.items(), key=lambda kv: kv[1], reverse=True)
    ]

    top_merchants = [
        {"merchant": v["name"], "total": round(v["total"], 2), "count": v["count"]}
        for v in sorted(merch_totals.values(), key=lambda x: x["total"], reverse=True)[:8]
    ]

    budget_docs = await db["budgets"].find({"user_id": user_id}).to_list(length=200)
    budgets_status: list[dict[str, Any]] = []
    for b in budget_docs:
        cat = b.get("category", "")
        limit_val = float(b.get("monthly_limit", 0.0))
        spent = round(cat_totals.get(cat, 0.0), 2)
        pct = round((spent / limit_val) * 100.0, 1) if limit_val > 0 else 0.0
        health = "exceeded" if pct > 100.0 else ("warning" if pct >= 80.0 else "healthy")
        budgets_status.append(
            {
                "category": cat,
                "monthly_limit": round(limit_val, 2),
                "spent": spent,
                "remaining": round(limit_val - spent, 2),
                "percentage": pct,
                "status": health,
            }
        )

    pending_docs = (
        await db["pending_confirmations"]
        .find({"user_id": user_id, "status": "pending"})
        .sort("created_at", DESCENDING)
        .to_list(length=50)
    )
    pending_items = [serialize_doc(p) for p in pending_docs if p]

    return {
        "currency": currency,
        "period_label": parsed["period_label"],
        "period_income": round(total_income, 2),
        "period_expense": round(total_expense, 2),
        "net_savings": net_savings,
        "savings_rate": savings_rate,
        "matching_total": matching_total,
        "matching_count": len(filtered),
        "matching_transactions": filtered[:25],
        "category_breakdown": category_breakdown,
        "top_merchants": top_merchants,
        "budgets": budgets_status,
        "pending_count": len(pending_items),
        "pending_items": pending_items[:10],
    }


def _generate_python_reply(parsed: dict[str, Any], data: dict[str, Any]) -> str:
    cur = data["currency"]
    period = data["period_label"]
    intent = parsed["intent"]

    if intent == "greeting":
        return (
            f"Hi! For {period}, your expenses are {format_money(data['period_expense'], cur)} "
            f"and income is {format_money(data['period_income'], cur)}. "
            "Try asking: \"What did I spend today?\", \"Show Groceries expenses\", or \"Budget status\"."
        )

    if intent == "highest_expense":
        if not data["matching_transactions"]:
            return f"No expenses found for {period}."
        top_tx = max(data["matching_transactions"], key=lambda t: float(t.get("amount", 0.0)))
        label = top_tx.get("merchant") or top_tx.get("item") or "Transaction"
        return (
            f"Your highest expense for {period} is {format_money(top_tx['amount'], cur)} "
            f"for {label} ({top_tx.get('category', 'Uncategorized')}) on {top_tx.get('date')}."
        )

    if intent == "average_expense":
        cnt = data["matching_count"]
        if cnt == 0:
            return f"No expenses found for {period}."
        avg = data["matching_total"] / cnt
        return (
            f"For {period}, your average expense is {format_money(avg, cur)} "
            f"across {cnt} transaction(s) (total {format_money(data['matching_total'], cur)})."
        )

    if intent == "pending_confirmations":
        cnt = data["pending_count"]
        if cnt == 0:
            return "You have no pending transactions waiting in the Confirmation Queue."
        return f"You have {cnt} pending transaction(s) in the Confirmation Queue awaiting review."

    if intent == "budget_status":
        budgets = data["budgets"]
        if not budgets:
            return "You have not set any monthly category budgets yet."
        parts = [
            f"{b['category']}: {format_money(b['spent'], cur)} / {format_money(b['monthly_limit'], cur)} ({b['status']}, {b['percentage']}%)"
            for b in budgets
        ]
        return f"Budget status for {period}: " + "; ".join(parts) + "."

    if intent == "cashflow_summary":
        return (
            f"For {period}, your income is {format_money(data['period_income'], cur)}, "
            f"expenses are {format_money(data['period_expense'], cur)}, and net savings are "
            f"{format_money(data['net_savings'], cur)} ({data['savings_rate']}% savings rate)."
        )

    if intent == "monthly_income":
        return (
            f"Your total income for {period} is {format_money(data['matching_total'], cur)} "
            f"across {data['matching_count']} transaction(s)."
        )

    if intent == "category_breakdown":
        cats = data["category_breakdown"]
        if not cats:
            return f"No expenses recorded for {period}."
        top_str = ", ".join(
            f"{c['category']} ({format_money(c['total'], cur)}, {c['percentage']}%)"
            for c in cats[:5]
        )
        return f"Total expenses for {period} are {format_money(data['period_expense'], cur)}. Top categories: {top_str}."

    if intent == "merchant_summary":
        merchs = data["top_merchants"]
        if not merchs:
            return f"No merchant spending recorded for {period}."
        m_str = ", ".join(f"{m['merchant']} ({format_money(m['total'], cur)}, {m['count']}x)" for m in merchs[:5])
        return f"Top merchants for {period}: {m_str}."

    if parsed["category"] or parsed["keyword"] or parsed["min_amount"] or parsed["max_amount"]:
        desc_bits = []
        if parsed["category"]:
            desc_bits.append(f"in {parsed['category']}")
        if parsed["keyword"]:
            desc_bits.append(f"matching '{parsed['keyword']}'")
        if parsed["min_amount"] is not None:
            desc_bits.append(f"above {format_money(parsed['min_amount'], cur)}")
        if parsed["max_amount"] is not None:
            desc_bits.append(f"under {format_money(parsed['max_amount'], cur)}")
        filter_desc = " ".join(desc_bits)
        return (
            f"For {period} ({filter_desc}), found {data['matching_count']} transaction(s) "
            f"totaling {format_money(data['matching_total'], cur)}."
        )

    if intent == "list_transactions":
        return (
            f"Found {data['matching_count']} transaction(s) for {period} "
            f"(totaling {format_money(data['matching_total'], cur)})."
        )

    # Default monthly_expenses
    if data["matching_count"] == 0:
        return f"You have no expenses recorded for {period}."
    cats = data["category_breakdown"]
    top_cat = f" Highest category: {cats[0]['category']} ({format_money(cats[0]['total'], cur)})." if cats else ""
    return (
        f"Your expenses for {period} total {format_money(data['period_expense'], cur)} "
        f"across {data['matching_count']} expense transaction(s).{top_cat}"
    )


def _ask_ollama_qwen_sync(
    question: str,
    parsed: dict[str, Any],
    data: dict[str, Any],
) -> tuple[str, str]:
    status = get_ollama_status()
    if not status["ollama_running"] or not status["active_qwen_model"]:
        raise RuntimeError(status.get("error") or "Ollama or qwen2.5 model is not available.")

    model_name = status["active_qwen_model"]
    cur = data["currency"]
    sym = CURRENCY_SYMBOLS.get(cur, "$")

    # Compact grounded payload for Qwen 2.5
    compact_txs = [
        {
            "date": t.get("date"),
            "type": t.get("type"),
            "amount": t.get("amount"),
            "merchant": t.get("merchant") or "",
            "item": t.get("item") or "",
            "category": t.get("category") or "",
            "subcategory": t.get("subcategory") or "",
        }
        for t in data["matching_transactions"][:15]
    ]
    facts = {
        "currency": cur,
        "currency_symbol": sym,
        "period": data["period_label"],
        "period_income": data["period_income"],
        "period_expense": data["period_expense"],
        "net_savings": data["net_savings"],
        "savings_rate_percent": data["savings_rate"],
        "matching_total": data["matching_total"],
        "matching_count": data["matching_count"],
        "category_breakdown": data["category_breakdown"][:8],
        "top_merchants": data["top_merchants"][:6],
        "budgets": data["budgets"],
        "pending_confirmations": data["pending_count"],
        "matching_transactions": compact_txs,
    }

    system_prompt = (
        "You are FinTrack AI, a concise personal finance assistant. "
        "Answer the user's question STRICTLY using the verified JSON financial data provided. "
        f"Always format monetary values in {cur} ({sym}). "
        "Never invent transactions, categories, or numbers not present in the JSON. "
        "Keep the response clear, accurate, and under 5 sentences (or concise bullet points)."
    )
    user_prompt = (
        f"User question: {parsed['normalized_question']}\n\n"
        f"Verified database results:\n{json.dumps(facts, ensure_ascii=False)}"
    )

    if status.get("provider") == "colab-qwen-api":
        combined_prompt = f"{system_prompt}\n\n{user_prompt}"
        resp = requests.post(
            f"{status['base_url']}/api/chat",
            headers=_qwen_proxy_headers(),
            json={"prompt": combined_prompt},
            timeout=settings.ollama_timeout_seconds,
        )
        resp.raise_for_status()
        body = resp.json()
        reply = str(
            body.get("response")
            or (body.get("message") or {}).get("content")
            or ""
        ).strip()
        if not reply:
            raise RuntimeError("Empty response from remote Qwen API.")
        resp_model = str(body.get("model") or model_name)
        return reply, f"qwen-api:{resp_model}"

    resp = requests.post(
        f"{status['base_url']}/api/chat",
        json={
            "model": model_name,
            "stream": False,
            "keep_alive": "10m",
            "options": {"temperature": 0.2},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        },
        timeout=settings.ollama_timeout_seconds,
    )
    resp.raise_for_status()
    body = resp.json()
    reply = str((body.get("message") or {}).get("content") or "").strip()
    if not reply:
        raise RuntimeError("Empty response from Ollama qwen model.")
    return reply, f"ollama:{model_name}"


async def answer_finance_question(
    db: Any,
    user: dict[str, Any],
    question: str,
    default_month: str | None = None,
    mode_override: str | None = None,
) -> dict[str, Any]:
    """Run grounded retrieval + selected response mode ('qwen' or 'python')."""
    currency = user.get("currency") or "USD"
    active_mode = mode_override if mode_override in ("python", "qwen") else (user.get("ai_mode") or "qwen")

    parsed = _parse_question(question, default_month=default_month)
    data = await _retrieve_grounded_data(db, user["id"], parsed, currency)

    fallback_reason: str | None = None
    if active_mode == "qwen":
        try:
            reply, llm_engine = await asyncio.to_thread(_ask_ollama_qwen_sync, question, parsed, data)
        except Exception as exc:
            reply = _generate_python_reply(parsed, data)
            llm_engine = "python-fallback"
            fallback_reason = str(exc)
    else:
        reply = _generate_python_reply(parsed, data)
        llm_engine = "python"

    metrics = [
        {"label": f"Expenses ({data['period_label']})", "value": format_money(data["period_expense"], currency), "tone": "negative"},
        {"label": f"Income ({data['period_label']})", "value": format_money(data["period_income"], currency), "tone": "positive"},
        {"label": "Matching Total", "value": format_money(data["matching_total"], currency), "tone": "neutral"},
        {"label": "Matches", "value": str(data["matching_count"]), "tone": "neutral"},
    ]

    suggestions = [
        "What are my expenses this month?",
        "Show spending by category this month",
        "What is my budget status?",
        "Show my income vs expenses this month",
        "Any pending confirmations?",
    ]

    return {
        "reply": reply,
        "mode": active_mode,
        "llm_engine": llm_engine,
        "fallback_reason": fallback_reason,
        "intent": parsed["intent"],
        "period": {
            "label": data["period_label"],
            "start_date": parsed["start_date"],
            "end_date": parsed["end_date"],
        },
        "currency": currency,
        "translated_question": parsed["translated_from_tamil"],
        "metrics": metrics,
        "transactions": data["matching_transactions"][:15],
        "suggestions": suggestions,
    }
