/* DuckDB-style raw-to-analytical cleaning reference.
   Mixed timestamp conversion must happen before hour-band classification.
*/

WITH deduplicated AS (
    SELECT *
    FROM raw_orders
    QUALIFY ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY created_at) = 1
),
standardized AS (
    SELECT *,
           CASE LOWER(TRIM(city))
               WHEN 'mumbai' THEN 'Mumbai'
               WHEN 'bombay' THEN 'Mumbai'
               WHEN 'bengaluru' THEN 'Bengaluru'
               WHEN 'bangalore' THEN 'Bengaluru'
               WHEN 'blr' THEN 'Bengaluru'
               WHEN 'gurugram' THEN 'Gurugram'
               WHEN 'gurgaon' THEN 'Gurugram'
               WHEN 'hyd' THEN 'Hyderabad'
               ELSE TRIM(city)
           END AS city_clean,
           CASE
               WHEN created_at LIKE '%Z'
               THEN CAST(TRY_CAST(created_at AS TIMESTAMPTZ) AT TIME ZONE 'Asia/Kolkata' AS TIMESTAMP)
               WHEN source_system = 'legacy_pos'
               THEN timezone('Asia/Kolkata', timezone('UTC', TRY_CAST(created_at AS TIMESTAMP)))
               ELSE TRY_CAST(created_at AS TIMESTAMP)
           END AS created_at_ist,
           REGEXP_REPLACE(order_id, '-R$', '') AS base_order_id
    FROM deduplicated
    WHERE is_test = FALSE
      AND status <> 'CANCELLED'
),
refund_by_order AS (
    SELECT base_order_id, SUM(ABS(gmv)) AS refund_gmv
    FROM standardized
    WHERE status = 'REFUNDED'
    GROUP BY base_order_id
)
SELECT s.*,
       CASE WHEN EXTRACT(HOUR FROM s.created_at_ist) < 4 THEN 'Night' ELSE 'Day' END AS hour_band,
       s.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00' AS is_since_launch,
       COALESCE(r.refund_gmv, 0) AS refund_gmv
FROM standardized s
LEFT JOIN refund_by_order r ON r.base_order_id = s.base_order_id
WHERE s.status = 'DELIVERED';
