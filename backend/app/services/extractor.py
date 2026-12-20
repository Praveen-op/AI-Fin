"""Stage 1: Extraction & normalization for manual, OCR, and voice inputs."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

UNITS = {
    "zero": 0,
    "one": 1,
    "a": 1,
    "an": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}

TENS = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

SCALES = {
    "hundred": 100,
    "thousand": 1000,
    "million": 1_000_000,
}

TAMIL_NUMBER_VALUES: dict[str, int] = {
    "ஒன்று": 1,
    "ஒண்ணு": 1,
    "ஒரு": 1,
    "இரண்டு": 2,
    "ரெண்டு": 2,
    "மூன்று": 3,
    "மூணு": 3,
    "நான்கு": 4,
    "நாலு": 4,
    "ஐந்து": 5,
    "அஞ்சு": 5,
    "ஆறு": 6,
    "ஏழு": 7,
    "எட்டு": 8,
    "ஒன்பது": 9,
    "பத்து": 10,
    "பதினொன்று": 11,
    "பன்னிரண்டு": 12,
    "பன்னெண்டு": 12,
    "பதிமூன்று": 13,
    "பதினான்கு": 14,
    "பதினைந்து": 15,
    "பதினாறு": 16,
    "பதினேழு": 17,
    "பதினெட்டு": 18,
    "பத்தொன்பது": 19,
    "இருபது": 20,
    "இருபத்தி": 20,
    "முப்பது": 30,
    "முப்பத்தி": 30,
    "நாற்பது": 40,
    "நாற்பத்தி": 40,
    "ஐம்பது": 50,
    "அம்பது": 50,
    "ஐம்பத்தி": 50,
    "அறுபது": 60,
    "அறுபத்தி": 60,
    "எழுபது": 70,
    "எழுபத்தி": 70,
    "எண்பது": 80,
    "எண்பத்தி": 80,
    "தொண்ணூறு": 90,
    "தொண்ணூற்றி": 90,
    "நூறு": 100,
    "நூற்று": 100,
    "இருநூறு": 200,
    "இருநூற்று": 200,
    "முந்நூறு": 300,
    "முந்நூற்று": 300,
    "நானூறு": 400,
    "நானூற்று": 400,
    "ஐந்நூறு": 500,
    "ஐநூறு": 500,
    "ஐந்நூற்று": 500,
    "அறுநூறு": 600,
    "அறுநூற்று": 600,
    "எழுநூறு": 700,
    "எழுநூற்று": 700,
    "எண்ணூறு": 800,
    "எண்ணூற்று": 800,
    "தொள்ளாயிரம்": 900,
    "தொள்ளாயிரத்து": 900,
    "ஆயிரம்": 1000,
    "ஆயிரத்து": 1000,
    "இரண்டாயிரம்": 2000,
    "ரெண்டாயிரம்": 2000,
    "மூவாயிரம்": 3000,
    "நாலாயிரம்": 4000,
    "ஐயாயிரம்": 5000,
    "அஞ்சாயிரம்": 5000,
    "ஆறாயிரம்": 6000,
    "ஏழாயிரம்": 7000,
    "எட்டாயிரம்": 8000,
    "ஒன்பதாயிரம்": 9000,
    "பத்தாயிரம்": 10000,
    "லட்சம்": 100000,
    "லட்சத்து": 100000,
    # Tanglish number words
    "onnu": 1,
    "rendu": 2,
    "moonu": 3,
    "naalu": 4,
    "anju": 5,
    "aaru": 6,
    "ezhu": 7,
    "ettu": 8,
    "onbathu": 9,
    "pathu": 10,
    "irupathu": 20,
    "muppathu": 30,
    "naapathu": 40,
    "aimbathu": 50,
    "arupathu": 60,
    "ezhupathu": 70,
    "enpathu": 80,
    "nooru": 100,
    "iranooru": 200,
    "ainooru": 500,
    "ayiram": 1000,
}

INCOME_HINTS = (
    "salary",
    "paycheck",
    "payroll",
    "wages",
    "received",
    "earned",
    "income",
    "dividend",
    "refund",
    "reimbursement",
    "cashback",
    "freelance",
    "payout",
    "bonus",
    "deposited",
    "deposit",
    "client payment",
    "invoice paid",
    "சம்பளம்",
    "வருமானம்",
    "வரவு",
    "வந்தது",
    "போனஸ்",
    "ரீபண்ட்",
    "sambalam",
    "varavu",
)

RECEIPT_NOISE_PREFIXES = (
    "receipt",
    "invoice",
    "tax invoice",
    "billed to",
    "bill to",
    "from",
    "due date",
    "date of issue",
    "purchase order",
    "description",
    "unit cost",
    "qty",
    "amount",
    "welcome to",
    "thank you",
    "thanks for",
    "order #",
    "order id",
    "store #",
    "tel:",
    "phone:",
    "www.",
    "http",
    "date:",
    "time:",
    "cashier:",
    "subtotal",
    "total",
    "tax",
    "gst",
    "vat",
    "shipping",
    "change",
    "visa",
    "mastercard",
    "debit",
    "credit",
    "card ",
)

MONTH_NAMES = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def normalize_merchant_key(merchant: str | None) -> str:
    """Normalize merchant string into a stable lookup key."""
    if not merchant:
        return ""
    cleaned = merchant.lower().strip()
    cleaned = re.sub(r"#\s*\d+", " ", cleaned)
    cleaned = re.sub(r"\b(inc|llc|ltd|corp|co|store|branch)\b\.?", " ", cleaned)
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _words_to_number(words: list[str]) -> float | None:
    """Parse a sequence of English number words into a float."""
    if not words:
        return None
    total = 0
    current = 0
    found = False
    for raw in words:
        w = raw.lower().strip("-")
        if w == "and":
            continue
        if w in UNITS:
            current += UNITS[w]
            found = True
        elif w in TENS:
            current += TENS[w]
            found = True
        elif w == "hundred":
            current = (current or 1) * 100
            found = True
        elif w in ("thousand", "million"):
            scale = SCALES[w]
            total += (current or 1) * scale
            current = 0
            found = True
        else:
            break
    if not found:
        return None
    return float(total + current)


def parse_spoken_amount(text: str) -> float | None:
    """Extract numeric or spoken-word monetary amounts from free text."""
    if not text:
        return None

    # 1. Prioritize receipt/invoice totals ("Total: $42.50", "INVOICE TOTAL\n444", "Amount Due: 19.99")
    total_patterns = [
        r"\b(?:invoice\s+total|grand\s+total|total\s+due|amount\s+due|net\s+total|balance\s+due|total)\b\s*[:\-]?\s*(?:usd|inr|rs\.?|eur|gbp|[$₹€£])?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)",
    ]
    for pat in total_patterns:
        matches = re.findall(pat, text, flags=re.IGNORECASE)
        if matches:
            try:
                val = float(matches[-1].replace(",", ""))
                if val > 0:
                    return round(val, 2)
            except ValueError:
                pass

    # 2. Explicit currency symbols or currency words with digits
    currency_matches = re.findall(
        r"(?:[$₹€£]|ரூ\.?|rs\.?|inr|usd|eur|gbp)\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)",
        text,
        flags=re.IGNORECASE,
    )
    if currency_matches:
        nums = []
        for m in currency_matches:
            try:
                nums.append(float(m.replace(",", "")))
            except ValueError:
                pass
        if nums:
            return round(max(nums), 2)

    suffix_currency = re.findall(
        r"(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)\s*(?:dollars?|bucks?|rupees?|rs\.?|inr|euros?|pounds?|usd|eur|ரூபாய்(?:க்கு)?|ரூ\.?|rubai|roobai|rupay)",
        text,
        flags=re.IGNORECASE,
    )
    if suffix_currency:
        try:
            return round(float(suffix_currency[0].replace(",", "")), 2)
        except ValueError:
            pass

    # 2b. Tamil / Tanglish spoken number words
    tamil_tokens = [t.strip(".,!?") for t in re.split(r"\s+", text) if t.strip(".,!?")]
    tamil_total = 0
    tamil_found = False
    idx_t = 0
    while idx_t < len(tamil_tokens):
        tok_low = tamil_tokens[idx_t].lower()
        if tok_low in TAMIL_NUMBER_VALUES:
            j_t = idx_t
            cur_val = 0
            while j_t < len(tamil_tokens) and tamil_tokens[j_t].lower() in TAMIL_NUMBER_VALUES:
                v = TAMIL_NUMBER_VALUES[tamil_tokens[j_t].lower()]
                if v in (1000, 100000) and cur_val > 0 and cur_val < v:
                    cur_val *= v
                else:
                    cur_val += v
                j_t += 1
            if cur_val > 0:
                tamil_total = cur_val
                tamil_found = True
                break
            idx_t = j_t
        else:
            idx_t += 1
    if tamil_found and tamil_total > 0:
        return round(float(tamil_total), 2)

    # 3. Spoken number words ("twenty five dollars and fifty cents", "two hundred fifty")
    spoken_cents_pat = re.compile(
        r"\b([a-z\s-]+?)\s+(?:dollars?|bucks?|rupees?|euros?)(?:\s+and\s+([a-z\s-]+?)\s+cents?)?\b",
        flags=re.IGNORECASE,
    )
    m = spoken_cents_pat.search(text)
    if m:
        major_tokens = [t for t in re.split(r"[\s-]+", m.group(1).strip()) if t]
        # Walk backwards from the end of major_tokens to capture only the number phrase
        num_tokens: list[str] = []
        valid_words = set(UNITS) | set(TENS) | set(SCALES) | {"and"}
        for tok in reversed(major_tokens):
            if tok.lower() in valid_words:
                num_tokens.insert(0, tok)
            else:
                break
        major = _words_to_number(num_tokens)
        if major is not None and major > 0:
            cents = 0.0
            if m.group(2):
                minor_tokens = [t for t in re.split(r"[\s-]+", m.group(2).strip()) if t]
                minor = _words_to_number(minor_tokens)
                if minor is not None:
                    cents = minor / 100.0
            return round(major + cents, 2)

    # Generic spoken number phrase anywhere in text
    valid_words = set(UNITS) | set(TENS) | set(SCALES)
    tokens = re.findall(r"[A-Za-z]+", text)
    best_num: float | None = None
    i = 0
    while i < len(tokens):
        if tokens[i].lower() in valid_words:
            j = i
            while j < len(tokens) and (tokens[j].lower() in valid_words or tokens[j].lower() == "and"):
                j += 1
            val = _words_to_number(tokens[i:j])
            if val is not None and val > 0:
                best_num = val
                break
            i = j
        else:
            i += 1
    if best_num is not None:
        return round(best_num, 2)

    # 4. Fallback: plain decimal/integer number (avoid picking dates or 4-digit years)
    text_no_dates = re.sub(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", " ", text)
    plain_nums = re.findall(r"\b(\d{1,6}(?:\.\d{1,2})?)\b", text_no_dates)
    candidates: list[float] = []
    for raw in plain_nums:
        try:
            v = float(raw)
            if 1990 <= v <= 2100 and "." not in raw:
                continue
            if v > 0:
                candidates.append(v)
        except ValueError:
            pass
    if candidates:
        return round(candidates[-1], 2)

    return None


def parse_relative_or_iso_date(raw_date: str | None, text: str = "", today: date | None = None) -> str:
    """Normalize explicit ISO/slash/month-name dates or relative date phrases to YYYY-MM-DD."""
    ref = today or date.today()
    combined = f"{raw_date or ''} {text}".strip()
    lower = combined.lower()

    # Direct ISO YYYY-MM-DD
    if raw_date and re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date.strip()):
        try:
            datetime.strptime(raw_date.strip(), "%Y-%m-%d")
            return raw_date.strip()
        except ValueError:
            pass

    iso_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", combined)
    if iso_match:
        try:
            datetime.strptime(iso_match.group(1), "%Y-%m-%d")
            return iso_match.group(1)
        except ValueError:
            pass

    # Relative keywords (English, Tamil, and Tanglish)
    if "day before yesterday" in lower or "முந்தாநாள்" in lower:
        return (ref - timedelta(days=2)).isoformat()
    if "yesterday" in lower or "நேற்று" in lower or "நேத்து" in lower or "நேற்றைக்கு" in lower or re.search(r"\bnethu\b", lower):
        return (ref - timedelta(days=1)).isoformat()
    if "today" in lower or "இன்று" in lower or "இன்னைக்கு" in lower or "இன்றைக்கு" in lower or re.search(r"\binnaiku\b", lower):
        return ref.isoformat()
    if "tomorrow" in lower or "நாளை" in lower or "நாளைக்கு" in lower:
        return (ref + timedelta(days=1)).isoformat()

    ta_ago_match = re.search(r"(\d+)\s*(?:நாள்|நாட்கள்|நாட்களுக்கு)\s*(?:முன்னாடி|முன்)", lower)
    if ta_ago_match:
        return (ref - timedelta(days=int(ta_ago_match.group(1)))).isoformat()

    ago_match = re.search(r"\b(\d+|one|two|three|four|five|six|seven)\s+days?\s+ago\b", lower)
    if ago_match:
        raw_n = ago_match.group(1)
        n = int(raw_n) if raw_n.isdigit() else UNITS.get(raw_n, 1)
        return (ref - timedelta(days=n)).isoformat()

    last_week_day = re.search(
        r"\b(last|this)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", lower
    )
    if last_week_day:
        target_wd = WEEKDAYS[last_week_day.group(2)]
        delta = (ref.weekday() - target_wd) % 7
        if last_week_day.group(1) == "last" and delta == 0:
            delta = 7
        return (ref - timedelta(days=delta)).isoformat()

    # Numeric slash/dash dates (MM/DD/YYYY or DD/MM/YYYY or YYYY/MM/DD)
    ymd_slash = re.search(r"\b(20\d{2})/(\d{1,2})/(\d{1,2})\b", combined)
    if ymd_slash:
        try:
            d = date(int(ymd_slash.group(1)), int(ymd_slash.group(2)), int(ymd_slash.group(3)))
            return d.isoformat()
        except ValueError:
            pass

    slash_date = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2}|\d{2})\b", combined)
    if slash_date:
        p1, p2, yr = int(slash_date.group(1)), int(slash_date.group(2)), int(slash_date.group(3))
        if yr < 100:
            yr += 2000
        # Disambiguate MM/DD vs DD/MM
        month, day = (p2, p1) if p1 > 12 else (p1, p2)
        try:
            return date(yr, month, day).isoformat()
        except ValueError:
            try:
                return date(yr, day, month).isoformat()
            except ValueError:
                pass

    # Month name formats: "Dec 13, 2026" or "13 Dec 2026"
    m1 = re.search(
        r"\b([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(20\d{2}))?\b",
        combined,
    )
    if m1 and m1.group(1).lower() in MONTH_NAMES:
        mon = MONTH_NAMES[m1.group(1).lower()]
        day_num = int(m1.group(2))
        yr = int(m1.group(3)) if m1.group(3) else ref.year
        try:
            return date(yr, mon, day_num).isoformat()
        except ValueError:
            pass

    m2 = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)(?:,?\s*(20\d{2}))?\b",
        combined,
    )
    if m2 and m2.group(2).lower() in MONTH_NAMES:
        day_num = int(m2.group(1))
        mon = MONTH_NAMES[m2.group(2).lower()]
        yr = int(m2.group(3)) if m2.group(3) else ref.year
        try:
            return date(yr, mon, day_num).isoformat()
        except ValueError:
            pass

    return ref.isoformat()


def infer_transaction_type(text: str, default_type: str = "expense") -> str:
    """Infer 'income' or 'expense' from text cues."""
    lower = text.lower()
    if any(hint in lower for hint in INCOME_HINTS):
        return "income"
    if any(
        w in lower
        for w in (
            "spent",
            "paid",
            "bought",
            "purchased",
            "charged",
            "bill",
            "receipt",
            "செலவு",
            "வாங்கினேன்",
            "வாங்கியது",
            "கொடுத்தேன்",
            "கட்டணம்",
            "selavu",
            "vanginen",
        )
    ):
        return "expense"
    return default_type if default_type in ("expense", "income") else "expense"


def _is_noise_label(candidate: str) -> bool:
    low = candidate.strip().lower()
    if not low:
        return True
    if low in MONTH_NAMES or low in WEEKDAYS or low in ("the", "a", "an", "home", "work", "to", "from"):
        return True
    return any(low == p.strip() or low.startswith(p) for p in RECEIPT_NOISE_PREFIXES)


def _extract_merchant_and_item(text: str, explicit_merchant: str = "", explicit_item: str = "") -> tuple[str, str]:
    merchant = explicit_merchant.strip()
    item = explicit_item.strip()
    if not text:
        return merchant, item

    # Explicit "Merchant:" or "Vendor:" or "Store:" lines (common in OCR markdown/receipts)
    if not merchant:
        m_field = re.search(r"(?:merchant|vendor|store|payee)\s*[:\-]\s*([^\n\r,;]+)", text, re.IGNORECASE)
        if m_field:
            cand = m_field.group(1).strip()
            if not _is_noise_label(cand):
                merchant = cand

    # Spoken/natural patterns: "at Starbucks", "from Whole Foods", "to Uber"
    if not merchant:
        m_prep = re.search(
            r"\b(?:at|from|with|via)\s+([A-Z][A-Za-z0-9&'.\-]+(?:\s+[A-Z0-9][A-Za-z0-9&'.\-]+){0,3})",
            text,
        )
        if m_prep:
            candidate = m_prep.group(1).strip(" .,-")
            if not _is_noise_label(candidate):
                merchant = candidate

    if not merchant:
        # Case-insensitive fallback for lowercase transcripts: "at starbucks for coffee"
        m_prep_ci = re.search(
            r"\b(?:at|from)\s+([a-z0-9][a-z0-9&'.\-]*(?:\s+[a-z0-9&'.\-]+){0,2}?)(?=\s+(?:for|on|today|yesterday|last|this|\d)|[.,;!?]|$)",
            text,
            re.IGNORECASE,
        )
        if m_prep_ci:
            candidate = m_prep_ci.group(1).strip(" .,-")
            if not _is_noise_label(candidate):
                merchant = candidate.title()

    # Receipt header heuristic: first clean header line of multi-line OCR text (before item/table sections)
    if not merchant and "\n" in text:
        for raw_line in text.splitlines()[:5]:
            line = re.sub(r"^[#*\-\s]+", "", raw_line).strip()
            if not line or len(line) < 2 or len(line) > 55:
                continue
            if _is_noise_label(line):
                continue
            if re.fullmatch(r"[\d\s\-/:.$₹€£]+", line):
                continue
            # Do not mistake a standalone lowercase product line (e.g. "carrot") for a merchant header
            if line.islower() and " " not in line:
                continue
            merchant = line
            break

    # Invoice Purchase Order extraction (handles both newline-separated and single-line PDF layouts)
    if not item:
        po_match = re.search(
            r"\bpurchase\s+order\b[\s:\-]*(?:\d{1,10}\s+|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\s+)*([A-Za-z][A-Za-z0-9\s\-]{1,40}?)(?=\s+(?:description|unit\s+cost|qty|quantity|amount|subtotal|tax|shipping|invoice\s+total)\b|\n|$)",
            text,
            re.IGNORECASE,
        )
        if po_match:
            cand = po_match.group(1).strip(" .,-:")
            if not _is_noise_label(cand):
                item = cand

    # Item extraction: strip currency phrases first when inspecting natural-language sentences
    def _strip_currency_phrases(s: str) -> str:
        s = re.sub(
            r"(?:[$₹€£]|ரூ\.?|rs\.?|inr|usd|eur|gbp)\s*\d{1,6}(?:,\d{3})*(?:\.\d{1,2})?",
            " ",
            s,
            flags=re.IGNORECASE,
        )
        s = re.sub(
            r"\d{1,6}(?:,\d{3})*(?:\.\d{1,2})?\s*(?:dollars?|bucks?|rupees?|rs\.?|inr|euros?|pounds?|usd|eur|gbp|ரூபாய்(?:க்கு)?|ரூ\.?|rubai|roobai|rupay)",
            " ",
            s,
            flags=re.IGNORECASE,
        )
        # Strip Tamil/Tanglish standalone currency words, number words, date words, and transaction verbs
        s = re.sub(r"(?:ரூபாய்க்கு|ரூபாய்|ரூ\.?|\brubai\b|\broobai\b|\brupay\b)", " ", s, flags=re.IGNORECASE)
        tokens_clean: list[str] = []
        tamil_filler = {
            "நான்",
            "எனக்கு",
            "நேற்று",
            "நேத்து",
            "இன்று",
            "இன்னைக்கு",
            "நாளை",
            "முந்தாநாள்",
            "வாங்கினேன்",
            "வாங்கியது",
            "கொடுத்தேன்",
            "வந்தது",
            "செலவு",
            "சேர்",
            "க்கு",
            "naan",
            "nethu",
            "innaiku",
            "vanginen",
            "selavu",
            "yesterday",
            "today",
            "tomorrow",
        }
        for tok in s.split():
            low_t = tok.lower().strip(".,!?")
            if low_t in TAMIL_NUMBER_VALUES or low_t in tamil_filler:
                continue
            tokens_clean.append(tok)
        return re.sub(r"\s+", " ", " ".join(tokens_clean)).strip(" .,-:")

    if not item:
        # Pattern A: "Add Carrot for 500 Rupees", "Bought iced latte at Starbucks", "I ate biryani for 100 rupees"
        action_m = re.search(
            r"\b(?:add|log|record|bought|purchased|ordered|ate|drank|eat)\s+([^\n\r]+)",
            text,
            re.IGNORECASE,
        )
        if action_m:
            cand = action_m.group(1).strip()
            cand = re.split(
                r"\b(?:for\s+(?:[$₹€£]|\d+(?:[.,]\d+)?\b|rs\.?\b|inr\b|usd\b)|(?:at|from|on|today|yesterday|last\s+\w+|this\s+\w+)\b)",
                cand,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0]
            cand = _strip_currency_phrases(cand)
            if cand and not cand.isdigit() and len(cand) <= 80 and not _is_noise_label(cand):
                item = cand

    if not item:
        i_field = re.search(
            r"(?:item|items|memo|for|on|purchased|bought)\s*[:\-]?\s*([^\n\r]+)",
            text,
            re.IGNORECASE,
        )
        if i_field:
            raw_item = i_field.group(1).strip()
            raw_item = re.split(
                r"\b(?:at|from|on|today|yesterday|last\s+\w+|this\s+\w+)\b",
                raw_item,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0].strip(" .,-:")
            raw_item = _strip_currency_phrases(raw_item)
            if raw_item and not raw_item.isdigit() and len(raw_item) <= 80 and not _is_noise_label(raw_item):
                item = raw_item

    if not item and "\n" in text:
        # Collect candidate line items from receipt lines with prices
        line_items: list[str] = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            lower = line.lower()
            if any(k in lower for k in ("subtotal", "total", "tax", "change", "cash", "card", "visa", "date")):
                continue
            m_li = re.match(r"^([A-Za-z][A-Za-z0-9\s&'/\-]{2,40}?)\s+(?:[$₹€£]?\d+\.\d{2})\s*$", line)
            if m_li:
                cand = m_li.group(1).strip()
                if cand.lower() != merchant.lower():
                    line_items.append(cand)
        if line_items:
            item = ", ".join(line_items[:3])

    if not item:
        # Clean bilingual fallback before full raw text truncation
        cleaned_summary = _strip_currency_phrases(text)
        cleaned_summary = re.sub(
            r"\b(?:bought|purchased|spent|paid|received|added|add|ate|drank|eat)\b",
            " ",
            cleaned_summary,
            flags=re.IGNORECASE,
        )
        cleaned_summary = re.sub(r"\s+", " ", cleaned_summary).strip(" .,-:")
        if cleaned_summary and not cleaned_summary.isdigit() and len(cleaned_summary) <= 60 and not _is_noise_label(cleaned_summary):
            item = cleaned_summary
        else:
            # Fallback compact summary from first 60 chars of text
            compact = re.sub(r"\s+", " ", text).strip()
            if merchant and compact.lower() != merchant.lower():
                item = compact[:60]
            elif merchant:
                item = f"Purchase at {merchant}"
            else:
                item = compact[:60] if compact else "Transaction"

    return merchant, item


def extract_transaction_fields(
    *,
    source: str,
    raw_text: str = "",
    payload: dict[str, Any] | None = None,
    default_type: str = "expense",
) -> dict[str, Any]:
    """Stage 1: Normalize manual, OCR, or voice input into a canonical transaction draft."""
    data = payload or {}
    text = (raw_text or data.get("text") or data.get("description") or "").strip()

    explicit_type = data.get("type")
    tx_type = explicit_type if explicit_type in ("expense", "income") else infer_transaction_type(text, default_type)

    raw_amount = data.get("amount")
    amount: float | None = None
    if raw_amount is not None and raw_amount != "":
        try:
            amount = round(float(raw_amount), 2)
        except (TypeError, ValueError):
            amount = None
    if amount is None and text:
        amount = parse_spoken_amount(text)

    explicit_merchant = str(data.get("merchant") or "").strip()
    explicit_item = str(data.get("item") or "").strip()
    merchant, item = _extract_merchant_and_item(text, explicit_merchant, explicit_item)

    if not item and explicit_merchant:
        item = f"{'Income from' if tx_type == 'income' else 'Purchase at'} {explicit_merchant}"

    tx_date = parse_relative_or_iso_date(data.get("date"), text)
    description = str(data.get("description") or "").strip()
    if not description and text:
        description = re.sub(r"\s+", " ", text).strip()[:300]

    return {
        "source": source,
        "type": tx_type,
        "amount": amount if amount is not None else 0.0,
        "item": item.strip(),
        "merchant": merchant.strip(),
        "merchant_key": normalize_merchant_key(merchant),
        "date": tx_date,
        "description": description,
        "category_override": data.get("category") or None,
        "subcategory_override": data.get("subcategory") or None,
    }
