import os

from pyspark.sql import functions as F

from .tables import DDL


def list_landing_files(landing_path):
    files = []
    for folder in ("snapshot", "delta"):
        directory = os.path.join(landing_path, folder)
        if not os.path.isdir(directory):
            continue
        for name in os.listdir(directory):
            if name.endswith(".parquet"):
                files.append((folder, name, os.path.join(directory, name)))
    return files


def file_order(item):
    folder, name, _ = item
    if folder == "snapshot":
        return (0, name)
    return (1, name)


def bronze_columns():
    return [line.strip().split()[0] for line in DDL["bronze"].strip().splitlines()]


def load_bronze(spark, tables, landing_path, run_id):
    loaded = {r.source_file for r in spark.table(tables.bronze).select("source_file").distinct().collect()}
    pending = sorted([f for f in list_landing_files(landing_path) if f[1] not in loaded], key=file_order)
    if not pending:
        return [], 0
    paths = [p for _, _, p in pending]
    df = (
        spark.read.parquet(*paths)
        .withColumn("ingest_date", F.current_date())
        .withColumn("ingested_at", F.current_timestamp())
        .withColumn("run_id", F.lit(run_id))
        .select(*bronze_columns())
    )
    df.write.format("delta").mode("append").saveAsTable(tables.bronze)
    rows = spark.table(tables.bronze).where(F.col("run_id") == run_id).count()
    return [name for _, name, _ in pending], rows
