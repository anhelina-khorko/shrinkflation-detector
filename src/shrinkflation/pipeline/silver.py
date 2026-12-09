from pyspark.sql import functions as F
from pyspark.sql import types as T

from ..transform import clean_record
from .tables import PRODUCT_COLUMNS

TYPES = {"STRING": T.StringType(), "DOUBLE": T.DoubleType(), "INT": T.IntegerType(), "BIGINT": T.LongType()}

FAILURE_TYPE = T.StructType([
    T.StructField("rule", T.StringType()),
    T.StructField("severity", T.StringType()),
    T.StructField("detail", T.StringType()),
])


def product_fields():
    fields = []
    for line in PRODUCT_COLUMNS.strip().splitlines():
        name, kind = line.strip().rstrip(",").split()[:2]
        fields.append(T.StructField(name, TYPES[kind]))
    return fields


CLEAN_TYPE = T.StructType(product_fields() + [
    T.StructField("dq_failures", T.ArrayType(FAILURE_TYPE)),
    T.StructField("dq_passed", T.BooleanType()),
])

INPUT_COLUMNS = [
    "code", "lang", "product_name", "brands", "quantity", "categories_tags", "countries_tags", "additives_tags",
    "ingredients_text", "nutriscore_grade", "nutrients", "last_modified_t", "last_modified_by", "rev", "source_file",
]


def _clean(row):
    result = clean_record(row.asDict(recursive=True))
    return {f.name: result.get(f.name) for f in CLEAN_TYPE.fields}


clean_udf = F.udf(_clean, CLEAN_TYPE)


def pending_bronze(spark, tables):
    processed = spark.table(tables.processed).select("source_file").distinct()
    return spark.table(tables.bronze).join(processed, "source_file", "left_anti")


def build_silver(spark, tables, run_id):
    bronze = pending_bronze(spark, tables)
    files = [r.source_file for r in bronze.select("source_file").distinct().collect()]
    if not files:
        return None, [], 0, 0
    cleaned = (
        bronze.where(F.col("code").isNotNull() & F.col("last_modified_t").isNotNull())
        .select(F.col("ingest_date"), clean_udf(F.struct(*INPUT_COLUMNS)).alias("r"))
        .select("ingest_date", "r.*")
        .withColumn("run_id", F.lit(run_id))
    )
    staged = f"{tables.silver}_staging"
    cleaned.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(staged)
    staged_df = spark.table(staged)

    product_cols = [f.name for f in product_fields()]
    passed = (
        staged_df.where("dq_passed")
        .withColumn("dq_warnings", F.transform(F.col("dq_failures"), lambda f: f["rule"]))
        .select(*product_cols, "dq_warnings", "ingest_date", "run_id")
    )
    passed.createOrReplaceTempView("silver_batch")
    spark.sql(f"""
        MERGE INTO {tables.silver} t
        USING silver_batch s
        ON t.code = s.code AND t.last_modified_t = s.last_modified_t AND t.source_file = s.source_file
        WHEN NOT MATCHED THEN INSERT *
    """)

    quarantined = (
        staged_df.where("NOT dq_passed")
        .select("code", "product_name", "category", "last_modified_t", "source_file",
                F.explode("dq_failures").alias("f"))
        .select("code", "product_name", "category", "last_modified_t", "source_file",
                F.col("f.rule").alias("rule"), F.col("f.severity").alias("severity"), F.col("f.detail").alias("detail"))
        .withColumn("quarantined_at", F.current_timestamp())
        .withColumn("run_id", F.lit(run_id))
    )
    quarantined.createOrReplaceTempView("quarantine_batch")
    spark.sql(f"""
        MERGE INTO {tables.quarantine} t
        USING quarantine_batch s
        ON t.code = s.code AND t.last_modified_t = s.last_modified_t AND t.source_file = s.source_file AND t.rule = s.rule
        WHEN NOT MATCHED THEN INSERT *
    """)

    counts = staged_df.groupBy("dq_passed").count().collect()
    by_flag = {r["dq_passed"]: r["count"] for r in counts}
    return staged, files, by_flag.get(True, 0), by_flag.get(False, 0)
