CREATE OR REPLACE TABLE {shrinkflation} AS
WITH versions AS (
    SELECT
        h.*,
        LAG(product_name) OVER w AS prev_product_name,
        LAG(brands) OVER w AS prev_brands,
        LAG(category) OVER w AS prev_category,
        LAG(quantity_value) OVER w AS prev_quantity_value,
        LAG(quantity_unit) OVER w AS prev_quantity_unit,
        LAG(quantity_label) OVER w AS prev_quantity_label,
        LAG(valid_from) OVER w AS prev_valid_from,
        LAG(energy_kcal_100g) OVER w AS prev_energy_kcal_100g,
        LAG(fat_100g) OVER w AS prev_fat_100g,
        LAG(saturated_fat_100g) OVER w AS prev_saturated_fat_100g,
        LAG(carbohydrates_100g) OVER w AS prev_carbohydrates_100g,
        LAG(sugars_100g) OVER w AS prev_sugars_100g,
        LAG(proteins_100g) OVER w AS prev_proteins_100g,
        LAG(salt_100g) OVER w AS prev_salt_100g,
        LEAD(quantity_value) OVER w AS next_quantity_value,
        LEAD(valid_from) OVER w AS next_valid_from
    FROM {history} h
    WINDOW w AS (PARTITION BY code ORDER BY valid_from)
),
compared AS (
    SELECT
        *,
        ROUND(try_divide(quantity_value - prev_quantity_value, prev_quantity_value) * 100, 2) AS pct_change,
        {nutrients_within_tolerance} AS nutrients_within_tolerance,
        {nutrients_compared} AS nutrients_compared
    FROM versions
    WHERE prev_quantity_value IS NOT NULL
      AND quantity_value IS NOT NULL
      AND quantity_unit = prev_quantity_unit
)
SELECT
    code,
    product_name,
    brands,
    category,
    country,
    prev_quantity_label AS old_quantity,
    quantity_label AS new_quantity,
    quantity_unit,
    prev_quantity_value AS old_quantity_value,
    quantity_value AS new_quantity_value,
    pct_change,
    nutrients_compared,
    prev_valid_from,
    valid_from AS detected_at,
    CAST(DATE_TRUNC('WEEK', valid_from) AS DATE) AS detected_week,
    DATEDIFF(valid_from, prev_valid_from) AS days_since_previous,
    last_modified_by AS editor,
    editor_type,
    COALESCE(next_quantity_value = prev_quantity_value AND next_valid_from <= valid_from + INTERVAL {revert_days} DAYS, FALSE)
        AS reverted_within_{revert_days}_days,
    pct_change <= -50 AS extreme_drop,
    NOT COALESCE(next_quantity_value = prev_quantity_value AND next_valid_from <= valid_from + INTERVAL {revert_days} DAYS, FALSE)
        AND pct_change > -50 AS is_strong_candidate,
    version_id,
    CONCAT('{product_url}', code) AS product_url
FROM compared
WHERE pct_change <= -{min_drop_pct}
  AND compact_text(product_name) <=> compact_text(prev_product_name)
  AND compact_text(brands) <=> compact_text(prev_brands)
  AND category <=> prev_category
  AND nutrients_within_tolerance
