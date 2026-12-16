import re
from typing import Optional

import httpx

from app.config import get_settings

settings = get_settings()

TELUGU_RANGE = re.compile(r"[\u0C00-\u0C7F]")
DEVANAGARI_RANGE = re.compile(r"[\u0900-\u097F]")

ROMANIZED_TELUGU_MARKERS = {
    "kavali", "bagundi", "baagundi", "konchem", "koncham", "ayyindi", "anna", "ivvandi",
    "cheppandi", "entha", "tamarind", "kani", "kaani", "chala", "meeru", "nenu",
    "randi", "vellandi", "manchiga", "karam", "podi", "perugu", "neellu",
    "oka", "okati", "rendu", "moodu", "nalugu", "aidu", "takkuva", "ekkuva",
    "vaddu", "oddu", "lekunda", "ullipaya", "ullipayalu", "inkoka", "inko",
    "inkokati", "maroka", "maro", "finalga", "kaadu", "kadu",
}
ROMANIZED_HINDI_MARKERS = {
    "ek", "do", "teen", "char", "chaar", "paanch", "panch", "bina", "aur", "bhaiya",
    "chahiye", "le", "aao", "lao", "kitna", "bhai", "nahi", "thoda", "kam", "jyada",
    "zyada", "teekha", "meetha", "pani", "pyaaz", "pyaz", "achha", "accha", "bahut",
    "dena", "dijiye", "karo", "kardo", "hatado", "hatao", "dusra", "doosra",
}

PHRASE_TRANSLATIONS = {
    # Telugu / Mixed Telugu -> English
    "biryani taste chala bagundi, kani service konchem late ayyindi": {
        "en": "The biryani tasted very good, but the service was a bit late.",
        "hi": "बिरयानी का स्वाद बहुत अच्छा था, लेकिन सर्विस थोड़ी देर से मिली।",
        "te": "బిర్యానీ రుచి చాలా బాగుంది, కానీ సర్వీస్ కొంచెం ఆలస్యమైంది.",
    },
    "konchem drinking water and extra spoons ivvandi": {
        "en": "Please bring some drinking water and extra spoons.",
        "hi": "कृपया थोड़ा पीने का पानी और अतिरिक्त चम्मच लाइए।",
        "te": "దయచేసి కొంచెం తాగునీరు మరియు అదనపు స్పూన్లు ఇవ్వండి.",
    },
    # Waiter -> Customer common phrases
    "your order will be ready in 10 minutes": {
        "en": "Your order will be ready in 10 minutes.",
        "te": "మీ ఆర్డర్ 10 నిమిషాల్లో సిద్ధంగా ఉంటుంది.",
        "hi": "आपका ऑर्डर 10 मिनट में तैयार हो जाएगा।",
    },
    "would you like less spicy or regular?": {
        "en": "Would you like less spicy or regular?",
        "te": "మీకు తక్కువ కారం కావాలా లేక సాధారణంగా కావాలా?",
        "hi": "क्या आप कम तीखा पसंद करेंगे या सामान्य?",
    },
    "please wait a moment, i am checking with the kitchen": {
        "en": "Please wait a moment, I am checking with the kitchen.",
        "te": "దయచేసి ఒక నిమిషం వేచి ఉండండి, నేను కిచెన్‌లో తనిఖీ చేస్తున్నాను.",
        "hi": "कृपया एक मिनट रुकें, मैं किचन से जांच कर रहा हूं।",
    },
    "మీ ఆర్డర్ 10 నిమిషాల్లో సిద్ధంగా ఉంటుంది": {
        "en": "Your order will be ready in 10 minutes.",
        "hi": "आपका ऑर्डर 10 मिनट में तैयार हो जाएगा.",
    },
    "మీ ఆర్డర్ సిద్ధంగా ఉంది": {
        "en": "Your order is ready.",
        "hi": "आपका ऑर्डर तैयार है.",
    },
    "మీకు తక్కువ కారం కావాలా లేక సాధారణంగా కావాలా": {
        "en": "Would you like it less spicy or regular?",
        "hi": "क्या आप कम तीखा पसंद करेंगे या सामान्य?",
    },
    "దయచేసి ఒక నిమిషం వేచి ఉండండి": {
        "en": "Please wait a moment.",
        "hi": "कृपया एक मिनट रुकें.",
    },
    "ధన్యవాదాలు": {
        "en": "Thank you.",
        "hi": "धन्यवाद.",
    },
    "నమస్కారం": {
        "en": "Hello.",
        "hi": "नमस्ते.",
    },
    "భోజనం చాలా బాగుంది కానీ సర్వీస్ ఆలస్యమైంది": {
        "en": "The food was excellent but the service was slow.",
        "hi": "खाना बहुत अच्छा था लेकिन सर्विस देर से मिली.",
    },
    "భోజనం బాగుంది": {
        "en": "The food was good.",
        "hi": "खाना अच्छा था.",
    },
    "సర్వీస్ ఆలస్యమైంది": {
        "en": "The service was slow.",
        "hi": "सर्विस देर से मिली.",
    },
    "खाना बहुत अच्छा था लेकिन सेवा देर से मिली": {
        "en": "The food was excellent but the service was slow.",
        "te": "భోజనం చాలా బాగుంది కానీ సర్వీస్ ఆలస్యమైంది.",
    },
    "खाना अच्छा था": {
        "en": "The food was good.",
        "te": "భోజనం బాగుంది.",
    },
}

TOKEN_GLOSSARY = {
    "en": {
        "do": "two", "ek": "one", "teen": "three", "char": "four", "paanch": "five",
        "bina": "without", "aur": "and", "ke": "", "ka": "", "bhaiya": "brother",
        "anna": "brother", "kavali": "please (needed)", "konchem": "a little",
        "ivvandi": "please give", "le": "bring", "aao": "", "bill": "bill",
        "chala": "very", "bagundi": "good", "baagundi": "good", "kani": "but",
        "ayyindi": "happened", "late": "late", "taste": "taste", "onion": "onions",
        "pyaaz": "onions", "pyaz": "onions", "pani": "water", "teekha": "spicy",
        "kam": "less", "jyada": "extra", "mirchi": "chilli", "namaste": "hello",
        "dhanyavaad": "thank you", "shukriya": "thank you",
        "నమస్కారం": "hello",
        "ధన్యవాదాలు": "thank you",
        "దయచేసి": "please",
        "నీళ్ళు": "water",
        "బిల్లు": "bill",
        "సిద్ధం": "ready",
        "సిద్ధంగా": "ready",
        "ఉంటుంది": "will be",
        "మినిట": "minute",
        "నిమిషాలు": "minutes",
        "నిమిషాల్లో": "minutes",
        "ఆర్డర్": "order",
        "మీ": "your",
        "మాకు": "for us",
        "తీసుకోండి": "please take",
        "ఇవ్వండి": "please give",
        "కావాలి": "needed",
        "వద్దు": "no",
        "తక్కువ": "less",
        "తక్కువగా": "less",
        "కారం": "spicy",
        "సర్వీస్": "service",
        "భోజనం": "food",
        "బాగుంది": "good",
        "కొంచెం": "a little",
        "కాస్త": "a little",
        "ఆలస్యమైంది": "is late",
        "ఒక": "one",
        "ఒక్క": "one",
        "ఒకటి": "one",
        "రెండు": "two",
        "మూడు": "three",
        "నాలుగు": "four",
        "ఐదు": "five",
        "ఇంకొకటి": "another",
        "ఇంకో": "another",
        "ప్లేట్": "plate",
        "ప్లేట్లు": "plates",
        "ఇడ్లీలు": "idlis",
        "ఇడ్లీ": "idli",
        "మసాలా": "masala",
        "దోసలు": "dosas",
        "దోసెలు": "dosas",
        "దోశలు": "dosas",
        "దోసలో": "in dosa",
        "దోసాలో": "in dosa",
        "దోశలో": "in dosa",
        "దోస": "dosa",
        "దోసా": "dosa",
        "చికెన్": "chicken",
        "బిర్యానీలు": "biryanis",
        "బిర్యానీ": "biryani",
        "లో": "in",
        "ఆనియన్స్": "onions",
        "ఉల్లిపాయలు": "onions",
        "ఉల్లిపాయలతో": "with onions",
        "లేకుండా": "without",
        "వేయండి": "put",
        "ఎక్స్ట్రా": "extra",
        "ఎక్కువ": "extra",
        "నిమ్మకాయ": "lemon",
        "లెమన్": "lemon",
        "లస్సీలు": "lassis",
        "లస్సీ": "lassi",
        "కాఫీ": "coffee",
        "ఫైనల్గా": "finally",
        "చివరిగా": "finally",
        "మొత్తంగా": "finally",
        "అండ్": "and",
        "మరియు": "and",
        "ఒక": "one",
        "एक": "one", "दो": "two", "तीन": "three", "चार": "four", "पांच": "five", "पाँच": "five",
        "पनीर": "paneer", "बटर": "butter", "मसाला": "masala", "नान": "naan",
        "चिकन": "chicken", "बिरयानी": "biryani", "लस्सी": "lassi", "डोसा": "dosa",
        "इडली": "idli", "और": "and", "बिना": "without", "प्याज": "onions", "प्याज़": "onions",
        "कम": "less", "ज्यादा": "extra", "ज़्यादा": "extra", "तीखा": "spicy",
        "दीजिए": "please give", "चाहिए": "needed", "हटाओ": "remove", "कैंसल": "cancel",
    },
    "hi": {
        "hello": "नमस्ते", "two": "दो", "one": "एक", "three": "तीन",
        "less spicy": "कम तीखा", "extra spicy": "ज़्यादा तीखा", "no onions": "बिना प्याज़",
        "water": "पानी", "bill": "बिल", "thank you": "धन्यवाद", "please": "कृपया",
        "chicken biryani": "चिकन बिरयानी", "fresh lime soda": "फ्रेश लाइम सोडा",
        "ready": "तैयार", "minutes": "मिनट", "order": "ऑर्डर", "sir": "सर", "madam": "मैडम",
    },
    "te": {
        "hello": "నమస్కారం", "two": "రెండు", "one": "ఒకటి", "three": "మూడు",
        "less spicy": "తక్కువ కారం", "extra spicy": "ఎక్కువ కారం", "no onions": "ఉల్లిపాయలు లేకుండా",
        "water": "నీళ్ళు", "bill": "బిల్లు", "thank you": "ధన్యవాదాలు", "please": "దయచేసి",
        "chicken biryani": "చికెన్ బిర్యానీ", "fresh lime soda": "ఫ్రెష్ లైమ్ సోడా",
        "ready": "సిద్ధం", "minutes": "నిమిషాలు", "order": "ఆర్డర్", "sir": "సార్", "madam": "మేడమ్",
    },
}


def detect_language(text: str) -> str:
    has_te = bool(TELUGU_RANGE.search(text))
    has_hi = bool(DEVANAGARI_RANGE.search(text))
    tokens = set(re.findall(r"[a-zA-Z]+", text.lower()))
    te_hits = len(tokens & ROMANIZED_TELUGU_MARKERS)
    hi_hits = len(tokens & ROMANIZED_HINDI_MARKERS)

    if has_te and not has_hi:
        return "te-en" if len(tokens) >= 2 else "te"
    if has_hi and not has_te:
        return "hi-en" if len(tokens) >= 2 else "hi"
    if te_hits > 0 and te_hits >= hi_hits:
        return "te-en"
    if hi_hits > 0:
        return "hi-en"
    return "en"


def _sarvam_lang_code(code: str) -> str:
    base = code.split("-")[0].lower()
    mapping = {"en": "en-IN", "te": "te-IN", "hi": "hi-IN"}
    return mapping.get(base, "en-IN")


def _translate_telugu_clause_to_en(clause: str) -> str:
    """Translate a single Telugu/mixed clause while preserving per-clause quantities and customizations."""
    c = clause.strip()
    if not c:
        return ""
    qty_map = [
        (r"(?:ఒక|ఒక్క|ఒకటి)", "one"),
        (r"రెండు", "two"),
        (r"మూడు", "three"),
        (r"నాలుగు", "four"),
        (r"ఐదు", "five"),
    ]
    qty_word = ""
    for pat, word in qty_map:
        if re.search(pat, c):
            qty_word = word
            break
    if not qty_word:
        m_num = re.search(r"\b([1-9][0-9]?)\b", c)
        if m_num:
            qty_word = m_num.group(1)

    has_plate = bool(re.search(r"ప్లేట్(?:లు)?", c))
    in_loc = bool(re.search(r"(?:దోస|దోసా|దోశ|బిర్యానీ|ఇడ్లీ)లో", c))

    dish = ""
    if "మసాలా" in c and re.search(r"దో[సశ]ా?ె?(?:లు|లో)?", c):
        dish = "masala dosa"
    elif "ఆనియన్" in c and re.search(r"దో[సశ]ా?ె?(?:లు|లో)?", c):
        dish = "onion dosa"
    elif re.search(r"దో[సశ]ా?ె?(?:లు|లో)?", c):
        dish = "dosa"
    elif "ఇడ్లీ" in c:
        dish = "idli"
    elif "లస్సీ" in c:
        dish = "sweet lassi" if ("తీపి" in c or "sweet" in c.lower()) else "lassi"
    elif "కాఫీ" in c:
        dish = "coffee"
    elif "చికెన్" in c and "బిర్యానీ" in c:
        dish = "chicken biryani"
    elif "మటన్" in c and "బిర్యానీ" in c:
        dish = "mutton biryani"
    elif "వెజ్" in c and "బిర్యానీ" in c:
        dish = "veg biryani"
    elif "బిర్యానీ" in c:
        dish = "biryani"

    mods: list[str] = []
    if re.search(r"ఆనియన్|ఉల్లిపాయ", c):
        if re.search(r"వద్దు|లేకుండా", c):
            mods.append("no onions")
        elif re.search(r"తక్కువ|కాస్త|కొంచెం|takkuva", c):
            mods.append("less onions")
        elif re.search(r"ఎక్స్ట్రా|ఎక్కువ|ekkuva", c):
            mods.append("extra onions")
    if re.search(r"ఎక్స్ట్రా|ఎక్కువ", c) and re.search(r"లెమన్|నిమ్మ", c):
        mods.append("extra lemon")
    if re.search(r"తక్కువ|కొంచెం", c) and "కారం" in c:
        mods.append("less spicy")
    elif re.search(r"ఎక్కువ|ఎక్స్ట్రా", c) and "కారం" in c:
        mods.append("extra spicy")

    if dish:
        parts: list[str] = []
        if in_loc and not qty_word:
            parts.append(f"in {dish}")
        else:
            prefix = f"{qty_word} " if qty_word else ""
            unit = "plates " if (has_plate and qty_word and qty_word != "one") else ("plate " if has_plate else "")
            parts.append(f"{prefix}{unit}{dish}".strip())
        parts.extend(mods)
        return ", ".join(parts)

    if mods:
        prefix = f"{qty_word} " if qty_word else ("another " if "ఇంకొకటి" in c else "")
        return f"{prefix}{', '.join(mods)}".strip()
    return ""


def _deterministic_translate(text: str, source_language: str, target_language: str) -> str:
    norm = re.sub(r"\s+", " ", text.strip().lower()).rstrip(".!?")
    target_base = target_language.split("-")[0].lower()

    if norm in PHRASE_TRANSLATIONS and target_base in PHRASE_TRANSLATIONS[norm]:
        return PHRASE_TRANSLATIONS[norm][target_base]

    if source_language.split("-")[0].lower() == "te" and target_base == "en":
        # Clause-by-clause translation preserves per-dish quantities and per-line customizations
        subclauses = [s.strip() for s in re.split(r"[,.;!?।\n]+|\s+(?:అండ్|మరియు|and)\s+", text) if s.strip()]
        translated_clauses = [t for t in (_translate_telugu_clause_to_en(sc) for sc in subclauses) if t]
        if translated_clauses and len(translated_clauses) == len(subclauses):
            return ", ".join(translated_clauses)

    if source_language.split("-")[0].lower() == target_base and source_language in ("en", "te", "hi"):
        return text

    glossary = TOKEN_GLOSSARY.get(target_base, {})
    translated = text
    # Sort multi-word phrases first
    for src_phrase in sorted(glossary.keys(), key=len, reverse=True):
        tgt_phrase = glossary[src_phrase]
        if re.search(r"[^\x00-\x7F]", src_phrase):
            translated = re.sub(re.escape(src_phrase), tgt_phrase, translated, flags=re.I)
            continue
        pattern = re.compile(rf"\b{re.escape(src_phrase)}\b", re.IGNORECASE)
        translated = pattern.sub(tgt_phrase, translated)
    translated = re.sub(r"\s+", " ", translated).strip()
    return translated or text


async def translate_text(
    text: str,
    *,
    source_language: str = "auto",
    target_language: str = "en",
) -> dict:
    detected = detect_language(text) if source_language == "auto" else source_language
    if detected.split("-")[0].lower() == target_language.split("-")[0].lower():
        return {
            "source_language": detected,
            "target_language": target_language,
            "original_text": text,
            "translated_text": text,
            "provider": "identity",
            "is_simulated": False,
        }

    # Connected mode: Sarvam AI Mayura translation
    if settings.SARVAM_API_KEY:
        headers = {"api-subscription-key": settings.SARVAM_API_KEY, "Content-Type": "application/json"}
        payload = {
            "input": text,
            "source_language_code": _sarvam_lang_code(detected),
            "target_language_code": _sarvam_lang_code(target_language),
            "model": settings.SARVAM_TRANSLATE_MODEL,
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(f"{settings.SARVAM_BASE_URL}/translate", headers=headers, json=payload)
            if resp.status_code >= 400:
                raise RuntimeError(f"Sarvam translation failed ({resp.status_code}): {resp.text}")
            data = resp.json()
            return {
                "source_language": detected,
                "target_language": target_language,
                "original_text": text,
                "translated_text": data.get("translated_text", text),
                "provider": "sarvam",
                "is_simulated": False,
            }

    translated = _deterministic_translate(text, detected, target_language)
    return {
        "source_language": detected,
        "target_language": target_language,
        "original_text": text,
        "translated_text": translated,
        "provider": "demo_deterministic",
        "is_simulated": True,
    }
