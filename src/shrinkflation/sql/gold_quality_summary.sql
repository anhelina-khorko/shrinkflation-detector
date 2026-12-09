CREATE OR REPLACE TABLE {quality} AS
WITH rules (rule, severity, description) AS (
    VALUES {rules_values}
),
checked AS (
    SELECT COALESCE(category, 'Unknown') AS category, code, last_modified_t, source_file
    FROM {silver}
    UNION
    SELECT COALESCE(category, 'Unknown') AS category, code, last_modified_t, source_file
    FROM {quarantine}
),
failures AS (
    SELECT COALESCE(s.category, 'Unknown') AS category, s.code, s.last_modified_t, s.source_file, w.rule
    FROM {silver} s
    LATERAL VIEW EXPLODE(s.dq_warnings) w AS rule
    UNION
    SELECT COALESCE(category, 'Unknown') AS category, code, last_modified_t, source_file, rule
    FROM {quarantine}
),
totals AS (
    SELECT category, COUNT(*) AS records_checked
    FROM checked
    GROUP BY category
),
failed AS (
    SELECT category, rule, COUNT(*) AS records_failed
    FROM failures
    GROUP BY category, rule
),
record_rules AS (
    SELECT
        t.category,
        r.rule,
        r.severity,
        r.description,
        t.records_checked,
        COALESCE(f.records_failed, 0) AS records_failed
    FROM totals t
    CROSS JOIN rules r
    LEFT JOIN failed f
      ON f.category = t.category
     AND f.rule = r.rule
    WHERE r.rule <> 'one_current_record_per_barcode'
),
current_rows AS (
    SELECT code, MAX_BY(COALESCE(category, 'Unknown'), valid_from) AS category, COUNT_IF(is_current) AS current_rows
    FROM {history}
    GROUP BY code
),
table_rules AS (
    SELECT
        c.category,
        r.rule,
        r.severity,
        r.description,
        COUNT(*) AS records_checked,
        COUNT_IF(c.current_rows <> 1) AS records_failed
    FROM current_rows c
    CROSS JOIN rules r
    WHERE r.rule = 'one_current_record_per_barcode'
    GROUP BY c.category, r.rule, r.severity, r.description
)
SELECT
    category,
    rule,
    severity,
    description,
    records_checked,
    records_failed,
    ROUND(records_failed / records_checked, 4) AS fail_rate
FROM (
    SELECT * FROM record_rules
    UNION ALL
    SELECT * FROM table_rules
)
