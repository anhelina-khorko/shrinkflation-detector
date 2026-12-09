import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import requests

from .client import CATALOG, SCHEMA, warehouse_id, workspace

EXPORT_TABLES = [
    "gold_change_events_labeled",
    "gold_shrinkflation_candidates",
    "gold_category_trends",
    "gold_quality_summary",
    "gold_products",
    "silver_product_history",
    "ops_pipeline_runs",
]


def qualified(table):
    return f"{CATALOG}.{SCHEMA}.{table}"


def query_arrow(statement, timeout_s=900):
    from databricks.sdk.service.sql import Disposition, Format, StatementState

    w = workspace()
    response = w.statement_execution.execute_statement(
        statement=statement,
        warehouse_id=warehouse_id(),
        wait_timeout="50s",
        disposition=Disposition.EXTERNAL_LINKS,
        format=Format.ARROW_STREAM,
    )
    started = time.time()
    while response.status.state in (StatementState.PENDING, StatementState.RUNNING):
        if time.time() - started > timeout_s:
            w.statement_execution.cancel_execution(response.statement_id)
            raise TimeoutError(statement[:200])
        time.sleep(3)
        response = w.statement_execution.get_statement(response.statement_id)
    if response.status.state != StatementState.SUCCEEDED:
        raise RuntimeError(f"{response.status.state}: {response.status.error.message if response.status.error else ''}")

    tables = []
    for index in range(response.manifest.total_chunk_count or 0):
        if index == 0 and response.result:
            chunk = response.result
        else:
            chunk = w.statement_execution.get_statement_result_chunk_n(response.statement_id, index)
        for link in chunk.external_links or []:
            if link.chunk_index == index:
                data = requests.get(link.external_link, timeout=300).content
                tables.append(pa.ipc.open_stream(data).read_all())
    if not tables:
        columns = response.manifest.schema.columns or []
        return pa.table({c.name: pa.array([], type=pa.string()) for c in columns})
    return pa.concat_tables(tables)


def query_df(statement):
    return query_arrow(statement).to_pandas()


def execute(statement):
    query_arrow(statement)


def export_tables(output, tables=None):
    output.mkdir(parents=True, exist_ok=True)
    written = []
    for table in tables or EXPORT_TABLES:
        data = query_arrow(f"SELECT * FROM {qualified(table)}")
        path = Path(output) / f"{table}.parquet"
        pq.write_table(data, path, compression="zstd")
        written.append(path)
    return written
