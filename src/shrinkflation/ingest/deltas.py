import gzip
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from ..config import DELTA_BASE_URL
from .landing import write_landing_file
from .records import from_delta_json, in_scope

DELTA_NAME_RE = re.compile(r"openfoodfacts_products_(\d+)_(\d+)\.json\.gz$")
USER_AGENT = "shrinkflation-detector/0.1 (open data pipeline)"


def list_delta_files(session=None):
    session = session or requests.Session()
    response = session.get(f"{DELTA_BASE_URL}/index.txt", headers={"User-Agent": USER_AGENT}, timeout=60)
    response.raise_for_status()
    names = [line.strip() for line in response.text.splitlines() if DELTA_NAME_RE.search(line.strip())]
    return sorted(names, key=lambda n: int(DELTA_NAME_RE.search(n).group(1)))


def delta_window(name):
    start, end = DELTA_NAME_RE.search(name).groups()
    return (datetime.fromtimestamp(int(start), tz=timezone.utc), datetime.fromtimestamp(int(end), tz=timezone.utc))


def landing_name(name):
    return name.replace(".json.gz", ".parquet")


def download(name, folder, session=None, attempts=4):
    session = session or requests.Session()
    target = Path(folder) / name
    if target.exists() and target.stat().st_size > 0:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    for attempt in range(1, attempts + 1):
        try:
            with session.get(f"{DELTA_BASE_URL}/{name}", headers={"User-Agent": USER_AGENT}, stream=True, timeout=120) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        f.write(chunk)
            tmp.replace(target)
            return target
        except requests.RequestException:
            if attempt == attempts:
                raise
            time.sleep(10 * attempt)
    return target


def filter_delta(path):
    records = []
    total = 0
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            total += 1
            product = json.loads(line)
            if in_scope(product.get("categories_tags")):
                records.append(from_delta_json(product))
    return records, total


def ingest_deltas(raw_folder, landing_folder, skip=(), keep_raw=False, log=print):
    session = requests.Session()
    written = []
    for name in list_delta_files(session):
        out_name = landing_name(name)
        out_path = Path(landing_folder) / "delta" / out_name
        if out_name in skip or out_path.exists():
            continue
        raw_path = download(name, raw_folder, session)
        records, total = filter_delta(raw_path)
        rows = write_landing_file(records, out_path, "delta", out_name)
        start, end = delta_window(name)
        log(f"{name}: {total:,} products, {rows:,} in scope ({start:%Y-%m-%d} - {end:%Y-%m-%d})")
        if not keep_raw:
            raw_path.unlink(missing_ok=True)
        written.append(out_path)
    return written
