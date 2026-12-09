CREATE OR REPLACE TABLE {trends} AS
WITH bounds AS (
    SELECT CAST(DATE_TRUNC('WEEK', MAX(valid_from)) AS DATE) AS last_week
    FROM {history}
),
weeks AS (
    SELECT EXPLODE(SEQUENCE(CAST(DATE_TRUNC('WEEK', TIMESTAMP '{trend_start}') AS DATE), last_week, INTERVAL 1 WEEK))
        AS week_start
    FROM bounds
),
as_of AS (
    SELECT
        w.week_start,
        h.code,
        h.category,
        h.sugars_100g,
        h.salt_100g,
        h.fat_100g,
        h.saturated_fat_100g,
        CASE WHEN h.ingredients_text IS NOT NULL THEN h.additives_n END AS additives_n
    FROM weeks w
    JOIN {history} h
      ON h.valid_from < DATE_ADD(w.week_start, 7)
     AND (h.valid_to IS NULL OR h.valid_to >= DATE_ADD(w.week_start, 7))
),
quarter_ago AS (
    SELECT
        a.week_start,
        a.category,
        COUNT(*) AS sugar_compared_13w,
        COUNT_IF(a.sugars_100g < b.sugars_100g - 0.05) AS sugar_down_13w,
        COUNT_IF(a.sugars_100g > b.sugars_100g + 0.05) AS sugar_up_13w
    FROM as_of a
    JOIN as_of b
      ON a.code = b.code
     AND b.week_start = DATE_SUB(a.week_start, 91)
    WHERE a.sugars_100g IS NOT NULL
      AND b.sugars_100g IS NOT NULL
    GROUP BY a.week_start, a.category
)
SELECT
    a.week_start,
    a.category,
    COUNT(*) AS products,
    ROUND(AVG(a.sugars_100g), 3) AS avg_sugars_100g,
    ROUND(AVG(a.salt_100g), 3) AS avg_salt_100g,
    ROUND(AVG(a.fat_100g), 3) AS avg_fat_100g,
    ROUND(AVG(a.saturated_fat_100g), 3) AS avg_saturated_fat_100g,
    ROUND(AVG(a.additives_n), 3) AS avg_additives,
    COALESCE(MAX(q.sugar_compared_13w), 0) AS sugar_compared_13w,
    COALESCE(MAX(q.sugar_down_13w), 0) AS sugar_down_13w,
    COALESCE(MAX(q.sugar_up_13w), 0) AS sugar_up_13w
FROM as_of a
LEFT JOIN quarter_ago q
  ON a.week_start = q.week_start
 AND a.category = q.category
GROUP BY a.week_start, a.category
