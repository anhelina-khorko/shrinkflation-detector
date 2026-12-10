from datetime import date, timedelta
from pathlib import Path

from .databricks.sql import qualified, query_df

FIELD_LABELS = {
    "quantity": "Quantity",
    "energy_kcal_100g": "Energy (kcal/100 g)",
    "fat_100g": "Fat (g/100 g)",
    "saturated_fat_100g": "Saturated fat (g/100 g)",
    "carbohydrates_100g": "Carbohydrates (g/100 g)",
    "sugars_100g": "Sugars (g/100 g)",
    "fiber_100g": "Fiber (g/100 g)",
    "proteins_100g": "Proteins (g/100 g)",
    "salt_100g": "Salt (g/100 g)",
    "additives": "Additives",
    "ingredients_text": "Ingredients",
    "nutriscore_grade": "Nutri-Score",
}


def last_full_week(today=None):
    today = today or date.today()
    return today - timedelta(days=today.weekday() + 7)


def _cell(value, limit=60):
    if value is None or value != value:
        return ""
    text = str(value).replace("|", "/").replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _link(row):
    return f"[{_cell(row['product_name'], 45) or row['code']}]({row['product_url']})"


def _table(headers, rows, nowrap=False):
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    if nowrap:
        lines.append("{: .nowrap}")
    return "\n".join(lines)


def collect(week_start):
    week_end = week_start + timedelta(days=7)
    window = f"detected_at >= DATE'{week_start}' AND detected_at < DATE'{week_end}'"
    shrink_window = window.replace("detected_at", "s.detected_at")
    summary = query_df(f"""
        SELECT
            (SELECT COUNT(*) FROM {qualified('gold_products')}) AS products,
            (SELECT COUNT(*) FROM {qualified('silver_product_history')}
              WHERE valid_from >= DATE'{week_start}' AND valid_from < DATE'{week_end}') AS versions,
            (SELECT COUNT(*) FROM {qualified('gold_change_events')} WHERE {window}) AS events,
            (SELECT COUNT(*) FROM {qualified('gold_change_events_labeled')}
              WHERE {window} AND label = 'real reformulation') AS reformulations,
            (SELECT COUNT(*) FROM {qualified('gold_change_events_labeled')}
              WHERE {window} AND label = 'data correction') AS corrections
    """).iloc[0]
    shrink = query_df(f"""
        SELECT s.*, l.label
        FROM {qualified('gold_shrinkflation_candidates')} s
        LEFT JOIN {qualified('gold_change_events_labeled')} l
          ON l.version_id = s.version_id AND l.field = 'quantity'
        WHERE {shrink_window} AND s.is_strong_candidate
        ORDER BY s.pct_change
    """)
    recipe = query_df(f"""
        SELECT *
        FROM {qualified('gold_change_events_labeled')}
        WHERE {window}
          AND label = 'real reformulation'
          AND (pct_change IS NULL OR pct_change > -50 AND pct_change < 100)
        ORDER BY CASE WHEN field IN ('sugars_100g', 'salt_100g', 'fat_100g', 'additives') THEN 0 ELSE 1 END,
                 confidence DESC
        LIMIT 30
    """)
    return summary, shrink, recipe


def render(week_start, summary, shrink, recipe):
    week_end = week_start + timedelta(days=6)
    lines = [
        f"# What changed in week {week_start:%G-W%V}",
        "",
        f"{week_start:%d %b %Y} – {week_end:%d %b %Y} · products tracked: {int(summary.products):,} · "
        f"new product versions: {int(summary.versions):,} · changed fields: {int(summary.events):,}",
        "",
        "Results are **candidates found in community data**, not claims about brands: "
        "Open Food Facts records are edited by volunteers and apps and can be wrong. "
        "Every row links to the product page with its edit history. Nutrient values that halve or more than double are left out, "
        "they are almost always fixes of wrong data.",
        "",
        "## Pack size went down, everything else stayed the same",
        "",
    ]
    if len(shrink):
        lines.append(_table(
            ["Product", "Brand", "Category", "Old", "Old since", "New", "Change", "Label"],
            [[_link(r), _cell(r["brands"], 30), _cell(r["category"]), _cell(r["old_quantity"]),
              f"{r['prev_valid_from']:%Y-%m-%d}", _cell(r["new_quantity"]), f"{r['pct_change']:.1f}%",
              _cell(r["label"])] for _, r in shrink.iterrows()],
            nowrap=True,
        ))
    else:
        lines.append("No shrinkflation candidates this week.")
    lines += ["", "## Recipe changes", "",
              f"Changes labeled as real reformulation: {int(summary.reformulations):,} "
              f"(data corrections: {int(summary.corrections):,}).", ""]
    if len(recipe):
        lines.append(_table(
            ["Product", "Brand", "Category", "Field", "Old", "New", "Confidence"],
            [[_link(r), _cell(r["brands"], 30), _cell(r["category"]), FIELD_LABELS.get(r["field"], r["field"]),
              _cell(r["old_value"], 50), _cell(r["new_value"], 50),
              f"{r['confidence']:.2f}"] for _, r in recipe.iterrows()],
        ))
    else:
        lines.append("No recipe changes this week.")
    lines += ["", "---", "", "Data from [Open Food Facts](https://world.openfoodfacts.org), "
              "available under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/).", ""]
    return "\n".join(lines)


def latest_candidates(limit=20):
    return query_df(f"""
        SELECT *
        FROM {qualified('gold_shrinkflation_candidates')}
        WHERE is_strong_candidate
        ORDER BY detected_at DESC
        LIMIT {limit}
    """)


def render_latest(latest):
    return "\n".join([
        "## Latest pack size candidates",
        "",
        f"The {len(latest)} most recent candidates from any week. Old since is the date of the version with the old "
        "pack size, Detected is the date of the edit that changed it.",
        "",
        _table(
            ["Product", "Brand", "Category", "Old", "Old since", "New", "Change", "Detected"],
            [[_link(r), _cell(r["brands"], 30), _cell(r["category"]), _cell(r["old_quantity"]),
              f"{r['prev_valid_from']:%Y-%m-%d}", _cell(r["new_quantity"]), f"{r['pct_change']:.1f}%",
              f"{r['detected_at']:%Y-%m-%d}"] for _, r in latest.iterrows()],
            nowrap=True,
        ),
        "",
        "",
    ])


def write_index(output, latest):
    archive = sorted((output / "digest").glob("*.md"), reverse=True)
    links = "\n".join(f"- [{p.stem}](digest/{p.stem}.html)" for p in archive)
    page = archive[0].read_text(encoding="utf-8")
    page = page.replace("# What changed", "# Shrinkflation watch: what changed", 1)
    page = page.replace("## Recipe changes", render_latest(latest) + "## Recipe changes", 1)
    (output / "index.md").write_text(f"{page}\n## Archive\n\n{links}\n", encoding="utf-8")


def build_digest(output, week=None):
    week_start = date.fromisoformat(week) if week else last_full_week()
    summary, shrink, recipe = collect(week_start)
    path = Path(output) / "digest" / f"{week_start:%G-W%V}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(week_start, summary, shrink, recipe), encoding="utf-8")
    write_index(Path(output), latest_candidates())
    return path
