import shutil
import time
from datetime import timezone
from pathlib import Path

import duckdb
from huggingface_hub import HfApi, hf_hub_download

from ..config import CATEGORIES, SNAPSHOT_FILE, SNAPSHOT_REPO
from .landing import write_landing_file
from .records import from_snapshot_row

COLUMNS = [
    "code", "lang", "product_name", "brands", "quantity", "product_quantity", "product_quantity_unit",
    "categories_tags", "countries_tags", "additives_tags", "ingredients_text", "nutriscore_grade",
    "nutriments", "last_modified_t", "last_modified_by", "rev",
]


def snapshot_commits():
    commits = HfApi().list_repo_commits(SNAPSHOT_REPO, repo_type="dataset")
    return sorted(
        [(c.created_at.astimezone(timezone.utc), c.commit_id) for c in commits if "squash" not in (c.title or "").lower()],
        key=lambda c: c[0],
    )


def monthly_revisions(before, months=None):
    by_month = {}
    for created, commit_id in snapshot_commits():
        if created >= before:
            continue
        by_month[(created.year, created.month)] = (created, commit_id)
    selected = [by_month[k] for k in sorted(by_month)]
    return selected[-months:] if months else selected


def landing_name(created, commit_id):
    return f"food_{created:%Y%m%d}_{commit_id[:8]}.parquet"


def filter_snapshot(parquet_path, threads=8):
    con = duckdb.connect()
    con.execute(f"set threads={int(threads)}")
    query = (
        f"select {', '.join(COLUMNS)} from read_parquet(?) "
        "where list_has_any(categories_tags, ?::varchar[])"
    )
    result = con.execute(query, [str(parquet_path), list(CATEGORIES)])
    table = result.to_arrow_table() if hasattr(result, "to_arrow_table") else result.fetch_arrow_table()
    return [from_snapshot_row(row) for row in table.to_pylist()]


def ingest_snapshot(created, commit_id, landing_folder, download_folder, keep_download=False, log=print):
    name = landing_name(created, commit_id)
    path = Path(landing_folder) / "snapshot" / name
    if path.exists():
        return path
    started = time.perf_counter()
    target = Path(download_folder) / commit_id[:8]
    local = hf_hub_download(SNAPSHOT_REPO, SNAPSHOT_FILE, repo_type="dataset", revision=commit_id, local_dir=target)
    records = filter_snapshot(local)
    rows = write_landing_file(records, path, "snapshot", name)
    if not keep_download:
        shutil.rmtree(target, ignore_errors=True)
    log(f"{name}: {rows:,} products in scope ({time.perf_counter() - started:.0f} s)")
    return path
