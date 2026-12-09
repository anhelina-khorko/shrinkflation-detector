import math

REFORMULATION = "real reformulation"
PACK_SIZE = "pack size change"
CORRECTION = "data correction"
FORMATTING = "translation or formatting"
NOISE = "noise"

LABELS = [REFORMULATION, PACK_SIZE, CORRECTION, FORMATTING, NOISE]

TEXT_FIELDS = {"product_name", "brands", "ingredients_text"}


def _number(value):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return value


def rule_label(e):
    field = e["field"]
    pct = _number(e.get("pct_change"))
    if e.get("is_reverted"):
        return CORRECTION, "reverted_within_7_days"
    if e.get("is_unit_or_decimal_slip"):
        return CORRECTION, "unit_or_decimal_slip"
    if e.get("is_zero_filled"):
        return CORRECTION, "zero_filled"
    if e.get("is_formatting_only"):
        return FORMATTING, "formatting_only"
    if field in TEXT_FIELDS and e.get("lang_changed"):
        return FORMATTING, "language_changed"
    if field in ("product_name", "brands"):
        return CORRECTION, "identity_edit"
    if field == "category":
        return NOISE, "category_reassigned"
    if field == "nutriscore_grade":
        return NOISE, "nutriscore_derived"
    if field == "quantity":
        if pct is not None and abs(pct) < 3:
            return NOISE, "below_threshold"
        if pct is not None and -50 < pct < 100 and e.get("fields_changed_in_version") == 1:
            return PACK_SIZE, "quantity_only_change"
        return None, None
    if e.get("field_group") == "nutrients" and not e.get("is_reformulation_candidate"):
        return NOISE, "below_threshold"
    return None, None


def baseline_label(e):
    label, _ = rule_label(e)
    if label:
        return label
    if e["field"] == "quantity":
        return PACK_SIZE
    if e.get("is_reformulation_candidate"):
        return REFORMULATION
    return NOISE
