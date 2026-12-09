from datetime import datetime, timezone

import pytest

pytestmark = pytest.mark.spark

T0 = int(datetime(2026, 1, 5, tzinfo=timezone.utc).timestamp())
DAY = 86400


def product(code, ts, quantity="500 g", sugars=10.0, name="Plain yogurt", source="snap.parquet"):
    from shrinkflation.transform import clean_record

    raw = {
        "code": code,
        "product_name": name,
        "brands": "Brand",
        "categories_tags": ["en:yogurts"],
        "countries_tags": ["en:france"],
        "quantity": quantity,
        "nutrients": {"sugars": sugars, "carbohydrates": 12.0, "fat": 3.0, "proteins": 4.0},
        "additives_tags": [],
        "ingredients_text": "milk, sugar",
        "lang": "en",
        "last_modified_t": ts,
        "last_modified_by": "tester",
        "rev": ts - T0,
        "source_file": source,
    }
    return clean_record(raw)


def batch(spark, rows):
    from pyspark.sql import types as T

    from shrinkflation.pipeline.silver import product_fields

    schema = T.StructType(product_fields())
    return spark.createDataFrame([{f.name: r[f.name] for f in schema.fields} for r in rows], schema)


def history(spark, tables):
    return {
        (r.code, r.version): r
        for r in spark.table(tables.history).orderBy("code", "version").collect()
    }


def test_first_load_inserts_current_versions(spark, tables):
    from shrinkflation.pipeline.history import apply_history

    new, stale, violations = apply_history(
        spark, tables, batch(spark, [product("1", T0), product("2", T0)]), "r1"
    )
    rows = history(spark, tables)
    assert (new, stale, violations) == (2, 0, 0)
    assert all(r.is_current and r.valid_to is None and r.version == 1 for r in rows.values())


def test_changed_product_gets_new_version_and_old_one_is_closed(spark, tables):
    from shrinkflation.pipeline.history import apply_history

    apply_history(spark, tables, batch(spark, [product("1", T0), product("2", T0)]), "r1")
    new, stale, violations = apply_history(
        spark, tables, batch(spark, [product("1", T0 + DAY, quantity="450 g"), product("2", T0 + DAY)]), "r2"
    )
    rows = history(spark, tables)
    assert (new, stale, violations) == (1, 0, 0)
    assert len(rows) == 3
    old, current = rows[("1", 1)], rows[("1", 2)]
    assert not old.is_current
    assert old.valid_to == current.valid_from
    assert current.is_current and current.quantity_value == 450.0
    assert rows[("2", 1)].is_current


def test_several_versions_in_one_batch(spark, tables):
    from shrinkflation.pipeline.history import apply_history

    apply_history(spark, tables, batch(spark, [product("1", T0)]), "r1")
    rows = [
        product("1", T0 + DAY, sugars=8.0),
        product("1", T0 + 2 * DAY, sugars=8.0),
        product("1", T0 + 3 * DAY, sugars=10.0),
    ]
    new, stale, violations = apply_history(spark, tables, batch(spark, rows), "r2")
    versions = history(spark, tables)
    assert (new, stale, violations) == (2, 0, 0)
    assert [versions[("1", v)].sugars_100g for v in (1, 2, 3)] == [10.0, 8.0, 10.0]
    assert [versions[("1", v)].is_current for v in (1, 2, 3)] == [False, False, True]
    assert versions[("1", 2)].valid_to == versions[("1", 3)].valid_from


def test_stale_and_duplicate_records_are_skipped(spark, tables):
    from shrinkflation.pipeline.history import apply_history

    apply_history(spark, tables, batch(spark, [product("1", T0 + 5 * DAY)]), "r1")
    rows = [product("1", T0, quantity="1 kg"), product("1", T0 + 6 * DAY)]
    new, stale, violations = apply_history(spark, tables, batch(spark, rows), "r2")
    assert (new, stale, violations) == (0, 1, 0)
    assert len(history(spark, tables)) == 1


def test_same_timestamp_keeps_highest_revision(spark, tables):
    from shrinkflation.pipeline.history import apply_history

    first = product("1", T0, sugars=5.0, source="a.parquet")
    second = {**product("1", T0, sugars=6.0, source="b.parquet"), "rev": 999}
    apply_history(spark, tables, batch(spark, [first, second]), "r1")
    rows = history(spark, tables)
    assert len(rows) == 1
    assert rows[("1", 1)].sugars_100g == 6.0
