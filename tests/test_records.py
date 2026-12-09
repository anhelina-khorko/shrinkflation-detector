import json
from pathlib import Path

import pytest

from shrinkflation.ingest.records import (
    from_delta_json,
    from_snapshot_row,
    in_scope,
    nutrients_from_aggregated_set,
    nutrients_from_legacy,
)
from shrinkflation.transform import clean_record, hash_diff, primary_category

FIXTURE = Path(__file__).parent / "fixtures" / "sample_products.jsonl"


@pytest.fixture(scope="module")
def products():
    return [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_scope_filter(products):
    assert [in_scope(p["categories_tags"]) for p in products] == [True] * 5 + [False]


def test_delta_record_fields(products):
    record = from_delta_json(products[0])
    assert record["code"] == "5400119507295"
    assert record["quantity"] == "500g"
    assert record["nutrition_source"] == "aggregated_set"
    assert record["nutrients"]["sugars"] == pytest.approx(4.7)
    assert record["nutrients"]["energy-kcal"] == pytest.approx(57)
    assert record["last_modified_by"] == "org-database-sciensano"


def test_aggregated_set_converts_mg_and_reads_kj():
    nutrition = {
        "aggregated_set": {
            "per": "100g",
            "preparation": "as_sold",
            "nutrients": {
                "energy": {"value": 238, "unit": "kJ"},
                "sodium": {"value": 400, "unit": "mg"},
                "vitamin-c": {"value": 12, "unit": "mg"},
            },
        }
    }
    assert nutrients_from_aggregated_set(nutrition) == {"energy-kj": 238.0, "sodium": pytest.approx(0.4)}


def test_aggregated_set_per_serving_is_ignored():
    nutrition = {"aggregated_set": {"per": "serving", "nutrients": {"sugars": {"value": 9, "unit": "g"}}}}
    assert nutrients_from_aggregated_set(nutrition) == {}


def test_legacy_nutriments():
    nutriments = {"sugars_100g": "12.5", "salt_100g": 0.3, "energy_100g": 1000, "sugars_serving": 4}
    assert nutrients_from_legacy(nutriments) == {"sugars": 12.5, "salt": 0.3, "energy-kj": 1000.0}


def test_snapshot_row_uses_main_language():
    row = {
        "code": "3017620422003",
        "lang": "fr",
        "product_name": [{"lang": "main", "text": "Nutella"}, {"lang": "en", "text": "Nutella spread"}],
        "ingredients_text": [{"lang": "fr", "text": "Sucre, huile de palme"}],
        "nutriments": [
            {"name": "sugars", "100g": 56.3},
            {"name": "energy", "100g": 2252.0},
            {"name": "energy-kcal", "100g": 539.0},
        ],
        "categories_tags": ["en:spreads"],
        "last_modified_t": 1790000000,
        "rev": 400,
    }
    record = from_snapshot_row(row)
    assert record["product_name"] == "Nutella"
    assert record["ingredients_text"] == "Sucre, huile de palme"
    assert record["nutrients"] == {"sugars": 56.3, "energy-kj": 2252.0, "energy-kcal": 539.0}


def test_clean_record(products):
    row = clean_record({**from_delta_json(products[1]), "source_file": "delta.parquet"})
    assert row["category"] == "Breakfast cereals"
    assert row["quantity_unit"] == "g"
    assert row["quantity_value"] == pytest.approx(38 * 28.3495, rel=1e-4)
    assert row["additives"] == "en:e150a,en:e321"
    assert row["additives_n"] == 2
    assert row["dq_passed"] is True


def test_unparseable_quantity_keeps_record(products):
    row = clean_record(from_delta_json(products[2]))
    assert row["quantity_value"] is None
    assert row["dq_passed"] is True
    assert "quantity_parseable" in [f["rule"] for f in row["dq_failures"]]


def test_hash_ignores_metadata(products):
    record = from_delta_json(products[3])
    first = clean_record(record)
    second = clean_record({**record, "last_modified_t": record["last_modified_t"] + 100, "rev": 999,
                           "last_modified_by": "someone-else"})
    assert first["hash_diff"] == second["hash_diff"]
    changed = clean_record({**record, "quantity": "90g"})
    assert changed["hash_diff"] != first["hash_diff"]
    assert hash_diff(first) == first["hash_diff"]


def test_primary_category_priority():
    assert primary_category(["en:breakfast-cereals", "en:chocolates"]) == "Breakfast cereals"
    assert primary_category(["en:snacks"]) is None
