/* Zippto Night Owl - 12 answer queries
   Run on cleaned_delivered_orders.csv or import it as cleaned_delivered_orders.
   Night is 00:00:00 through 03:59:59 IST (hour >= 0 and hour < 4).
   Since-launch data has already been filtered to 28 September 2026 onward.
*/

-- 1. Delivered orders after cleaning (all 16 weeks)
SELECT COUNT(*) AS delivered_orders
FROM cleaned_delivered_orders;

-- 2. Net GMV by city since launch, ranked
SELECT city,
       SUM(net_gmv) AS net_gmv
FROM cleaned_delivered_orders
WHERE is_since_launch = 1
GROUP BY city
ORDER BY net_gmv DESC;

-- 3. Night order share since launch
SELECT 100.0 * SUM(CASE WHEN hour_band = 'Night' THEN 1 ELSE 0 END) / COUNT(*) AS night_share_pct
FROM cleaned_delivered_orders
WHERE is_since_launch = 1;

-- 4. AOV by hour band since launch
SELECT hour_band, AVG(gmv_abs) AS average_gmv
FROM cleaned_delivered_orders
WHERE is_since_launch = 1
GROUP BY hour_band;

-- 5. On-time percentage by hour band since launch
SELECT hour_band,
       100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) AS on_time_pct
FROM cleaned_delivered_orders
WHERE is_since_launch = 1
GROUP BY hour_band;

-- 6. Contribution margin per order by hour band
SELECT hour_band,
       SUM(contribution_margin) / COUNT(*) AS cm_per_order
FROM cleaned_delivered_orders
WHERE is_since_launch = 1
GROUP BY hour_band;

-- 7. City with the most negative night contribution margin per order
SELECT city,
       SUM(contribution_margin) / COUNT(*) AS cm_per_night_order
FROM cleaned_delivered_orders
WHERE is_since_launch = 1 AND hour_band = 'Night'
GROUP BY city
ORDER BY cm_per_night_order ASC
LIMIT 1;

-- 8. Night repeat rate since launch
WITH night_customers AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM cleaned_delivered_orders
    WHERE is_since_launch = 1 AND hour_band = 'Night'
    GROUP BY customer_id
)
SELECT 100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*) AS repeat_rate_pct
FROM night_customers;

-- 9. Refund rate by hour band since launch
SELECT hour_band,
       100.0 * SUM(refund_gmv) / NULLIF(SUM(gmv_abs), 0) AS refund_rate_pct
FROM cleaned_delivered_orders
WHERE is_since_launch = 1
GROUP BY hour_band;

-- 10. Duplicate order rows removed
-- Answer: COUNT(raw rows) - COUNT(DISTINCT order_id) = 340249 - 336547
SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed
FROM raw_orders;

-- 11. Raw rows with UTC timestamps
SELECT COUNT(*) AS utc_rows
FROM raw_orders
WHERE source_system = 'legacy_pos' OR created_at LIKE '%Z';

-- 12. Experiment night orders per assigned user and lift
WITH night_orders AS (
    SELECT customer_id, COUNT(*) AS orders
    FROM cleaned_delivered_orders
    WHERE is_since_launch = 1 AND hour_band = 'Night'
    GROUP BY customer_id
),
full_assignment AS (
    SELECT a.customer_id, a.experiment_group,
           COALESCE(n.orders, 0) AS night_orders
    FROM experiment_assignment a
    LEFT JOIN night_orders n ON n.customer_id = a.customer_id
),
summary AS (
    SELECT experiment_group,
           AVG(night_orders) AS night_orders_per_assigned_user
    FROM full_assignment
    GROUP BY experiment_group
)
SELECT *,
       100.0 * (night_orders_per_assigned_user /
       (SELECT night_orders_per_assigned_user FROM summary WHERE experiment_group = 'control') - 1) AS lift_pct
FROM summary;
