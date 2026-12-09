from importlib import resources

from pyspark.sql import types as T

from .. import config
from ..parsing import compact_text, text_similarity
from ..quality import RULES

NUMERIC_FIELDS = [
    ("energy_kcal_100g", "nutrients"),
    ("fat_100g", "nutrients"),
    ("saturated_fat_100g", "nutrients"),
    ("carbohydrates_100g", "nutrients"),
    ("sugars_100g", "nutrients"),
    ("fiber_100g", "nutrients"),
    ("proteins_100g", "nutrients"),
    ("salt_100g", "nutrients"),
]

TEXT_FIELDS = [
    ("product_name", "identity"),
    ("brands", "identity"),
    ("category", "identity"),
    ("nutriscore_grade", "nutriscore"),
    ("ingredients_text", "ingredients"),
    ("additives", "additives"),
]

COMPARED_NUTRIENTS = ["energy_kcal_100g", "fat_100g", "saturated_fat_100g", "carbohydrates_100g", "sugars_100g",
                      "proteins_100g", "salt_100g"]

SLIP_RATIOS = [10.0, 100.0, 1000.0, 0.1, 0.01, 0.001]


def read_sql(name):
    return resources.files("shrinkflation").joinpath("sql", name).read_text(encoding="utf-8")


def register_functions(spark):
    spark.udf.register("compact_text", lambda s: compact_text(s) if s else None, T.StringType())
    spark.udf.register("text_similarity", lambda a, b: float(text_similarity(a, b)), T.DoubleType())


def _lag_lead(columns):
    parts = []
    for c in columns:
        parts.append(f"LAG({c}) OVER w AS prev_{c}")
        parts.append(f"LEAD({c}) OVER w AS next_{c}")
    return ",\n        ".join(parts)


def _event_struct(field, group, old_num, new_num, old_text, new_text, next_text, changed):
    return (
        f"named_struct('field', '{field}', 'field_group', '{group}', "
        f"'old_num', CAST({old_num} AS DOUBLE), 'new_num', CAST({new_num} AS DOUBLE), "
        f"'old_text', CAST({old_text} AS STRING), 'new_text', CAST({new_text} AS STRING), "
        f"'next_text', CAST({next_text} AS STRING), 'changed', {changed})"
    )


def change_events_sql(tables):
    tracked = ["product_name", "brands", "category", "quantity_value", "quantity_unit", "quantity_label",
               "nutriscore_grade", "ingredients_text", "additives", "lang"] + [f for f, _ in NUMERIC_FIELDS]
    structs = [
        _event_struct(
            "quantity", "pack_size",
            "CASE WHEN prev_quantity_unit = quantity_unit THEN prev_quantity_value END",
            "CASE WHEN prev_quantity_unit = quantity_unit THEN quantity_value END",
            "prev_quantity_label", "quantity_label", "next_quantity_label",
            "prev_quantity_unit = quantity_unit AND ABS(quantity_value - prev_quantity_value) > 1e-9",
        )
    ]
    for field, group in NUMERIC_FIELDS:
        structs.append(_event_struct(
            field, group, f"prev_{field}", field, f"prev_{field}", field, f"next_{field}",
            f"prev_{field} IS NOT NULL AND {field} IS NOT NULL AND ABS({field} - prev_{field}) > 1e-9",
        ))
    for field, group in TEXT_FIELDS:
        if field == "additives":
            old, new, nxt = "COALESCE(prev_additives, '')", "COALESCE(additives, '')", "COALESCE(next_additives, '')"
            changed = f"prev_ingredients_text IS NOT NULL AND ingredients_text IS NOT NULL AND {old} <> {new}"
        else:
            old, new, nxt = f"prev_{field}", field, f"next_{field}"
            changed = f"prev_{field} IS NOT NULL AND {field} IS NOT NULL AND prev_{field} <> {field}"
        structs.append(_event_struct(field, group, "NULL", "NULL", old, new, nxt, changed))

    thresholds = " ".join(
        f"WHEN '{f}' THEN ABS(pct_change) >= {pct} AND ABS(abs_change) >= {abs_}"
        for f, (pct, abs_) in config.REFORMULATION_THRESHOLDS.items()
    )
    slips = " OR ".join(
        f"ABS(try_divide(new_num, old_num) - {r}) <= {r} * 0.02" for r in SLIP_RATIOS
    )
    return f"""
CREATE OR REPLACE TABLE {tables.events} AS
WITH versions AS (
    SELECT
        h.*,
        LAG(version_id) OVER w AS prev_version_id,
        LAG(valid_from) OVER w AS prev_valid_from,
        LEAD(valid_from) OVER w AS next_valid_from,
        {_lag_lead(tracked)}
    FROM {tables.history} h
    WINDOW w AS (PARTITION BY code ORDER BY valid_from)
),
exploded AS (
    SELECT v.*, e.*
    FROM versions v
    LATERAL VIEW EXPLODE(ARRAY(
        {(',' + chr(10) + '        ').join(structs)}
    )) x AS e
    WHERE v.prev_version_id IS NOT NULL
),
changes AS (
    SELECT
        *,
        new_num - old_num AS abs_change,
        ROUND(try_divide(new_num - old_num, ABS(old_num)) * 100, 2) AS pct_change,
        COUNT(*) OVER (PARTITION BY version_id) AS fields_changed_in_version
    FROM exploded
    WHERE COALESCE(changed, FALSE)
)
SELECT
    sha2(concat_ws('|', version_id, field), 256) AS event_id,
    code,
    version,
    version_id,
    prev_version_id,
    product_name,
    brands,
    category,
    country,
    field,
    field_group,
    old_text AS old_value,
    new_text AS new_value,
    old_num,
    new_num,
    ROUND(abs_change, 4) AS abs_change,
    pct_change,
    fields_changed_in_version,
    prev_valid_from,
    valid_from AS detected_at,
    CAST(valid_from AS DATE) AS detected_date,
    CAST(DATE_TRUNC('WEEK', valid_from) AS DATE) AS detected_week,
    ROUND((unix_timestamp(valid_from) - unix_timestamp(prev_valid_from)) / 86400, 2) AS days_since_previous,
    last_modified_by AS editor,
    editor_type,
    prev_lang <> lang AS lang_changed,
    COALESCE(next_text <=> old_text AND next_valid_from <= valid_from + INTERVAL {config.REVERT_WINDOW_DAYS} DAYS, FALSE)
        AS is_reverted,
    COALESCE(old_num > 0 AND new_num > 0 AND (
        {slips}
        OR (field = 'energy_kcal_100g' AND (ABS(try_divide(new_num, old_num) - 4.184) <= 0.12 OR ABS(try_divide(old_num, new_num) - 4.184) <= 0.12))
    ), FALSE) AS is_unit_or_decimal_slip,
    COALESCE(old_num = 0 AND new_num > 0, FALSE) AS is_zero_filled,
    CASE WHEN field_group IN ('identity', 'ingredients') THEN compact_text(old_text) = compact_text(new_text) ELSE FALSE END
        AS is_formatting_only,
    CASE WHEN field = 'ingredients_text' THEN ROUND(text_similarity(old_text, new_text), 3) END AS ingredients_similarity,
    CASE WHEN field = 'additives' THEN array_join(array_except(split(new_text, ','), split(old_text, ',')), ',') END
        AS additives_added,
    CASE WHEN field = 'additives' THEN array_join(array_except(split(old_text, ','), split(new_text, ',')), ',') END
        AS additives_removed,
    CASE
        WHEN field = 'additives' THEN TRUE
        WHEN field = 'ingredients_text' THEN text_similarity(old_text, new_text) < {config.INGREDIENTS_SIMILARITY_THRESHOLD}
        ELSE CASE field {thresholds} ELSE FALSE END
    END AS is_reformulation_candidate,
    field = 'quantity' AND pct_change <= -{config.SHRINK_MIN_DROP_PCT} AS is_pack_size_drop,
    CONCAT('{config.PRODUCT_URL.format(code='')}', code) AS product_url
FROM changes
"""


def shrinkflation_sql(tables):
    within = " AND ".join(
        f"(prev_{c} IS NULL OR {c} IS NULL OR ABS({c} - prev_{c}) <= GREATEST({config.SHRINK_NUTRIENT_TOLERANCE_ABS}, "
        f"ABS(prev_{c}) * {config.SHRINK_NUTRIENT_TOLERANCE_PCT / 100}))"
        for c in COMPARED_NUTRIENTS
    )
    compared = " + ".join(f"CASE WHEN prev_{c} IS NOT NULL AND {c} IS NOT NULL THEN 1 ELSE 0 END" for c in COMPARED_NUTRIENTS)
    return read_sql("gold_shrinkflation_candidates.sql").format(
        shrinkflation=tables.shrinkflation,
        history=tables.history,
        nutrients_within_tolerance=within,
        nutrients_compared=compared,
        revert_days=config.REVERT_WINDOW_DAYS,
        min_drop_pct=config.SHRINK_MIN_DROP_PCT,
        product_url=config.PRODUCT_URL.format(code=""),
    )


def trends_sql(tables, trend_start):
    return read_sql("gold_category_trends.sql").format(trends=tables.trends, history=tables.history, trend_start=trend_start)


def quality_sql(tables):
    values = ", ".join(
        "('{}', '{}', '{}')".format(rule, severity, description.replace("'", ""))
        for rule, (severity, description) in RULES.items()
    )
    return read_sql("gold_quality_summary.sql").format(
        quality=tables.quality, silver=tables.silver, quarantine=tables.quarantine, history=tables.history,
        rules_values=values,
    )


def products_sql(tables):
    return f"""
CREATE OR REPLACE TABLE {tables.prefix}.gold_products AS
SELECT
    h.code,
    h.product_name,
    h.brands,
    h.category,
    h.country,
    h.quantity_label,
    h.nutriscore_grade,
    h.sugars_100g,
    h.salt_100g,
    h.fat_100g,
    h.valid_from AS last_changed_at,
    v.versions,
    v.first_seen_at,
    CONCAT('{config.PRODUCT_URL.format(code='')}', h.code) AS product_url
FROM {tables.history} h
JOIN (
    SELECT code, COUNT(*) AS versions, MIN(valid_from) AS first_seen_at
    FROM {tables.history}
    GROUP BY code
) v ON v.code = h.code
WHERE h.is_current
"""


def labeled_events_view_sql(tables):
    return f"""
CREATE OR REPLACE VIEW {tables.prefix}.gold_change_events_labeled AS
SELECT e.*, l.label, l.confidence, l.method AS label_method, l.rule_name, l.model_name
FROM {tables.events} e
LEFT JOIN {tables.labels} l ON l.event_id = e.event_id
"""


def trend_start_date(spark, tables):
    row = spark.sql(f"""
        SELECT MIN(to_date(substring(source_file, 6, 8), 'yyyyMMdd')) AS first_snapshot
        FROM (SELECT DISTINCT source_file FROM {tables.bronze} WHERE source_type = 'snapshot')
    """).collect()[0]
    if row.first_snapshot:
        return row.first_snapshot.isoformat()
    row = spark.sql(f"SELECT CAST(MIN(loaded_at) AS DATE) AS d FROM {tables.history}").collect()[0]
    return (row.d.isoformat() if row.d else "2025-01-01")


def build_gold(spark, tables):
    register_functions(spark)
    spark.sql(change_events_sql(tables))
    spark.sql(shrinkflation_sql(tables))
    spark.sql(trends_sql(tables, trend_start_date(spark, tables)))
    spark.sql(quality_sql(tables))
    spark.sql(products_sql(tables))
    spark.sql(labeled_events_view_sql(tables))
    events = spark.table(tables.events).count()
    candidates = spark.table(tables.shrinkflation).count()
    return events, candidates
