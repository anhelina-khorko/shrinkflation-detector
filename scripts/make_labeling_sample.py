import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from shrinkflation.ai.classify import other_changes
from shrinkflation.ai.rules import rule_label
from shrinkflation.databricks.sql import qualified, query_df

COLUMNS = [
    "event_id", "code", "product_name", "brands", "category", "field", "field_group", "old_value", "new_value",
    "pct_change", "fields_changed_in_version", "days_since_previous", "editor", "editor_type", "lang_changed",
    "is_reverted", "is_unit_or_decimal_slip", "is_zero_filled", "is_formatting_only", "is_reformulation_candidate",
    "ingredients_similarity", "additives_added", "additives_removed", "detected_at", "version_id", "product_url",
]


def main():
    parser = argparse.ArgumentParser(description="Draw change events for hand labeling")
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--per-group", type=int, default=60)
    parser.add_argument("--quantity", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", default="docs/labeled_changes.csv")
    args = parser.parse_args()

    events = query_df(f"""
        SELECT * FROM {qualified('gold_change_events')}
        WHERE detected_at >= current_timestamp() - INTERVAL {args.days} DAYS
    """)
    context = other_changes(events.to_dict("records"))
    events["other_changes"] = events["event_id"].map(lambda e: "; ".join(context[e]))
    events["covered_by_rules"] = [rule_label(e)[0] is not None for e in events.to_dict("records")]
    sample = (
        events.groupby("covered_by_rules", group_keys=False)
        .apply(lambda g: g.sample(min(len(g), args.per_group), random_state=args.seed))
    )
    quantity = events[(events["field"] == "quantity") & ~events.index.isin(sample.index)]
    sample = pd.concat([sample, quantity.sample(min(len(quantity), args.quantity), random_state=args.seed)])
    sample = sample.sample(frac=1, random_state=args.seed)
    sample = sample[COLUMNS + ["other_changes"]].assign(hand_label="")
    sample.to_csv(args.output, index=False)
    print(f"{len(sample)} events written to {args.output}")


if __name__ == "__main__":
    main()
