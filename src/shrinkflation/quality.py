from .parsing import is_valid_ean

ERROR = "error"
WARNING = "warning"

RULES = {
    "ean_checksum": (ERROR, "Barcode passes the EAN-8 / EAN-13 (or UPC-A) checksum"),
    "nutrient_range": (ERROR, "Every nutrient per 100 g is between 0 and 100 g, energy at most 900 kcal"),
    "sugars_le_carbohydrates": (ERROR, "Sugars are not higher than carbohydrates"),
    "saturated_fat_le_fat": (ERROR, "Saturated fat is not higher than fat"),
    "quantity_present": (WARNING, "Product has a quantity"),
    "quantity_parseable": (WARNING, "Quantity text can be parsed into value and unit"),
    "salt_sodium_consistent": (WARNING, "Salt is about sodium x 2.5"),
    "energy_consistent": (WARNING, "Declared energy is close to the energy calculated from macronutrients"),
    "product_name_present": (WARNING, "Product has a name"),
    "one_current_record_per_barcode": (ERROR, "History has exactly one current record per barcode"),
}

MASS_FIELDS = ["fat_100g", "saturated_fat_100g", "carbohydrates_100g", "sugars_100g", "fiber_100g", "proteins_100g",
               "salt_100g", "sodium_100g"]

TOLERANCE_G = 0.1
SALT_SODIUM_FACTOR = 2.5
ENERGY_FACTORS = {"carbohydrates_100g": 4.0, "proteins_100g": 4.0, "fat_100g": 9.0, "fiber_100g": 2.0}
ENERGY_TOLERANCE_PCT = 20.0
ENERGY_TOLERANCE_KCAL = 15.0


def calculated_energy_kcal(n):
    if any(n.get(k) is None for k in ("carbohydrates_100g", "proteins_100g", "fat_100g")):
        return None
    return sum(factor * (n.get(k) or 0.0) for k, factor in ENERGY_FACTORS.items())


def _fail(rule, detail):
    return {"rule": rule, "severity": RULES[rule][0], "detail": detail}


def check_record(record):
    n = record.get("nutrients") or {}
    failures = []
    if not is_valid_ean(record.get("code")):
        failures.append(_fail("ean_checksum", f"code {record.get('code')}"))

    out_of_range = [k for k in MASS_FIELDS if n.get(k) is not None and not 0 <= n[k] <= 100]
    if n.get("energy_kcal_100g") is not None and not 0 <= n["energy_kcal_100g"] <= 900:
        out_of_range.append("energy_kcal_100g")
    if out_of_range:
        failures.append(_fail("nutrient_range", ", ".join(f"{k}={n[k]:g}" for k in out_of_range)))

    sugars, carbs = n.get("sugars_100g"), n.get("carbohydrates_100g")
    if sugars is not None and carbs is not None and sugars > carbs + TOLERANCE_G:
        failures.append(_fail("sugars_le_carbohydrates", f"sugars {sugars:g} > carbohydrates {carbs:g}"))

    sat, fat = n.get("saturated_fat_100g"), n.get("fat_100g")
    if sat is not None and fat is not None and sat > fat + TOLERANCE_G:
        failures.append(_fail("saturated_fat_le_fat", f"saturated fat {sat:g} > fat {fat:g}"))

    raw = record.get("quantity_raw")
    if not raw:
        failures.append(_fail("quantity_present", "missing"))
    elif record.get("quantity_value") is None:
        failures.append(_fail("quantity_parseable", f"'{raw}'"))

    salt, sodium = n.get("salt_100g"), n.get("sodium_100g")
    if salt is not None and sodium is not None:
        expected = sodium * SALT_SODIUM_FACTOR
        if abs(salt - expected) > max(0.05, 0.1 * max(salt, expected)):
            failures.append(_fail("salt_sodium_consistent", f"salt {salt:g} vs sodium x 2.5 = {expected:.3g}"))

    declared = n.get("energy_kcal_100g")
    calculated = calculated_energy_kcal(n)
    if declared is not None and calculated is not None:
        if abs(declared - calculated) > max(ENERGY_TOLERANCE_KCAL, ENERGY_TOLERANCE_PCT / 100 * max(declared, calculated)):
            failures.append(_fail("energy_consistent", f"declared {declared:g} kcal vs calculated {calculated:.0f} kcal"))

    if not record.get("product_name"):
        failures.append(_fail("product_name_present", "missing"))
    return failures


def has_errors(failures):
    return any(f["severity"] == ERROR for f in failures)
