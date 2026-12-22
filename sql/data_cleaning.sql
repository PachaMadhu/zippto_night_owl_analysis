/* Raw-to-analytical cleaning logic.
   This SQL describes the transformations implemented in analysis.py.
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
               WHEN 'bengaluru ' THEN 'Bengaluru'
               WHEN 'bangalore' THEN 'Bengaluru'
               WHEN 'blr' THEN 'Bengaluru'
               WHEN 'gurugram' THEN 'Gurugram'
               WHEN 'gurgaon' THEN 'Gurugram'
               WHEN 'hyderabad' THEN 'Hyderabad'
               WHEN 'hyd' THEN 'Hyderabad'
               ELSE TRIM(city)
           END AS city_clean,
           CASE
               WHEN created_at LIKE '%Z' OR source_system = 'legacy_pos'
               THEN 'UTC -> converted to IST'
               ELSE 'IST'
           END AS timestamp_treatment,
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
       COALESCE(r.refund_gmv, 0) AS refund_gmv
FROM standardized s
LEFT JOIN refund_by_order r ON r.base_order_id = s.base_order_id
WHERE s.status = 'DELIVERED';
