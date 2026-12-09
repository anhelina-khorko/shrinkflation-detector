from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .records import BRONZE_FIELDS

SCHEMA = pa.schema([
    ("code", pa.string()),
    ("lang", pa.string()),
    ("product_name", pa.string()),
    ("brands", pa.string()),
    ("quantity", pa.string()),
    ("product_quantity", pa.string()),
    ("product_quantity_unit", pa.string()),
    ("categories_tags", pa.list_(pa.string())),
    ("countries_tags", pa.list_(pa.string())),
    ("additives_tags", pa.list_(pa.string())),
    ("ingredients_text", pa.string()),
    ("nutriscore_grade", pa.string()),
    ("nutrients", pa.map_(pa.string(), pa.float64())),
    ("nutrition_source", pa.string()),
    ("last_modified_t", pa.int64()),
    ("last_modified_by", pa.string()),
    ("rev", pa.int64()),
    ("source_type", pa.string()),
    ("source_file", pa.string()),
])


def write_landing_file(records, path, source_type, source_file):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = {name: [] for name in SCHEMA.names}
    for record in records:
        for name in BRONZE_FIELDS:
            value = record.get(name)
            if name == "nutrients":
                value = list((value or {}).items())
            columns[name].append(value)
        columns["source_type"].append(source_type)
        columns["source_file"].append(source_file)
    table = pa.table(columns, schema=SCHEMA)
    tmp = path.with_suffix(".tmp")
    pq.write_table(table, tmp, compression="zstd")
    tmp.replace(path)
    return table.num_rows


def read_landing_file(path):
    return pq.read_table(path).to_pylist()
