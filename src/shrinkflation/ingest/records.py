from ..config import CATEGORIES, NUTRIENTS

BRONZE_FIELDS = [
    "code",
    "lang",
    "product_name",
    "brands",
    "quantity",
    "product_quantity",
    "product_quantity_unit",
    "categories_tags",
    "countries_tags",
    "additives_tags",
    "ingredients_text",
    "nutriscore_grade",
    "nutrients",
    "nutrition_source",
    "last_modified_t",
    "last_modified_by",
    "rev",
]

_KJ_NAMES = {"energy-kj", "energy"}


def in_scope(categories_tags):
    return bool(categories_tags) and any(tag in CATEGORIES for tag in categories_tags)


def _to_float(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_str(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _mass_in_grams(value, unit):
    if value is None:
        return None
    unit = (unit or "g").lower()
    if unit == "mg":
        return value / 1000.0
    if unit in ("µg", "mcg", "ug"):
        return value / 1_000_000.0
    return value


def nutrients_from_aggregated_set(nutrition):
    aggregated = (nutrition or {}).get("aggregated_set") or {}
    if aggregated.get("per") not in ("100g", "100ml") or aggregated.get("preparation", "as_sold") != "as_sold":
        return {}
    result = {}
    for name, item in (aggregated.get("nutrients") or {}).items():
        if not isinstance(item, dict):
            continue
        value = _to_float(item.get("value"))
        if value is None:
            continue
        if name == "energy":
            if (item.get("unit") or "").lower() == "kj":
                result.setdefault("energy-kj", value)
            continue
        if name not in NUTRIENTS:
            continue
        if name.startswith("energy"):
            result[name] = value
        else:
            result[name] = _mass_in_grams(value, item.get("unit"))
    return result


def nutrients_from_legacy(nutriments):
    result = {}
    for name in NUTRIENTS:
        value = _to_float((nutriments or {}).get(f"{name}_100g"))
        if value is not None:
            result[name] = value
    if "energy-kj" not in result:
        value = _to_float((nutriments or {}).get("energy_100g"))
        if value is not None:
            result["energy-kj"] = value
    return result


def nutrients_from_snapshot_list(items):
    result = {}
    for item in items or []:
        name = item.get("name")
        value = _to_float(item.get("100g"))
        if value is None:
            continue
        if name in NUTRIENTS:
            result[name] = value
        elif name in _KJ_NAMES:
            result.setdefault("energy-kj", value)
    return result


def _localized(items, lang):
    if not items:
        return None
    if isinstance(items, str):
        return _to_str(items)
    by_lang = {item.get("lang"): item.get("text") for item in items if item.get("text")}
    for key in ("main", lang, "en"):
        if by_lang.get(key):
            return _to_str(by_lang[key])
    return _to_str(next(iter(by_lang.values()), None))


def from_delta_json(product):
    nutrients = nutrients_from_aggregated_set(product.get("nutrition"))
    source = "aggregated_set"
    if not nutrients:
        nutrients = nutrients_from_legacy(product.get("nutriments"))
        source = "nutriments" if nutrients else None
    lang = _to_str(product.get("lang")) or _to_str(product.get("lc"))
    return {
        "code": _to_str(product.get("code")),
        "lang": lang,
        "product_name": _to_str(product.get("product_name")) or _to_str(product.get(f"product_name_{lang}")),
        "brands": _to_str(product.get("brands")),
        "quantity": _to_str(product.get("quantity")),
        "product_quantity": _to_str(product.get("product_quantity")),
        "product_quantity_unit": _to_str(product.get("product_quantity_unit")),
        "categories_tags": list(product.get("categories_tags") or []),
        "countries_tags": list(product.get("countries_tags") or []),
        "additives_tags": list(product.get("additives_tags") or []),
        "ingredients_text": _to_str(product.get("ingredients_text")) or _to_str(product.get(f"ingredients_text_{lang}")),
        "nutriscore_grade": _to_str(product.get("nutriscore_grade")),
        "nutrients": nutrients,
        "nutrition_source": source,
        "last_modified_t": int(product["last_modified_t"]) if product.get("last_modified_t") else None,
        "last_modified_by": _to_str(product.get("last_modified_by")) or _to_str(product.get("last_editor")),
        "rev": int(product["rev"]) if product.get("rev") is not None else None,
    }


def from_snapshot_row(row):
    lang = _to_str(row.get("lang"))
    nutrients = nutrients_from_snapshot_list(row.get("nutriments"))
    return {
        "code": _to_str(row.get("code")),
        "lang": lang,
        "product_name": _localized(row.get("product_name"), lang),
        "brands": _to_str(row.get("brands")),
        "quantity": _to_str(row.get("quantity")),
        "product_quantity": _to_str(row.get("product_quantity")),
        "product_quantity_unit": _to_str(row.get("product_quantity_unit")),
        "categories_tags": list(row.get("categories_tags") or []),
        "countries_tags": list(row.get("countries_tags") or []),
        "additives_tags": list(row.get("additives_tags") or []),
        "ingredients_text": _localized(row.get("ingredients_text"), lang),
        "nutriscore_grade": _to_str(row.get("nutriscore_grade")),
        "nutrients": nutrients,
        "nutrition_source": "nutriments" if nutrients else None,
        "last_modified_t": int(row["last_modified_t"]) if row.get("last_modified_t") else None,
        "last_modified_by": _to_str(row.get("last_modified_by")),
        "rev": int(row["rev"]) if row.get("rev") is not None else None,
    }
