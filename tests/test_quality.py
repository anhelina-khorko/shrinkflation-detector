from shrinkflation.quality import calculated_energy_kcal, check_record, has_errors


def record(**nutrients):
    base = {
        "energy_kcal_100g": 57.0,
        "fat_100g": 2.0,
        "saturated_fat_100g": 1.4,
        "carbohydrates_100g": 4.7,
        "sugars_100g": 4.7,
        "fiber_100g": None,
        "proteins_100g": 5.0,
        "salt_100g": 0.03,
        "sodium_100g": 0.012,
    }
    base.update(nutrients)
    return {
        "code": "5400119507295",
        "product_name": "Greek style yoghurt",
        "quantity_raw": "500g",
        "quantity_value": 500.0,
        "nutrients": base,
    }


def rules(failures):
    return {f["rule"] for f in failures}


def test_clean_record_passes():
    failures = check_record(record())
    assert failures == []
    assert not has_errors(failures)


def test_invalid_barcode_is_an_error():
    r = record()
    r["code"] = "5400119507296"
    failures = check_record(r)
    assert rules(failures) == {"ean_checksum"}
    assert has_errors(failures)


def test_sugars_above_carbohydrates():
    failures = check_record(record(sugars_100g=12.0, carbohydrates_100g=4.7))
    assert "sugars_le_carbohydrates" in rules(failures)
    assert has_errors(failures)


def test_small_rounding_difference_is_tolerated():
    assert "sugars_le_carbohydrates" not in rules(check_record(record(sugars_100g=4.75, carbohydrates_100g=4.7)))


def test_saturated_fat_above_fat():
    assert "saturated_fat_le_fat" in rules(check_record(record(saturated_fat_100g=3.0, fat_100g=2.0)))


def test_nutrient_above_100_g():
    failures = check_record(record(carbohydrates_100g=120.0, sugars_100g=4.7))
    assert "nutrient_range" in rules(failures)


def test_energy_above_900_kcal():
    assert "nutrient_range" in rules(check_record(record(energy_kcal_100g=2307.0)))


def test_salt_and_sodium_mismatch_is_a_warning():
    failures = check_record(record(salt_100g=1.0, sodium_100g=0.1))
    assert "salt_sodium_consistent" in rules(failures)
    assert not has_errors(failures)


def test_energy_consistency():
    assert calculated_energy_kcal({"carbohydrates_100g": 10, "proteins_100g": 5, "fat_100g": 2, "fiber_100g": 1}) == 80.0
    assert calculated_energy_kcal({"carbohydrates_100g": 10, "proteins_100g": None, "fat_100g": 2}) is None
    failures = check_record(record(energy_kcal_100g=238.0))
    assert "energy_consistent" in rules(failures)
    assert not has_errors(failures)


def test_unparseable_quantity_is_a_warning():
    r = record()
    r["quantity_raw"] = "1pcs"
    r["quantity_value"] = None
    failures = check_record(r)
    assert rules(failures) == {"quantity_parseable"}
    assert failures[0]["detail"] == "'1pcs'"
    assert not has_errors(failures)


def test_missing_quantity_is_a_separate_warning():
    r = record()
    r["quantity_raw"] = None
    r["quantity_value"] = None
    assert rules(check_record(r)) == {"quantity_present"}
