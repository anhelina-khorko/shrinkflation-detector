import hashlib
import json

from .config import CATEGORIES, NUTRIENTS
from .parsing import format_quantity, parse_quantity
from .quality import check_record, has_errors

TRACKED_FIELDS = [
    "product_name",
    "brands",
    "category",
    "quantity_value",
    "quantity_unit",
    *NUTRIENTS.values(),
    "additives",
    "ingredients_text",
    "nutriscore_grade",
]

KJ_PER_KCAL = 4.184


def primary_category(tags):
    tags = set(tags or [])
    for tag, label in CATEGORIES.items():
        if tag in tags:
            return label
    return None


def primary_country(tags):
    for tag in tags or []:
        if tag.startswith("en:"):
            return tag[3:].replace("-", " ").title()
    return None


def _round(value, digits=3):
    return None if value is None else round(float(value), digits)


def nutrient_columns(nutrients):
    nutrients = dict(nutrients or {})
    columns = {column: _round(nutrients.get(name)) for name, column in NUTRIENTS.items()}
    if columns["energy_kcal_100g"] is None and columns["energy_kj_100g"] is not None:
        columns["energy_kcal_100g"] = _round(columns["energy_kj_100g"] / KJ_PER_KCAL, 1)
    if columns["salt_100g"] is None and columns["sodium_100g"] is not None:
        columns["salt_100g"] = _round(columns["sodium_100g"] * 2.5)
    return columns


def hash_diff(row):
    payload = json.dumps([row.get(f) for f in TRACKED_FIELDS], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def clean_record(raw):
    parsed = parse_quantity(raw.get("quantity"))
    quantity_value, quantity_unit = parsed if parsed else (None, None)
    nutrients = nutrient_columns(raw.get("nutrients"))
    additives = sorted(set(raw.get("additives_tags") or []))
    row = {
        "code": raw.get("code"),
        "product_name": raw.get("product_name"),
        "brands": raw.get("brands"),
        "category": primary_category(raw.get("categories_tags")),
        "country": primary_country(raw.get("countries_tags")),
        "lang": raw.get("lang"),
        "quantity_raw": raw.get("quantity"),
        "quantity_value": quantity_value,
        "quantity_unit": quantity_unit,
        "quantity_label": format_quantity(quantity_value, quantity_unit),
        **nutrients,
        "additives": ",".join(additives) if additives else None,
        "additives_n": len(additives),
        "ingredients_text": raw.get("ingredients_text"),
        "nutriscore_grade": (raw.get("nutriscore_grade") or "").lower() or None,
        "last_modified_t": raw.get("last_modified_t"),
        "last_modified_by": raw.get("last_modified_by"),
        "rev": raw.get("rev"),
        "source_file": raw.get("source_file"),
    }
    if row["nutriscore_grade"] not in {"a", "b", "c", "d", "e"}:
        row["nutriscore_grade"] = None
    failures = check_record({**row, "nutrients": nutrients})
    row["hash_diff"] = hash_diff(row)
    row["dq_failures"] = failures
    row["dq_passed"] = not has_errors(failures)
    return row
