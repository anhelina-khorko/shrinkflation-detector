NUTRIENT_COLUMNS = """
    energy_kcal_100g DOUBLE,
    energy_kj_100g DOUBLE,
    fat_100g DOUBLE,
    saturated_fat_100g DOUBLE,
    carbohydrates_100g DOUBLE,
    sugars_100g DOUBLE,
    fiber_100g DOUBLE,
    proteins_100g DOUBLE,
    salt_100g DOUBLE,
    sodium_100g DOUBLE"""

PRODUCT_COLUMNS = f"""
    code STRING,
    product_name STRING,
    brands STRING,
    category STRING,
    country STRING,
    lang STRING,
    quantity_raw STRING,
    quantity_value DOUBLE,
    quantity_unit STRING,
    quantity_label STRING,{NUTRIENT_COLUMNS},
    additives STRING,
    additives_n INT,
    ingredients_text STRING,
    nutriscore_grade STRING,
    last_modified_t BIGINT,
    last_modified_by STRING,
    rev BIGINT,
    source_file STRING,
    hash_diff STRING"""

DDL = {
    "bronze": """
        code STRING,
        lang STRING,
        product_name STRING,
        brands STRING,
        quantity STRING,
        product_quantity STRING,
        product_quantity_unit STRING,
        categories_tags ARRAY<STRING>,
        countries_tags ARRAY<STRING>,
        additives_tags ARRAY<STRING>,
        ingredients_text STRING,
        nutriscore_grade STRING,
        nutrients MAP<STRING, DOUBLE>,
        nutrition_source STRING,
        last_modified_t BIGINT,
        last_modified_by STRING,
        rev BIGINT,
        source_type STRING,
        source_file STRING,
        ingest_date DATE,
        ingested_at TIMESTAMP,
        run_id STRING""",
    "silver": f"""{PRODUCT_COLUMNS},
        dq_warnings ARRAY<STRING>,
        ingest_date DATE,
        run_id STRING""",
    "quarantine": """
        code STRING,
        product_name STRING,
        category STRING,
        last_modified_t BIGINT,
        source_file STRING,
        rule STRING,
        severity STRING,
        detail STRING,
        quarantined_at TIMESTAMP,
        run_id STRING""",
    "history": f"""
        version_id STRING,
        version INT,{PRODUCT_COLUMNS},
        editor_type STRING,
        valid_from TIMESTAMP,
        valid_to TIMESTAMP,
        is_current BOOLEAN,
        loaded_at TIMESTAMP,
        run_id STRING""",
    "labels": """
        event_id STRING,
        label STRING,
        confidence DOUBLE,
        method STRING,
        rule_name STRING,
        model_name STRING,
        labeled_at TIMESTAMP""",
    "runs": """
        run_id STRING,
        started_at TIMESTAMP,
        finished_at TIMESTAMP,
        status STRING,
        files_loaded INT,
        bronze_rows BIGINT,
        silver_rows BIGINT,
        quarantined_records BIGINT,
        stale_records BIGINT,
        new_versions BIGINT,
        change_events BIGINT,
        shrinkflation_candidates BIGINT,
        message STRING""",
    "processed": """
        source_file STRING,
        run_id STRING,
        processed_at TIMESTAMP""",
}

COMMENTS = {
    "bronze": "Raw Open Food Facts records in scope, append-only, one row per product per source file",
    "silver": "Parsed and typed product records that passed the error-level quality rules",
    "quarantine": "Records that failed at least one error-level quality rule, one row per failed rule",
    "history": "SCD Type 2 product history: one row per product version",
    "labels": "Change type label for each change event, from rules or the AI model",
    "runs": "One row per pipeline run with row counts",
    "processed": "Source files already moved from bronze to silver and history",
}


def ensure_objects(spark, tables, create_volume=True):
    if tables.catalog:
        spark.sql(f"CREATE SCHEMA IF NOT EXISTS {tables.catalog}.{tables.schema}")
        if create_volume:
            spark.sql(f"CREATE VOLUME IF NOT EXISTS {tables.catalog}.{tables.schema}.landing")
    else:
        spark.sql(f"CREATE DATABASE IF NOT EXISTS {tables.schema}")
    for key, columns in DDL.items():
        comment = COMMENTS[key].replace("'", "")
        spark.sql(f"CREATE TABLE IF NOT EXISTS {getattr(tables, key)} ({columns}) USING DELTA COMMENT '{comment}'")
