# Shrinkflation & recipe change detector

Food products get smaller or change their recipe without much notice. Open Food Facts has the data to see this, but
no feed of what changed. This is that feed: a daily pipeline that keeps the version history of about 150k products in
five categories (yogurts, breakfast cereals, chocolate, crisps, soft drinks) and flags pack size and recipe changes.
Everything it finds is a candidate found in community data, not a claim about a brand.

Python, PySpark, Databricks Free Edition, Delta Lake, GitHub Actions, Power BI, Qwen2.5-1.5B.

**Weekly digest:** https://anhelina-khorko.github.io/shrinkflation-detector/

![Power BI report](docs/report.png)

## How it works

```mermaid
flowchart LR
    A[Open Food Facts<br/>daily deltas] --> B[GitHub Actions<br/>filter, Parquet]
    H[Monthly snapshots<br/>Hugging Face] --> B
    B --> C[Databricks Volume]
    C --> D[bronze → silver → gold<br/>Delta Lake]
    D --> E[(product history<br/>SCD2)]
    E --> F[change events]
    F --> G[rules + model labels]
    F --> K[Power BI]
    F --> I[weekly digest]
```

- `silver_product_history` is SCD Type 2, one `MERGE` per run, with several versions of a product in one batch and
  late records handled.
- History before the first delta comes from 14 monthly snapshots of the full export (Oct 2025 to Nov 2026).
- Records that fail an error rule go to `dq_quarantine` and stay out of the history.

## Labeling changes

Labels: real reformulation, pack size change, data correction, translation or formatting, noise. Rules take the clear
cases (reverted edits, unit slips, formatting-only edits, small nutrient changes), Qwen2.5-1.5B-Instruct labels the
rest.

Evaluated on 150 events I labeled by hand ([labeled_changes.csv](docs/labeled_changes.csv),
[notebook](notebooks/change_classifier_evaluation.ipynb)). The baseline is the same rules plus quantity change = pack
size, big nutrient change = reformulation, otherwise noise.

| | rules + baseline | rules + model |
|---|---|---|
| accuracy | 55% | 67% |
| macro F1 | 0.48 | 0.52 |
| accuracy on the 77 events no rule decides | 22% | 44% |
| F1 real reformulation | 0.31 | 0.26 |
| F1 pack size change | 0.58 | 0.58 |
| F1 data correction | 0.47 | 0.67 |
| F1 translation or formatting | 0.18 | 0.18 |
| F1 noise | 0.85 | 0.91 |

The rules are right 90% of the time on the half they decide. The model mostly helps with data corrections; real
reformulations are still hard, since most events it calls a reformulation are fixes of wrong data. So the labels are
used for shares and filtering, not as a verdict on a single product.

## Running it

`DATABRICKS_HOST` and `DATABRICKS_TOKEN` go into `.env` and the repository secrets. Snapshots before deltas, the
history is built in time order.

```
pip install -e ".[ingest,ai]"
shrinkflation ingest-snapshots
shrinkflation ingest-deltas
shrinkflation upload
shrinkflation deploy
shrinkflation run
shrinkflation classify --days 30
shrinkflation digest --output docs
```

Power BI: `powerbi/shrinkflation.pbip`, set the Databricks parameters and refresh.

## Data

Data from [Open Food Facts](https://world.openfoodfacts.org), under the
[Open Database License](https://opendatacommons.org/licenses/odbl/1-0/). Published derived data (digest pages,
labeled events) is shared under the same license.
