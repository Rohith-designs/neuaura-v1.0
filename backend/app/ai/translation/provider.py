import re
from typing import Optional

import httpx

from app.config import get_settings

settings = get_settings()

TELUGU_RANGE = re.compile(r"[\u0C00-\u0C7F]")
DEVANAGARI_RANGE = re.compile(r"[\u0900-\u097F]")

ROMANIZED_TELUGU_MARKERS = {
    "kavali", "bagundi", "baagundi", "konchem", "ayyindi", "anna", "ivvandi",
    "cheppandi", "entha", "tamarind", "kani", "kaani", "chala", "meeru", "nenu",
    "randi", "vellandi", "manchiga", "karam", "podi", "perugu", "neellu",
}
ROMANIZED_HINDI_MARKERS = {
    "ek", "do", "teen", "char", "paanch", "bina", "aur", "bhaiya", "chahiye",
    "le", "aao", "lao", "kitna", "bhai", "nahi", "thoda", "kam", "jyada",
    "teekha", "meetha", "pani", "pyaaz", "pyaz", "achha", "accha", "bahut",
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
        "తక్కువ": "less",
        "కారం": "spicy",
        "సర్వీస్": "service",
        "భోజనం": "food",
        "బాగుంది": "good",
        "కొంచెం": "a little",
        "ఆలస్యమైంది": "is late",
        "ఒక": "one",
        "ఒక్క": "one",
        "రెండు": "two",
        "మూడు": "three",
        "ప్లేట్": "plate",
        "ఇడ్లీ": "idli",
        "మసాలా": "masala",
        "దోస": "dosa",
        "దోసా": "dosa",
        "దోసలో": "dosa",
        "లో": "in",
        "ఆనియన్స్": "onions",
        "ఉల్లిపాయలు": "onions",
        "కొంచెం": "little",
        "తక్కువ": "less",
        "తగ్గించ": "less",
        "వేయండి": "make",
        "వద్దు": "no",
        "లేకుండా": "without",
        "ఎక్స్ట్రా": "extra",
        "లెమన్": "lemon",
        "లస్సీ": "lassi",
        "ఫైనల్గా": "finally",
        "చివరిగా": "finally",
        "మొత్తంగా": "finally",
        "అండ్": "and",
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


def _deterministic_translate(text: str, source_language: str, target_language: str) -> str:
    norm = re.sub(r"\s+", " ", text.strip().lower()).rstrip(".!?")
    target_base = target_language.split("-")[0].lower()

    if source_language.split("-")[0].lower() == "te" and target_base == "en":
        normalized: list[str] = []
        quantity = "one"
        if "రెండు" in text or "2" in text:
            quantity = "two"
        elif "మూడు" in text or "3" in text:
            quantity = "three"
        normalized_items: list[str] = []
        if "మసాలా" in text and "దోస" in text:
            parts = [f"{quantity} masala dosa"]
            if re.search(r"ఆనియన్స్|ఆనియన్|ఉల్లిపాయ", text) and re.search(r"తక్కువ|కాస్త|కొంచెం|takkuva", text):
                parts.append("less onions")
            if re.search(r"వద్దు|లేకుండా", text):
                parts.append("no onions")
            if re.search(r"ఎక్స్ట్రా|ఎక్కువ", text) and re.search(r"లెమన్|నిమ్మ", text):
                parts.append("extra lemon")
            normalized_items.append(", ".join(parts))
        if "ఇడ్లీ" in text:
            normalized_items.append("one idli")
        if "లస్సీ" in text:
            normalized_items.append("one sweet lassi" if "తీపి" in text or "sweet" in text.lower() else "one lassi")
        if "కాఫీ" in text:
            normalized_items.append("one coffee")
        if "బిర్యానీ" in text:
            normalized_items.append(f"{quantity} biryani")
        if normalized_items:
            return ", and ".join(normalized_items)

    if norm in PHRASE_TRANSLATIONS and target_base in PHRASE_TRANSLATIONS[norm]:
        return PHRASE_TRANSLATIONS[norm][target_base]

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
