"""Rules parser: a caterer's Hindi or Hinglish transcript -> FoodLotDraft fields.

Works without any model, so voice offers keep working while Bedrock is unavailable. It reads
Devanagari (what Transcribe hi-IN returns) and romanised Hinglish. Anything it cannot read stays
empty for the caterer to fill in; it never guesses.

Portions: an explicit people/plate count wins. Otherwise the largest piece count ("200 roti")
or a container estimate (one degh is about 50 portions), marked `portions_estimated`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from garmahat_contracts.enums import Storage

# canonical dish -> spoken variants (Devanagari and romanised, incl. common ASR spellings)
DISHES: dict[str, list[str]] = {
    "dal makhani": ["दाल मखनी", "दाल मखानी", "दाल मक्खनी", "dal makhani", "daal makhani"],
    "dal tadka": ["दाल तड़का", "दाल तडका", "dal tadka", "daal tadka"],
    "dal": ["दाल", "dal", "daal"],
    "rajma": ["राजमा", "rajma"],
    "chole": ["छोले", "छोले", "chole", "chhole", "chana masala", "चना मसाला"],
    "kadhi": ["कढ़ी", "कढी", "kadhi", "kadi"],
    "paneer butter masala": ["पनीर बटर मसाला", "paneer butter masala"],
    "shahi paneer": ["शाही पनीर", "shahi paneer"],
    "matar paneer": ["मटर पनीर", "matar paneer"],
    "palak paneer": ["पालक पनीर", "palak paneer"],
    "kadhai paneer": ["कढ़ाई पनीर", "कड़ाही पनीर", "kadhai paneer"],
    "paneer": ["पनीर", "paneer"],
    "mixed veg": ["मिक्स वेज", "मिक्स्ड वेज", "mix veg", "mixed veg"],
    "aloo gobhi": ["आलू गोभी", "aloo gobhi", "aloo gobi"],
    "aloo sabzi": ["आलू की सब्जी", "आलू सब्जी", "aloo sabzi", "aloo ki sabzi"],
    "sabzi": ["सब्जी", "सब्ज़ी", "sabzi", "sabji"],
    "veg biryani": ["वेज बिरयानी", "veg biryani"],
    "chicken biryani": ["चिकन बिरयानी", "chicken biryani"],
    "biryani": ["बिरयानी", "biryani"],
    "pulao": ["पुलाव", "pulao", "pulav"],
    "jeera rice": ["जीरा राइस", "जीरा चावल", "jeera rice"],
    "rice": ["चावल", "राइस", "rice", "chawal"],
    "roti": ["रोटी", "रोटियां", "रोटियाँ", "roti", "rotis", "rotiyan", "chapati", "चपाती"],
    "naan": ["नान", "naan", "nan"],
    "tandoori roti": ["तंदूरी रोटी", "tandoori roti"],
    "puri": ["पूरी", "पूड़ी", "puri", "poori"],
    "kulcha": ["कुलचा", "kulcha"],
    "paratha": ["पराठा", "परांठा", "paratha", "parantha"],
    "chicken curry": ["चिकन करी", "चिकन कढ़ी", "chicken curry"],
    "butter chicken": ["बटर चिकन", "butter chicken"],
    "chicken": ["चिकन", "chicken"],
    "mutton curry": ["मटन करी", "mutton curry"],
    "mutton": ["मटन", "mutton"],
    "fish curry": ["फिश करी", "मछली", "fish curry", "machhli"],
    "egg curry": ["अंडा करी", "egg curry", "anda curry"],
    "raita": ["रायता", "raita"],
    "salad": ["सलाद", "salad"],
    "gulab jamun": ["गुलाब जामुन", "gulab jamun"],
    "kheer": ["खीर", "kheer"],
    "halwa": ["हलवा", "halwa"],
    "jalebi": ["जलेबी", "jalebi"],
    "rasgulla": ["रसगुल्ला", "rasgulla"],
    "khichdi": ["खिचड़ी", "खिचडी", "khichdi"],
    "poha": ["पोहा", "poha"],
    "samosa": ["समोसा", "समोसे", "samosa", "samose"],
    "pav bhaji": ["पाव भाजी", "pav bhaji"],
    "chowmein": ["चाउमीन", "chowmein", "chow mein"],
    "manchurian": ["मंचूरियन", "manchurian"],
}
NON_VEG = {"chicken", "mutton", "fish", "egg", "keema", "anda", "machhli"}
NON_VEG_WORDS = {"नॉनवेज", "नॉन-वेज", "nonveg", "non-veg", "मांसाहारी", "कीमा", "अंडा", "अंडे"}
VEG_WORDS = {"वेज", "शाकाहारी", "veg", "vegetarian", "शुद्ध"}

ONES = {
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "छे": 6,
    "सात": 7, "आठ": 8, "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12, "पंद्रह": 15, "बीस": 20,
    "पच्चीस": 25, "तीस": 30, "चालीस": 40, "पचास": 50, "साठ": 60, "सत्तर": 70, "अस्सी": 80,
    "नब्बे": 90,
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "chhah": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11,
    "barah": 12, "pandrah": 15, "bees": 20, "pachchees": 25, "tees": 30, "chalis": 40,
    "pachas": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90,
}  # fmt: skip
FRACTION_HUNDREDS = {"डेढ़": 150, "डेढ": 150, "dedh": 150, "ढाई": 250, "dhai": 250}
MULTIPLIERS = {"सौ": 100, "sau": 100, "हजार": 1000, "हज़ार": 1000, "hazar": 1000, "hazaar": 1000}
CONTAINERS = {"देग": 50, "देघ": 50, "degh": 50, "deg": 50, "हांडी": 25, "हंडी": 25, "handi": 25,
              "भगोना": 40, "bhagona": 40, "पतीला": 40, "patila": 40}  # fmt: skip
PORTION_UNITS = {"प्लेट": 1, "plate": 1, "plates": 1, "लोग": 1, "लोगों": 1, "log": 1, "logon": 1,
                 "आदमी": 1, "aadmi": 1, "people": 1, "portion": 1, "portions": 1, "पैकेट": 1,
                 "packet": 1, "packets": 1, "डिब्बे": 1, "डब्बे": 1,
                 "dabba": 1, "dabbe": 1}  # fmt: skip
# How Transcribe hi-IN has misheard "देग" on our account (19 Dec 2026)
ASR_CONTAINERS = {"दी": 50, "देख": 50, "डेग": 50, "देक": 50, "दे": 50}
MIN_BARE_COUNT = 10
TIME_WORDS = {"बजे", "baje", "बज", "baj"}
MORNING = {"सुबह", "subah", "सवेरे"}
HOT = {"गरम", "गर्म", "garam", "garm", "hot"}
CHILLED = {"फ्रिज", "fridge", "ठंडा", "thanda", "chilled"}
ROOM = {"नॉर्मल", "normal", "room"}
AGO_UNITS = {"घंटे": 60, "घंटा": 60, "ghante": 60, "ghanta": 60, "मिनट": 1, "minute": 1, "minat": 1}
AGO_WORDS = {"पहले", "pehle", "pahle"}

_DEV = r"\u0900-\u0963\u0966-\u097F"  # Devanagari minus the danda marks । ॥
_TOKEN = re.compile(rf"\d{{1,2}}:\d{{2}}|\d+|[\w{_DEV}]+(?:-[\w{_DEV}]+)?")
_HHMM = re.compile(r"(\d{1,2}):(\d{2})")


@dataclass
class ParsedFood:
    dishes: list[str] = field(default_factory=list)
    portions: int | None = None
    portions_estimated: bool = False
    veg: bool | None = None
    cooked_at: datetime | None = None
    storage: Storage | None = None

    def unclear_fields(self) -> list[str]:
        missing = []
        if not self.dishes:
            missing.append("dishes")
        for name in ("portions", "veg", "cooked_at", "storage"):
            if getattr(self, name) is None:
                missing.append(name)
        return missing


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text)]


_VARIANTS: list[tuple[list[str], str]] = sorted(
    ((tokenize(v), dish) for dish, vs in DISHES.items() for v in vs),
    key=lambda x: -len(x[0]),
)


def _match_dish(tokens: list[str], i: int) -> tuple[str, int] | None:
    for variant, dish in _VARIANTS:
        if tokens[i : i + len(variant)] == variant:
            return dish, len(variant)
    return None


def _number_at(tokens: list[str], i: int) -> tuple[int, int] | None:
    """A number starting at token i -> (value, tokens used). Handles "दो सौ", "डेढ़ सौ", "200"."""
    tok = tokens[i]
    if tok in FRACTION_HUNDREDS and i + 1 < len(tokens) and tokens[i + 1] in MULTIPLIERS:
        return FRACTION_HUNDREDS[tok], 2
    if tok.isdigit():
        value = int(tok)
    elif tok in ONES:
        value = ONES[tok]
    else:
        return None
    if i + 1 < len(tokens) and tokens[i + 1] in MULTIPLIERS:
        return value * MULTIPLIERS[tokens[i + 1]], 2
    return value, 1


def _clock_to_datetime(hour: int, minute: int, now: datetime, morning: bool) -> datetime | None:
    """The most recent past time with that clock reading (food is cooked before it's offered)."""
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    if hour <= 12 and not morning and hour != 12:
        hour += 12  # "9 baje" at a wedding means 9 PM unless "subah" is said
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate > now:
        candidate -= timedelta(days=1)
    return candidate


def parse_food(transcript: str, now: datetime) -> ParsedFood:
    """`now` must be timezone-aware in the caterer's zone (IST); cooked_at comes back in it."""
    tokens = tokenize(transcript)
    out = ParsedFood()
    morning = any(t in MORNING for t in tokens)
    pending: tuple[int, str] | None = None  # (value, unit kind)
    explicit_portions: list[int] = []
    pieces: list[int] = []
    containers = 0
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if m := _HHMM.fullmatch(tok):
            out.cooked_at = out.cooked_at or _clock_to_datetime(int(m.group(1)), int(m.group(2)), now, morning)
            pending = None
            i += 1
            continue
        if num := _number_at(tokens, i):
            value, used = num
            nxt = tokens[i + used] if i + used < len(tokens) else ""
            after = tokens[i + used + 1] if i + used + 1 < len(tokens) else ""
            if nxt in TIME_WORDS:
                out.cooked_at = out.cooked_at or _clock_to_datetime(value, 0, now, morning)
                i += used + 1
                pending = None
                continue
            if nxt in AGO_UNITS and after in AGO_WORDS:
                out.cooked_at = out.cooked_at or (now - timedelta(minutes=value * AGO_UNITS[nxt]))
                i += used + 2
                continue
            if nxt in CONTAINERS:
                pending = (value * CONTAINERS[nxt], "container")
                i += used + 1
                continue
            if nxt in ASR_CONTAINERS and _match_dish(tokens, i + used + 1):
                # Transcribe hears "देग" as "दी"/"देख": a pot only between a number and a dish
                pending = (value * ASR_CONTAINERS[nxt], "container")
                i += used + 1
                continue
            if nxt in PORTION_UNITS:
                explicit_portions.append(value)
                pending = None
                i += used + 1
                continue
            pending = (value, "pieces")
            i += used
            continue
        if found := _match_dish(tokens, i):
            dish, used = found
            if dish not in out.dishes:
                out.dishes.append(dish)
            if pending:
                value, kind = pending
                if kind == "container":
                    containers += value
                else:
                    pieces.append(value)
                pending = None
            i += used
            continue
        if tok in NON_VEG_WORDS:
            out.veg = False
        elif tok in VEG_WORDS and out.veg is None:
            out.veg = True
        if tok in HOT:
            out.storage = Storage.hot_held
        elif tok in CHILLED:
            out.storage = Storage.chilled
        elif tok in ROOM and out.storage is None:
            out.storage = Storage.room_temp
        i += 1

    if any(any(w in d.split() for w in NON_VEG) for d in out.dishes):
        out.veg = False
    elif out.dishes and out.veg is None:
        out.veg = True

    if explicit_portions:
        out.portions = max(explicit_portions)
    else:
        # A small bare count ("3 chole") is more likely a misheard unit than 3 portions:
        # leave it blank for the caterer rather than show a wrong number.
        believable = [p for p in pieces if p >= MIN_BARE_COUNT]
        if believable or containers:
            out.portions = max([*believable, containers])
            out.portions_estimated = True
    return out
