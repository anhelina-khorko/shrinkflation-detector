import argparse
import sys
import traceback
from datetime import datetime, timezone

from pyspark.sql import functions as F

from ..config import Tables
from .bronze import load_bronze
from .gold import build_gold
from .history import apply_history
from .silver import build_silver
from .spark import get_spark, on_databricks
from .tables import ensure_objects


def mark_processed(spark, tables, files, run_id):
    if not files:
        return
    df = spark.createDataFrame([(f, run_id) for f in files], "source_file string, run_id string")
    df.withColumn("processed_at", F.current_timestamp()).createOrReplaceTempView("processed_batch")
    spark.sql(f"""
        MERGE INTO {tables.processed} t
        USING processed_batch s
        ON t.source_file = s.source_file
        WHEN NOT MATCHED THEN INSERT *
    """)


def log_run(spark, tables, row):
    columns = ["run_id", "started_at", "finished_at", "status", "files_loaded", "bronze_rows", "silver_rows",
               "quarantined_records", "stale_records", "new_versions", "change_events", "shrinkflation_candidates",
               "message"]
    schema = ("run_id string, started_at timestamp, finished_at timestamp, status string, files_loaded int, "
              "bronze_rows bigint, silver_rows bigint, quarantined_records bigint, stale_records bigint, "
              "new_versions bigint, change_events bigint, shrinkflation_candidates bigint, message string")
    spark.createDataFrame([tuple(row.get(c) for c in columns)], schema).write.format("delta").mode("append").saveAsTable(tables.runs)


def run(spark, tables, gold_only=False, log=print):
    started = datetime.now(timezone.utc)
    run_id = started.strftime("%Y%m%dT%H%M%SZ")
    stats = {"run_id": run_id, "started_at": started, "status": "running"}
    try:
        ensure_objects(spark, tables, create_volume=bool(tables.catalog))
        if not gold_only:
            files, bronze_rows = load_bronze(spark, tables, tables.landing, run_id)
            stats.update(files_loaded=len(files), bronze_rows=bronze_rows)
            log(f"bronze: {len(files)} new files, {bronze_rows:,} rows")
            staged, silver_files, passed, failed = build_silver(spark, tables, run_id)
            stats.update(silver_rows=passed, quarantined_records=failed)
            log(f"silver: {passed:,} records passed, {failed:,} quarantined")
            if staged:
                batch = spark.table(staged).where("dq_passed")
                new_versions, stale, violations = apply_history(spark, tables, batch, run_id)
                stats.update(new_versions=new_versions, stale_records=stale)
                log(f"history: {new_versions:,} new versions, {stale:,} stale records skipped")
                if violations:
                    raise RuntimeError(f"{violations} barcodes do not have exactly one current record")
                mark_processed(spark, tables, silver_files, run_id)
        events, candidates = build_gold(spark, tables)
        stats.update(change_events=events, shrinkflation_candidates=candidates, status="success")
        log(f"gold: {events:,} change events, {candidates:,} shrinkflation candidates")
    except Exception as exc:
        stats.update(status="failed", message=f"{type(exc).__name__}: {exc}"[:2000])
        raise
    finally:
        stats["finished_at"] = datetime.now(timezone.utc)
        try:
            log_run(spark, tables, stats)
        except Exception:
            traceback.print_exc()
    return stats


def main(argv=None):
    parser = argparse.ArgumentParser(description="Bronze -> silver -> gold pipeline")
    parser.add_argument("--catalog", default="workspace" if on_databricks() else "")
    parser.add_argument("--schema", default="shrinkflation")
    parser.add_argument("--landing", default=None)
    parser.add_argument("--gold-only", action="store_true")
    args = parser.parse_args(argv)

    tables = Tables(catalog=args.catalog, schema=args.schema, landing_path=args.landing or "")
    spark = get_spark()
    spark.conf.set("spark.sql.session.timeZone", "UTC")
    stats = run(spark, tables, gold_only=args.gold_only)
    print(stats)


if __name__ == "__main__":
    sys.exit(main())
