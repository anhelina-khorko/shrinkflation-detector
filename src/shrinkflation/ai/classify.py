import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from ..databricks.client import volume_path
from ..databricks.sql import execute, qualified, query_df
from .prompt import FIELD_NAMES, describe
from .rules import rule_label


def load_events(rebuild):
    where = "TRUE" if rebuild else "l.event_id IS NULL"
    return query_df(f"""
        SELECT e.*
        FROM {qualified('gold_change_events')} e
        LEFT JOIN {qualified('gold_change_labels')} l ON l.event_id = e.event_id
        WHERE {where}
    """)


def other_changes(events):
    by_version = defaultdict(list)
    for e in events:
        by_version[e["version_id"]].append(e)
    result = {}
    for e in events:
        others = [o for o in by_version[e["version_id"]] if o["event_id"] != e["event_id"]]
        result[e["event_id"]] = [
            f"{FIELD_NAMES.get(o['field'], o['field'])} {str(o['old_value'])[:30]} -> {str(o['new_value'])[:30]}"
            for o in others[:6]
        ]
    return result


def label_events(events, model_days=30, classifier=None, batch_size=8, log=print):
    cutoff = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=model_days) if model_days else None
    labels = {}
    pending = []
    for e in events:
        label, rule = rule_label(e)
        if label:
            labels[e["event_id"]] = (label, 1.0, "rules", rule, None)
        elif cutoff is None or e["detected_at"] >= cutoff:
            pending.append(e)
    log(f"rules: {len(labels):,} events, model: {len(pending):,} events")
    if pending:
        if classifier is None:
            from .model import ChangeClassifier

            classifier = ChangeClassifier()
        context = other_changes(events)
        pending.sort(key=lambda e: len(str(e.get("old_value"))) + len(str(e.get("new_value"))))
        started = time.perf_counter()
        for start in range(0, len(pending), batch_size):
            batch = pending[start:start + batch_size]
            texts = [describe(e, context[e["event_id"]]) for e in batch]
            for e, (label, confidence) in zip(batch, classifier.predict(texts)):
                labels[e["event_id"]] = (label, round(confidence, 4), "model", None, classifier.model_name)
            done = start + len(batch)
            if done % (batch_size * 50) < batch_size or done == len(pending):
                log(f"{done:,}/{len(pending):,} ({(time.perf_counter() - started) / 60:.1f} min)")
    return labels


def save_labels(labels, output):
    now = datetime.now(timezone.utc)
    frame = pd.DataFrame(
        [(event_id, *values) for event_id, values in labels.items()],
        columns=["event_id", "label", "confidence", "method", "rule_name", "model_name"],
    )
    frame["labeled_at"] = now
    path = Path(output) / f"labels_{now:%Y%m%dT%H%M%S}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path, index=False)
    return path


def merge_labels(path):
    from ..databricks.volume import upload_file

    upload_file(path, "labels")
    execute(f"""
        MERGE INTO {qualified('gold_change_labels')} t
        USING (SELECT * FROM read_files('{volume_path('labels', Path(path).name)}', format => 'parquet')) s
        ON t.event_id = s.event_id
        WHEN MATCHED THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *
    """)


def classify(days=30, rebuild=False, output="data/labels", upload=True, log=print):
    events = load_events(rebuild).to_dict("records")
    log(f"events to label: {len(events):,}")
    if not events:
        return None
    labels = label_events(events, model_days=days, log=log)
    path = save_labels(labels, output)
    if upload:
        merge_labels(path)
    log(f"labels written: {path}")
    return path
