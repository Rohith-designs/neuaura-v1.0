"""Question-guided customer ratings. An inferred score is never a guest vote."""

import re

TOPICS = {
    "overall_experience": r"overall|experience|anubhavam|అనుభవం|अनुभव",
    "spice_preference": r"spicy|spice|chilli|chili|mirchi|karam|teekha|కారం|तीखा",
    "food_temperature": r"cold|lukewarm|temperature|thanda|చల్లగా|ठंडा",
    "service_speed": r"\b(?:service|speed|slow|minutes?|wait|waited|time|late|quick|fast|delay|delayed|took too long|too long|der|alasyam)\b|సర్వీస్|సేవ|ఆలస్యం|सेवा|सर्विस|देर",
    "staff_behaviour": r"staff|waiter|server|friendly|rude|polite|behaviou?r|సిబ్బంది|स्टाफ",
    "portion_size": r"portion|quantity|serving size|పరిమాణం|मात्रा",
    "cleanliness": r"clean|dirty|hygiene|washroom|పరిశుభ్ర|सफाई",
    "ambience": r"ambien[ct]e|atmosphere|music|noise|seating|వాతావరణం|माहौल",
    "pricing": r"pric|expensive|value|cost|worth|overpriced|ధర|कीमत|दाम",
    "food_quality": r"food|taste|dosa|biryani|idli|lassi|fresh|tasty|delicious|meal|sambar|dishes|dish\b|రుచి|ఆహారం|खाना|स्वाद",
}
NUM = {
    x: i
    for i, words in enumerate(
        (
            "one ek okati ఒకటి एक",
            "two do rendu రెండు दो",
            "three teen moodu మూడు तीन",
            "four chaar char nalugu నాలుగు चार",
            "five paanch panch aidu ఐదు पांच पाँच",
        ),
        1,
    )
    for x in words.split()
}
N = r"(?<![\w.])([0-9]+|" + "|".join(NUM) + r")(?![\w.](?=\d)|\w)"
SCORE = re.compile(
    N
    + r"\s*(?:out of\s*|/\s*|mein se\s*)"
    + N
    + r"|"
    + N
    + r"\s*(?:stars?|स्टार|స్టార్లు)",
    re.I,
)


def number(x):
    return int(x) if x.isdigit() and len(x) < 4 else NUM.get(x.casefold(), 0)


def explicit(text, prompted):
    hits = []
    text = re.sub(
        r"(?:5|five|paanch|पांच|ఐదు)\s+(?:mein se|me se|में से|lo|లో)\s+" + N,
        lambda m: m.group(1) + " out of 5",
        text,
    )
    for m in SCORE.finditer(text):
        x, y, stars = m.groups()
        v, scale = number(x or stars), number(y) if y else 5
        if scale not in (5, 10) or not 1 <= v <= scale:
            return None, True
        hits.append(max(1, int(5 * v / scale + 0.5)))
    if not hits:
        bare = re.fullmatch(
            r"\s*(?:(?:i(?:'d| would)? (?:give|rate)(?: it)?|rating|overall|food|service)\s*[:=-]?\s*)?"
            + N
            + r"[.! ]*",
            text,
        )
        if (
            bare
            and (prompted or bare[0].strip(" .!") != bare[1])
            and 1 <= number(bare[1]) <= 5
        ):
            return number(bare[1]), False
    return (hits[-1], False) if hits else (None, False)


def estimate(s):
    if re.search(r"\bnot bad\b", s):
        return 3
    if re.search(
        r"\b(?:awful|terrible|worst|horrible|disgusting|very bad|bekar)\b|बेकार|చాలా చెత్త",
        s,
    ):
        return 1
    if re.search(
        r"\b(?:not (?:very )?(?:good|great|clean|happy|satisfied)|bad|poor|slow|late|cold|lukewarm|delay(?:ed)?|dirty|rude|small|bland|expensive|overpriced|disappointed|too spicy|took too long|too long|could be improved|needs improvement|could be better|kharab|baledu|baa?goledu|alasyam|der|achh?a nahi)\b|బాగోలేదు|ఆలస్యం|खराब|अच्छा नहीं|देर",
        s,
    ):
        return 2
    if re.search(
        r"\b(?:excellent|amazing|perfect|loved|outstanding|fantastic|very good|superb|chala baa?gundi|bahut achh?a)\b|చాలా బాగుంది|बहुत अच्छा|शानदार",
        s,
    ):
        return 5
    if re.search(
        r"\b(?:good|nice|quick|fast|delicious|friendly|tasty|polite|clean|fresh|great|satisfied|baa?gundi|achh?a|accha|badiya)\b|బాగుంది|अच्छा|स्वादिष्ट",
        s,
    ):
        return 4
    if re.search(
        r"\b(?:okay|ok|average|fine|so.so|decent|parledu|theek|not bad)\b|పర్వాలేదు|ठीक", s
    ):
        return 3
    return None


def topic_of(s, fallback):
    return next((key for key, pat in TOPICS.items() if re.search(pat, s)), fallback)


def review(text, category="auto", manual=None):
    focus = category if category in TOPICS else "overall_experience"
    rows = {}
    prompted = category in TOPICS
    # Speech recognizers sometimes omit question marks between prompt and answer.
    text = re.sub(
        r"(?i)\b(how was (?:the |your )?(?:overall experience|speed of service|food|service|staff|cleanliness|ambience|portion size))[, ]+(?=(?:it |very |excellent|great|good|slow|poor|bad|ok|amazing|friendly|five|four|three|two|one|[1-5])\b)",
        r"\1? ",
        text,
    )
    text = re.sub(r"(?i)[,; ]+(?=how (?:was|did|would|many)\b)", "\n", text)
    for turn in re.split(r"(?<=[?!।])|(?<!\d)\.(?=\s|$)|\n+", text):
        turn = re.sub(
            r"^\s*(?:waiter|customer|guest)\s*:\s*", "", turn.strip(), flags=re.I
        )
        if not turn:
            continue
        if turn.endswith("?") or re.match(
            r"^(?:how (?:was|did|would|many)|would you|can you rate|did you|please rate)\b",
            turn,
            re.I,
        ):
            focus = topic_of(turn.casefold(), focus)
            prompted = True
            continue
        for part in re.split(
            r"[,;]|\b(?:but|however|kani|kaani|lekin)\b|కానీ|लेकिन|\band\s+(?=(?:the )?(?:food|service|staff|taste|ambience|portion|cleanliness|price)\b)",
            turn,
            flags=re.I,
        ):
            s = part.strip().casefold()
            if not s:
                continue
            topic = topic_of(s, focus)
            direct, invalid = explicit(s, prompted)
            value = direct or (None if invalid else estimate(s))
            if not value:
                continue
            source = "customer" if direct else "estimated"
            if topic in rows and rows[topic]["source"] == "customer" and not direct:
                continue
            rows[topic] = {
                "category": topic,
                "score": value,
                "source": source,
                "evidence": part.strip(),
            }
            focus = topic
    if manual is not None:
        rows["overall_experience"] = {
            "category": "overall_experience",
            "score": manual,
            "source": "manual",
            "evidence": "",
        }
    overall = rows.get("overall_experience")
    if overall:
        total, source = overall["score"], overall["source"]
    elif rows:
        total = int(sum(x["score"] for x in rows.values()) / len(rows) + 0.5)
        source = "estimated"
    else:
        total, source = None, "unrated"
    return {"score": total, "source": source, "ratings": list(rows.values())}
