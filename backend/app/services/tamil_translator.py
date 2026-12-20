"""Tamil-to-English pre-pipeline converter for Google STT & Tamil voice transcripts."""

from __future__ import annotations

import importlib.util
import re
from typing import Any

import requests

from app.services.extractor import TAMIL_NUMBER_VALUES

TAMIL_TRANSLATION_MAP: dict[str, str] = {
    # Pronouns, question words & verbs
    "நான்": "",
    "எனக்கு": "",
    "என்": "my",
    "எவ்வளவு": "how much",
    "மொத்தம்": "total",
    "பட்ஜெட்": "budget",
    "சேமிப்பு": "savings",
    "கடை": "merchant",
    "வகை": "category",
    "நிலுவையில்": "pending",
    "காட்டு": "show",
    "இன்றைக்கு": "today",
    "இன்னைக்கு": "today",
    "இன்று": "today",
    "நேற்றைக்கு": "yesterday",
    "நேற்று": "yesterday",
    "நேத்து": "yesterday",
    "முந்தாநாள்": "day before yesterday",
    "நாளைக்கு": "tomorrow",
    "நாளை": "tomorrow",
    "வாங்கினேன்": "bought",
    "வாங்குனேன்": "bought",
    "வாங்கியது": "bought",
    "வாங்கி": "bought",
    "கொடுத்தேன்": "paid",
    "கட்டினேன்": "paid",
    "கட்டுனேன்": "paid",
    "போட்டேன்": "paid",
    "சாப்பிட்டேன்": "ate",
    "சாப்டேன்": "ate",
    "சாப்பிட்டோம்": "ate",
    "சாப்பிட": "eat",
    "குடித்தேன்": "drank",
    "குடிச்சேன்": "drank",
    "செலவு": "spent",
    "செலவுகள்": "expenses",
    "செலவழித்தேன்": "spent",
    "செலவானது": "spent",
    "செய்தேன்": "",
    "பண்ணேன்": "",
    "பண்ணினேன்": "",
    "ஆச்சு": "",
    "ஆயிடுச்சு": "",
    "சம்பாதித்தேன்": "earned",
    "வந்தது": "received",
    "வந்துச்சு": "received",
    "கிடைத்தது": "received",
    "சேர்": "add",
    # Currency & postpositions
    "ரூபாய்க்கு": "rupees",
    "ரூபாய்க்கி": "rupees",
    "ரூபாய்": "rupees",
    "ரூவாய்க்கு": "rupees",
    "ரூவாய்க்கி": "rupees",
    "ரூவா": "rupees",
    "ரூபா": "rupees",
    "ரூ": "rupees",
    "க்கு": "",
    "க்கி": "",
    "க்காக": "",
    "இல்": "",
    "உக்கு": "",
    "லிருந்து": "",
    "இருந்து": "",
    # Income
    "சம்பளம்": "salary",
    "வருமானம்": "income",
    "வரவு": "income",
    "போனஸ்": "bonus",
    "ரீபண்ட்": "refund",
    # Produce & Groceries
    "பீன்ஸ்": "beans",
    "கேரட்": "carrot",
    "தக்காளி": "tomato",
    "உருளைக்கிழங்கு": "potato",
    "வெங்காயம்": "onion",
    "முட்டைகோஸ்": "cabbage",
    "கத்திரிக்காய்": "brinjal",
    "வெண்டைக்காய்": "okra",
    "இஞ்சி": "ginger",
    "பூண்டு": "garlic",
    "காய்கறி": "vegetables",
    "காய்கறிகள்": "vegetables",
    "பழம்": "fruits",
    "பழங்கள்": "fruits",
    "ஆப்பிள்": "apple",
    "வாழைப்பழம்": "banana",
    "கீரை": "spinach",
    "மளிகை": "groceries",
    "பால்": "milk",
    "அரிசி": "rice",
    "முட்டை": "eggs",
    "சர்க்கரை": "sugar",
    "எண்ணெய்": "oil",
    "மீன்": "fish",
    "கோழி": "chicken",
    "சிக்கன்": "chicken",
    "மட்டன்": "mutton",
    "இறால்": "prawns",
    "தயிர்": "curd",
    "நெய்": "ghee",
    "உப்பு": "salt",
    "பருப்பு": "dal",
    "மசாலா": "masala",
    "மாவு": "flour",
    "பீட்ரூட்": "beetroot",
    "மாம்பழம்": "mango",
    "தேங்காய்": "coconut",
    "கொத்தமல்லி": "coriander",
    "கருவேப்பிலை": "curry leaves",
    "சோப்பு": "soap",
    "ரொட்டி": "bread",
    "பிரெட்": "bread",
    "சூப்பர்மார்க்கெட்": "supermarket",
    # Dining
    "காபி": "coffee",
    "டீ": "tea",
    "தேநீர்": "tea",
    "ஜூஸ்": "juice",
    "சாப்பாடு": "meal",
    "உணவு": "food",
    "பிரியாணி": "biryani",
    "தோசை": "dosa",
    "இட்லி": "idli",
    "பரோட்டா": "parotta",
    "பொங்கல்": "pongal",
    "பூரி": "poori",
    "சப்பாத்தி": "chapati",
    "வடை": "vada",
    "பஜ்ஜி": "bajji",
    "பாயசம்": "payasam",
    "கேக்": "cake",
    "ஸ்வீட்": "sweets",
    "ஹோட்டல்": "restaurant",
    # Transport
    "ஆட்டோ": "auto",
    "பஸ்": "bus",
    "பேருந்து": "bus",
    "ரயில்": "train",
    "மெட்ரோ": "metro",
    "பெட்ரோல்": "petrol",
    "டீசல்": "diesel",
    "கார்": "cab",
    "கேப்": "cab",
    "டோல்": "toll",
    # Housing & Utilities
    "வாடகை": "rent",
    "மின்சாரம்": "electricity",
    "கரண்ட்": "electricity",
    "தண்ணீர்": "water",
    "இன்டர்நெட்": "internet",
    "ரீசார்ஜ்": "recharge",
    "சிலிண்டர்": "gas cylinder",
    # Healthcare / Shopping / Education
    "மருந்து": "medicine",
    "மருத்துவமனை": "hospital",
    "டாக்டர்": "doctor",
    "பார்மசி": "pharmacy",
    "துணி": "clothes",
    "சட்டை": "shirt",
    "சேலை": "saree",
    "ஷூ": "shoes",
    "ஷாப்பிங்": "shopping",
    "புத்தகம்": "book",
    "சினிமா": "movie",
    "படம்": "movie",
    "ஜிம்": "gym",
    "விமானம்": "flight",
}

# Common Tamil suffix stripping for nouns (e.g. பீன்ஸ்க்கு -> பீன்ஸ், ரூபாய்க்கி -> ரூபாய்)
_TAMIL_CASE_SUFFIXES = ("க்கி", "க்கு", "க்காக", "க்க", "இல்", "உக்கு", "லிருந்து", "இருந்து", "க்")


def contains_tamil(text: str) -> bool:
    """Return True if text contains any Tamil Unicode block characters (U+0B80..U+0BFF)."""
    return any("\u0B80" <= ch <= "\u0BFF" for ch in (text or ""))


def _strip_tamil_case_suffix(word: str) -> str:
    if word in TAMIL_TRANSLATION_MAP or word in TAMIL_NUMBER_VALUES:
        return word
    for suf in _TAMIL_CASE_SUFFIXES:
        if word.endswith(suf) and len(word) > len(suf) + 1:
            stem = word[: -len(suf)]
            if stem in TAMIL_TRANSLATION_MAP or stem in TAMIL_NUMBER_VALUES:
                return stem
    return word


_TAMIL_MULTIWORD_PHRASES: tuple[tuple[str, str], ...] = (
    ("இந்த மாதம்", "this month"),
    ("இந்த மாத", "this month"),
    ("போன மாதம்", "last month"),
    ("கடந்த மாதம்", "last month"),
    ("இந்த வாரம்", "this week"),
    ("இந்த வார", "this week"),
    ("போன வாரம்", "last week"),
    ("கடந்த வாரம்", "last week"),
    ("இந்த வருடம்", "this year"),
    ("இந்த ஆண்டு", "this year"),
    ("கடந்த வருடம்", "last year"),
)


def _rule_based_tamil_to_english(text: str) -> str:
    """Convert Tamil/Tanglish financial phrases deterministically into English."""
    pre = text.strip()
    for ta_phrase, en_phrase in _TAMIL_MULTIWORD_PHRASES:
        pre = pre.replace(ta_phrase, f" {en_phrase} ")
    raw_tokens = [t.strip(".,!?") for t in re.split(r"\s+", pre) if t.strip(".,!?")]
    out_tokens: list[str] = []
    i = 0
    while i < len(raw_tokens):
        tok = _strip_tamil_case_suffix(raw_tokens[i])
        low = tok.lower()

        # Combine contiguous Tamil number words (e.g. ஐந்நூறு -> 500, இரண்டு ஆயிரம் -> 2000)
        if low in TAMIL_NUMBER_VALUES:
            j = i
            total = 0
            while j < len(raw_tokens):
                nxt = _strip_tamil_case_suffix(raw_tokens[j]).lower()
                if nxt not in TAMIL_NUMBER_VALUES:
                    break
                val = TAMIL_NUMBER_VALUES[nxt]
                if val in (1000, 100000) and 0 < total < val:
                    total *= val
                else:
                    total += val
                j += 1
            if total > 0:
                out_tokens.append(str(total))
                i = j
                continue

        if tok in TAMIL_TRANSLATION_MAP:
            mapped = TAMIL_TRANSLATION_MAP[tok]
            if mapped:
                out_tokens.append(mapped)
        elif low in TAMIL_TRANSLATION_MAP:
            mapped = TAMIL_TRANSLATION_MAP[low]
            if mapped:
                out_tokens.append(mapped)
        else:
            out_tokens.append(tok)
        i += 1

    # Normalize spacing & reorder slightly for cleaner downstream item extraction
    cleaned = re.sub(r"\s+", " ", " ".join(out_tokens)).strip()
    return cleaned or text


def translate_tamil_to_english(text: str, use_external: bool = True) -> dict[str, Any]:
    """
    Convert Tamil text to English before passing it to the Unified Pipeline.
    Uses deep_translator (Google Translate) if installed and online, with offline dictionary fallback.
    """
    src = (text or "").strip()
    if not src:
        return {"english_text": "", "translation_engine": "none"}

    if not contains_tamil(src):
        # Still normalize Tanglish tokens if present
        norm = _rule_based_tamil_to_english(src)
        return {"english_text": norm, "translation_engine": "tanglish-normalizer"}

    if use_external:
        if importlib.util.find_spec("deep_translator") is not None:
            try:
                from deep_translator import GoogleTranslator  # type: ignore

                translated = GoogleTranslator(source="ta", target="en").translate(src)
                if isinstance(translated, str) and translated.strip():
                    return {
                        "english_text": translated.strip(),
                        "translation_engine": "google-translate",
                    }
            except Exception:
                pass

        try:
            resp = requests.get(
                "https://translate.googleapis.com/translate_a/single",
                params={"client": "gtx", "sl": "ta", "tl": "en", "dt": "t", "q": src},
                timeout=3.5,
            )
            if resp.ok:
                data = resp.json()
                if isinstance(data, list) and data and isinstance(data[0], list):
                    translated = "".join(
                        str(seg[0]) for seg in data[0] if isinstance(seg, list) and seg and seg[0]
                    ).strip()
                    if translated:
                        return {
                            "english_text": translated,
                            "translation_engine": "google-translate-http",
                        }
        except Exception:
            pass

    return {
        "english_text": _rule_based_tamil_to_english(src),
        "translation_engine": "tamil-en-dictionary",
    }
