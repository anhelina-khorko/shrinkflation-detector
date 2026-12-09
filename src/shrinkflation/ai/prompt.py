import math

SYSTEM_PROMPT = """You review edits in Open Food Facts, a crowdsourced database of food products.
One field of a product changed between two versions. Decide what kind of change it is:
A) real reformulation: the recipe changed. Ingredients or additives are really different, or several nutrients move
together in a way that fits a new recipe. Often comes from producer data or a new label.
B) pack size change: the product is now sold in a different net quantity (for example 500 g -> 450 g).
C) data correction: the old or new value was wrong or imprecise. Typos, values per serving converted to per 100 g,
more decimals, values from another product, flavour or pack, a serving size typed as the pack size.
D) translation or formatting: the same information written in another language, spelling, case or punctuation.
Answer with one letter."""

FIELD_NAMES = {
    "quantity": "net quantity",
    "energy_kcal_100g": "energy, kcal per 100 g",
    "fat_100g": "fat, g per 100 g",
    "saturated_fat_100g": "saturated fat, g per 100 g",
    "carbohydrates_100g": "carbohydrates, g per 100 g",
    "sugars_100g": "sugars, g per 100 g",
    "fiber_100g": "fiber, g per 100 g",
    "proteins_100g": "proteins, g per 100 g",
    "salt_100g": "salt, g per 100 g",
    "product_name": "product name",
    "brands": "brands",
    "nutriscore_grade": "Nutri-Score grade",
    "ingredients_text": "ingredients",
    "additives": "additives",
}


def present(value):
    return value is not None and not (isinstance(value, float) and math.isnan(value))


def short(value, limit=300):
    if not present(value):
        return "(empty)"
    text = str(value)
    return text if len(text) <= limit else text[:limit] + "..."


def describe(e, other_changes=()):
    lines = [
        f"Product: {short(e.get('product_name'), 80)} ({short(e.get('brands'), 40)}), category: {e.get('category')}",
        f"Changed field: {FIELD_NAMES.get(e['field'], e['field'])}",
        f"Old value: {short(e.get('old_value'))}",
        f"New value: {short(e.get('new_value'))}",
    ]
    if present(e.get("pct_change")):
        lines.append(f"Relative change: {e['pct_change']:+.1f}%")
    if e.get("field") == "ingredients_text" and present(e.get("ingredients_similarity")):
        lines.append(f"Text similarity old vs new: {e['ingredients_similarity']:.2f}")
    if e.get("field") == "additives":
        lines.append(f"Added: {e.get('additives_added') or 'none'}; removed: {e.get('additives_removed') or 'none'}")
    lines.append("Other fields changed in the same edit: " + (", ".join(other_changes) if other_changes else "none"))
    if present(e.get("days_since_previous")):
        lines.append(f"Days since the previous version: {e['days_since_previous']:.0f}")
    lines.append(f"Edited by: {e.get('editor_type')} ({e.get('editor')})")
    return "\n".join(lines)
