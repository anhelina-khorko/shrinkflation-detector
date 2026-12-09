from dataclasses import dataclass, field

CATEGORIES = {
    "en:yogurts": "Yogurts",
    "en:breakfast-cereals": "Breakfast cereals",
    "en:chocolates": "Chocolate",
    "en:crisps": "Crisps",
    "en:sodas": "Soft drinks",
}

NUTRIENTS = {
    "energy-kcal": "energy_kcal_100g",
    "energy-kj": "energy_kj_100g",
    "fat": "fat_100g",
    "saturated-fat": "saturated_fat_100g",
    "carbohydrates": "carbohydrates_100g",
    "sugars": "sugars_100g",
    "fiber": "fiber_100g",
    "proteins": "proteins_100g",
    "salt": "salt_100g",
    "sodium": "sodium_100g",
}

MASS_NUTRIENTS = [c for c in NUTRIENTS.values() if not c.startswith("energy")]

DELTA_BASE_URL = "https://static.openfoodfacts.org/data/delta"
SNAPSHOT_REPO = "openfoodfacts/product-database"
SNAPSHOT_FILE = "food.parquet"

PRODUCT_URL = "https://world.openfoodfacts.org/product/{code}"

SHRINK_MIN_DROP_PCT = 3.0
SHRINK_NUTRIENT_TOLERANCE_PCT = 5.0
SHRINK_NUTRIENT_TOLERANCE_ABS = 0.1

REFORMULATION_THRESHOLDS = {
    "sugars_100g": (10.0, 0.5),
    "fat_100g": (10.0, 0.5),
    "saturated_fat_100g": (10.0, 0.3),
    "salt_100g": (10.0, 0.1),
    "carbohydrates_100g": (10.0, 1.0),
    "proteins_100g": (10.0, 0.5),
    "fiber_100g": (10.0, 0.5),
    "energy_kcal_100g": (10.0, 10.0),
}

INGREDIENTS_SIMILARITY_THRESHOLD = 0.9
REVERT_WINDOW_DAYS = 7


@dataclass(frozen=True)
class Tables:
    catalog: str = "workspace"
    schema: str = "shrinkflation"
    landing_path: str = ""
    names: dict = field(default_factory=lambda: {
        "bronze": "bronze_products_raw",
        "silver": "silver_products_clean",
        "quarantine": "dq_quarantine",
        "history": "silver_product_history",
        "events": "gold_change_events",
        "shrinkflation": "gold_shrinkflation_candidates",
        "trends": "gold_category_trends",
        "labels": "gold_change_labels",
        "quality": "gold_quality_summary",
        "runs": "ops_pipeline_runs",
        "processed": "ops_processed_files",
    })

    def __getattr__(self, item):
        names = object.__getattribute__(self, "names")
        if item in names:
            prefix = f"{self.catalog}.{self.schema}" if self.catalog else self.schema
            return f"{prefix}.{names[item]}"
        raise AttributeError(item)

    @property
    def landing(self):
        return self.landing_path or f"/Volumes/{self.catalog}/{self.schema}/landing"

    @property
    def prefix(self):
        return f"{self.catalog}.{self.schema}" if self.catalog else self.schema
