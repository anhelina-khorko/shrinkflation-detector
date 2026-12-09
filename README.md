# Shrinkflation & recipe change detector

Food products sometimes get smaller or change their recipe without much notice. Open Food Facts has the data to see
this, but there is no feed of "what changed". This project builds one: a daily pipeline that keeps the version history
of about 150k products in five categories (yogurts, breakfast cereals, chocolate, crisps, soft drinks) and flags pack
size and recipe changes.

Python, PySpark, Databricks Free Edition, Delta Lake, GitHub Actions, Power BI, and a small open model
(Qwen2.5-1.5B) for labeling changes.

Everything it finds is a **candidate found in community data**, not a claim about a brand. Open Food Facts records
come from volunteers, apps and producers, and many "changes" are just fixes of wrong data.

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

1. GitHub Actions downloads the daily delta files, keeps the five categories and uploads Parquet files to a Databricks
   Volume (Free Edition has very limited internet access), then starts the Databricks job.
2. The job loads bronze → silver → gold. Every silver record goes through quality rules; records with errors end up in
   `dq_quarantine` and stay out of the history.
3. `silver_product_history` is SCD Type 2, updated with one `MERGE` per run. It handles several versions of a product
   in one batch and skips late records. To have history before the first delta, I loaded 14 monthly snapshots of the
   full export from Hugging Face (one per Git revision, Oct 2025 to Nov 2026).
4. Gold: one change event per changed field, shrinkflation candidates, weekly category trends, a quality summary.
5. Each change event gets a label, by rules first and by the model for the rest.
6. Power BI report on the gold tables, and a weekly digest page on GitHub Pages.

## Results (9 Dec 2026)

- 150,725 products, 264,188 versions, 127,955 change events.
- 101 pack size drops where name, brand, category and nutrients per 100 g stayed the same. 61 of them drop by 50% or
  more, which is usually a multipack vs a single item. The other 40 have a median of -12.6%, e.g. Danone Hipro skyr
  450 → 400 g, Fage Total 0% 500 → 450 g, Nestlé Chocapic 430 → 375 g.
- No visible sugar trend. Compared with 13 weeks earlier, 179 yogurts have less sugar and 107 more, out of 33k.
- 2.1% of records fail an error rule, mostly a bad EAN checksum. 40% have no quantity at all.
- In the last 30 days 41% of the changes are noise and 37% are data corrections. 14% are labeled as real
  reformulations, but the hand-labeled sample shows that most of those are corrections too.

## Labeling changes

Labels: real reformulation, pack size change, data correction, translation or formatting, noise.

Rules take the clear cases: reverted edits, x10/x1000 and kJ/kcal slips, zero fills, formatting-only edits, name and
brand edits, Nutri-Score, small nutrient changes. The rest goes to Qwen2.5-1.5B-Instruct on CPU. The prompt shows the
old and new value and the other fields changed in the same edit, and the answer is the most likely letter.

Results on 150 events I labeled by hand before looking at any predictions ([labeled_changes.csv](docs/labeled_changes.csv),
[notebook](notebooks/change_classifier_evaluation.ipynb)). "Rules only" means the same rules plus a simple baseline
for the rest (quantity change = pack size, big nutrient change = reformulation, otherwise noise).

| | rules only | rules + model |
|---|---|---|
| accuracy | 55% | 67% |
| macro F1 | 0.48 | 0.52 |
| accuracy on the 77 events no rule decides | 22% | 44% |
| F1 real reformulation | 0.31 | 0.26 |
| F1 pack size change | 0.58 | 0.58 |
| F1 data correction | 0.47 | 0.67 |
| F1 translation or formatting | 0.18 | 0.18 |
| F1 noise | 0.85 | 0.91 |

The rules decide about half of the events and are right 90% of the time there. The model is much better than the
baseline at spotting data corrections, but real reformulations are still hard: most events it calls a reformulation
are fixes of wrong data, and it calls every big quantity jump a pack size change. So I use the labels for shares and
filtering in the report, not as a verdict on a single product.

## Repo

```
src/shrinkflation/   ingest, pipeline (Spark job), sql (gold tables), databricks, ai, digest, cli
jobs/                Databricks job entry point
notebooks/           classifier evaluation
powerbi/             PBIP project (TMDL model, PBIR report)
docs/                digest pages for GitHub Pages, hand labels
.github/workflows/   daily pipeline, weekly digest
```

## Running it

Put `DATABRICKS_HOST` and `DATABRICKS_TOKEN` into `.env`. Snapshots have to be uploaded before the deltas,
because the history is built in time order.

```
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[ingest,ai]"
copy .env.example .env

shrinkflation ingest-snapshots
shrinkflation ingest-deltas
shrinkflation upload
shrinkflation deploy
shrinkflation run
shrinkflation classify --days 30
shrinkflation digest --output docs
```

For the daily run, add `DATABRICKS_HOST` and `DATABRICKS_TOKEN` as repository secrets and turn on GitHub Pages from
`/docs`. The Power BI report is `powerbi/shrinkflation.pbip`; set the Databricks parameters and refresh.

## Data

Data from [Open Food Facts](https://world.openfoodfacts.org), under the
[Open Database License](https://opendatacommons.org/licenses/odbl/1-0/). Published derived data (digest pages,
labeled events) is shared under the same license.
