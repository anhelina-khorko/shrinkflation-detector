from pyspark.sql import Window
from pyspark.sql import functions as F
from pyspark.sql import types as T

from ..parsing import editor_type
from .silver import product_fields

editor_type_udf = F.udf(editor_type, T.StringType())


def history_columns():
    return ["version_id", "version", *[f.name for f in product_fields()], "editor_type", "valid_from", "valid_to",
            "is_current", "loaded_at", "run_id"]


def plan_scd2(batch, current, run_id):
    product_cols = [f.name for f in product_fields()]
    by_event = Window.partitionBy("code", "last_modified_t").orderBy(
        F.col("rev").desc_nulls_last(), F.col("source_file").desc()
    )
    batch = (
        batch.select(*product_cols)
        .withColumn("_rn", F.row_number().over(by_event))
        .where("_rn = 1")
        .drop("_rn")
        .withColumn("valid_from", F.timestamp_seconds("last_modified_t"))
    )
    current = current.select(
        "code",
        F.col("hash_diff").alias("cur_hash"),
        F.col("valid_from").alias("cur_valid_from"),
        F.col("version").alias("cur_version"),
    )
    joined = batch.join(current, "code", "left")
    stale = joined.where(F.col("cur_valid_from").isNotNull() & (F.col("valid_from") < F.col("cur_valid_from")))
    fresh = joined.where(F.col("cur_valid_from").isNull() | (F.col("valid_from") > F.col("cur_valid_from")))

    by_code = Window.partitionBy("code").orderBy("valid_from")
    fresh = fresh.withColumn("_prev_hash", F.coalesce(F.lag("hash_diff").over(by_code), F.col("cur_hash")))
    versions = fresh.where(F.col("_prev_hash").isNull() | (F.col("hash_diff") != F.col("_prev_hash")))
    versions = (
        versions.withColumn("valid_to", F.lead("valid_from").over(by_code))
        .withColumn("is_current", F.col("valid_to").isNull())
        .withColumn("version", (F.coalesce(F.col("cur_version"), F.lit(0)) + F.row_number().over(by_code)).cast("int"))
        .withColumn("version_id", F.sha2(F.concat_ws("|", "code", F.col("last_modified_t").cast("string"), "hash_diff"), 256))
        .withColumn("editor_type", editor_type_udf("last_modified_by"))
        .withColumn("loaded_at", F.current_timestamp())
        .withColumn("run_id", F.lit(run_id))
    )
    closes = (
        versions.where(F.col("cur_valid_from").isNotNull())
        .groupBy("code")
        .agg(F.min("valid_from").alias("close_at"))
        .withColumnRenamed("code", "merge_key")
    )
    inserts = versions.select(F.lit(None).cast("string").alias("merge_key"),
                              F.lit(None).cast("timestamp").alias("close_at"),
                              *history_columns())
    staged = inserts.unionByName(closes, allowMissingColumns=True)
    return staged, stale


def merge_scd2(spark, history_table, staged):
    staged.createOrReplaceTempView("scd2_staged")
    columns = history_columns()
    spark.sql(f"""
        MERGE INTO {history_table} h
        USING scd2_staged s
        ON h.code = s.merge_key AND h.is_current = true
        WHEN MATCHED THEN UPDATE SET h.is_current = false, h.valid_to = s.close_at
        WHEN NOT MATCHED AND s.merge_key IS NULL THEN INSERT ({', '.join(columns)})
            VALUES ({', '.join('s.' + c for c in columns)})
    """)


def current_record_violations(spark, history_table):
    return spark.sql(f"""
        SELECT code, SUM(CASE WHEN is_current THEN 1 ELSE 0 END) AS current_rows
        FROM {history_table}
        GROUP BY code
        HAVING SUM(CASE WHEN is_current THEN 1 ELSE 0 END) <> 1
    """)


def apply_history(spark, tables, batch, run_id):
    current = spark.table(tables.history).where("is_current")
    staged, stale = plan_scd2(batch, current, run_id)
    staged_table = f"{tables.history}_staging"
    staged.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(staged_table)
    staged = spark.table(staged_table)
    new_versions = staged.where("merge_key IS NULL").count()
    stale_count = stale.count()
    merge_scd2(spark, tables.history, staged)
    violations = current_record_violations(spark, tables.history).count()
    return new_versions, stale_count, violations
