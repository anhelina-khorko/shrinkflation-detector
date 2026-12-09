import re
import unicodedata
from difflib import SequenceMatcher

UNITS = {
    "kg": ("g", 1000.0),
    "kgs": ("g", 1000.0),
    "kilo": ("g", 1000.0),
    "kilos": ("g", 1000.0),
    "g": ("g", 1.0),
    "gr": ("g", 1.0),
    "grs": ("g", 1.0),
    "gram": ("g", 1.0),
    "grams": ("g", 1.0),
    "gramm": ("g", 1.0),
    "gramme": ("g", 1.0),
    "grammes": ("g", 1.0),
    "mg": ("g", 0.001),
    "l": ("ml", 1000.0),
    "lt": ("ml", 1000.0),
    "ltr": ("ml", 1000.0),
    "liter": ("ml", 1000.0),
    "liters": ("ml", 1000.0),
    "litre": ("ml", 1000.0),
    "litres": ("ml", 1000.0),
    "dl": ("ml", 100.0),
    "cl": ("ml", 10.0),
    "ml": ("ml", 1.0),
    "floz": ("ml", 29.5735),
    "oz": ("g", 28.3495),
    "oza": ("g", 28.3495),
    "lb": ("g", 453.592),
    "lbs": ("g", 453.592),
    "кг": ("g", 1000.0),
    "г": ("g", 1.0),
    "гр": ("g", 1.0),
    "мл": ("ml", 1.0),
    "л": ("ml", 1000.0),
}

METRIC_UNITS = {"kg", "kgs", "kilo", "kilos", "g", "gr", "grs", "gram", "grams", "gramm", "gramme", "grammes",
                "mg", "l", "lt", "ltr", "liter", "liters", "litre", "litres", "dl", "cl", "ml", "кг", "г", "гр", "мл", "л"}

_UNIT_PATTERN = "|".join(sorted(UNITS, key=len, reverse=True))
_NUMBER = r"\d+(?:\.\d+)?"
_QUANTITY_RE = re.compile(
    rf"(?:(?P<count>\d+)\s*[xх]\s*)?(?P<value>{_NUMBER})\s*(?P<unit>{_UNIT_PATTERN})(?![^\W\d_])"
    rf"(?:\s*[xх]\s*(?P<count_after>\d+)(?![\d.]))?"
)


def _normalize_quantity_text(text):
    text = text.lower().replace("×", "x").replace("*", "x")
    text = re.sub(r"(?<=\d),(?=\d)", ".", text)
    text = re.sub(r"fl\.?\s*oz", "floz", text)
    text = re.sub(r"(?<=\d)\s+(?=\d{3}\b)", "", text)
    return text


def parse_quantity(text):
    if not text or not isinstance(text, str):
        return None
    normalized = _normalize_quantity_text(text)
    candidates = []
    for match in _QUANTITY_RE.finditer(normalized):
        unit = match.group("unit")
        value = float(match.group("value"))
        count = match.group("count") or match.group("count_after")
        if count:
            value *= int(count)
        base_unit, factor = UNITS[unit]
        total = round(value * factor, 3)
        if total <= 0:
            continue
        candidates.append((unit in METRIC_UNITS, match.start(), total, base_unit))
    if not candidates:
        return None
    metric = [c for c in candidates if c[0]]
    chosen = min(metric or candidates, key=lambda c: c[1])
    return chosen[2], chosen[3]


def format_quantity(value, unit):
    if value is None or unit is None:
        return None
    if unit == "g" and value >= 1000:
        return f"{value / 1000:g} kg"
    if unit == "ml" and value >= 1000:
        return f"{value / 1000:g} l"
    return f"{value:g} {unit}"


def is_valid_ean(code):
    if not code or not isinstance(code, str) or not code.isdigit():
        return False
    if len(code) not in (8, 12, 13):
        return False
    digits = [int(d) for d in code]
    body, check = digits[:-1], digits[-1]
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def strip_accents(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def normalize_text(text):
    if not text:
        return ""
    text = strip_accents(text.lower())
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[^a-z0-9%.]+", " ", text)
    text = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", text)
    return " ".join(text.split())


def compact_text(text):
    return re.sub(r"[^a-z0-9]", "", normalize_text(text))


def text_similarity(old, new):
    a, b = normalize_text(old), normalize_text(new)
    if not a and not b:
        return 1.0
    return SequenceMatcher(None, a.split(), b.split()).ratio()


def ingredient_words(text):
    return set(w for w in normalize_text(text).split() if w.strip("0123456789.%"))


def pct_change(old, new):
    if old is None or new is None or old == 0:
        return None
    return round((new - old) / abs(old) * 100.0, 2)


APP_EDITORS = {"kiliweb", "openfoodfacts-contributors", "yuka", "foodvisor", "foodless", "macrofactor", "fooducate",
               "spotter", "moon-rabbit"}
BOT_EDITORS = {"roboto-app", "openfood-ch-import", "usda-ndb-import"}


def editor_type(editor):
    if not editor:
        return "unknown"
    editor = editor.lower()
    if editor.startswith("org-"):
        return "producer"
    if editor.endswith("bot") or editor.startswith("bot-") or "-bot-" in editor or editor in BOT_EDITORS or editor.endswith("-import"):
        return "bot"
    if editor in APP_EDITORS or "app" in editor:
        return "app"
    return "contributor"
