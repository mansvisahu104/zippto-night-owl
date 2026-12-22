-- ============================================================================
-- Zippto Night Owl — SQL Cleaning, Deduplication & Dimensional Modeling (SQLite)
-- Source tables loaded verbatim from data/raw/*.csv and cost_sheet.json:
--   raw_orders, raw_customers, raw_stores, raw_riders, raw_experiment,
--   cost_rider_by_hour, cost_sheet
-- ============================================================================

DROP TABLE IF EXISTS stg_orders_normalized;
DROP TABLE IF EXISTS stg_orders_dedup;
DROP TABLE IF EXISTS fact_refunds;
DROP TABLE IF EXISTS fact_store_nights;
DROP TABLE IF EXISTS fact_orders_clean;
DROP TABLE IF EXISTS fact_orders_all_clean;
DROP TABLE IF EXISTS dim_params;

-- 0. Global analysis parameters
CREATE TABLE dim_params AS
SELECT
    '2026-08-03 00:00:00' AS start_ist,
    '2026-09-28 00:00:00' AS launch_ist,   -- Start of Week 9 (56 nights through 2026-11-22)
    '2026-11-22'          AS end_date_ist;

-- 1. Normalize city spellings & convert UTC (legacy_pos) timestamps to IST (+05:30)
CREATE TABLE stg_orders_normalized AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city AS city_raw,
    CASE lower(trim(o.city))
        WHEN 'bengaluru' THEN 'Bengaluru'
        WHEN 'bangalore' THEN 'Bengaluru'
        WHEN 'blr'       THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'
        WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'
        WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad'
        WHEN 'hyd'       THEN 'Hyderabad'
        ELSE 'UNKNOWN'
    END AS city,
    o.created_at AS created_at_raw,
    o.source_system,
    CASE
        WHEN o.source_system = 'legacy_pos' OR o.created_at LIKE '%Z' THEN 1
        ELSE 0
    END AS is_utc_source,
    CASE
        WHEN o.source_system = 'legacy_pos'
            THEN datetime(replace(replace(o.created_at, 'T', ' '), 'Z', ''), '+5 hours', '+30 minutes')
        ELSE datetime(o.created_at)
    END AS created_at_ist,
    o.status,
    CAST(o.gmv AS REAL) AS gmv,
    CAST(o.discount AS REAL) AS discount,
    CAST(o.delivery_fee AS REAL) AS delivery_fee,
    NULLIF(trim(COALESCE(o.promo_code, '')), '') AS promo_code,
    CAST(o.promised_minutes AS INTEGER) AS promised_minutes,
    CASE WHEN o.delivered_minutes IS NULL OR o.delivered_minutes = '' THEN NULL
         ELSE CAST(o.delivered_minutes AS REAL)
    END AS delivered_minutes,
    CASE WHEN lower(CAST(o.is_test AS TEXT)) IN ('true', '1') THEN 1 ELSE 0 END AS is_test,
    rowid AS raw_rowid
FROM raw_orders o;

-- 2. Deduplicate on order_id AFTER normalization
--    Prefer app (native IST) and canonical city casing deterministically when breaking ties;
--    all 3,702 duplicate pairs are identical across all 14 normalized business fields.
CREATE TABLE stg_orders_dedup AS
WITH ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY
                CASE WHEN source_system = 'app' THEN 0 ELSE 1 END,
                CASE WHEN city_raw = city THEN 0 ELSE 1 END,
                raw_rowid
        ) AS rn
    FROM stg_orders_normalized
)
SELECT *
FROM ranked
WHERE rn = 1;

-- 3. Separate clean non-test rows (all statuses: DELIVERED, CANCELLED, REFUNDED)
CREATE TABLE fact_orders_all_clean AS
SELECT
    d.order_id,
    d.customer_id,
    d.store_id,
    d.rider_id,
    d.city,
    d.created_at_ist,
    date(d.created_at_ist) AS order_date_ist,
    CAST(strftime('%H', d.created_at_ist) AS INTEGER) AS hour_ist,
    CASE
        WHEN CAST(strftime('%H', d.created_at_ist) AS INTEGER) BETWEEN 0 AND 3 THEN 'Night'
        ELSE 'Day'
    END AS day_part,
    CASE
        WHEN CAST(strftime('%H', d.created_at_ist) AS INTEGER) BETWEEN 0 AND 3 THEN '00-03 Night'
        WHEN CAST(strftime('%H', d.created_at_ist) AS INTEGER) BETWEEN 6 AND 11 THEN '06-11 Morning'
        WHEN CAST(strftime('%H', d.created_at_ist) AS INTEGER) BETWEEN 12 AND 16 THEN '12-16 Afternoon'
        WHEN CAST(strftime('%H', d.created_at_ist) AS INTEGER) BETWEEN 17 AND 21 THEN '17-21 Evening'
        ELSE '22-23 Late Night'
    END AS hour_band,
    CASE WHEN d.created_at_ist >= p.launch_ist THEN 1 ELSE 0 END AS is_post_launch,
    CAST((julianday(date(d.created_at_ist)) - julianday(date(p.start_ist))) / 7 AS INTEGER) + 1 AS week_num,
    d.status,
    d.gmv,
    d.discount,
    d.delivery_fee,
    d.promo_code,
    d.promised_minutes,
    d.delivered_minutes,
    d.source_system,
    d.is_utc_source
FROM stg_orders_dedup d
CROSS JOIN dim_params p
WHERE d.is_test = 0;

-- 4. Link refund rows (order_id ending in '-R', negative GMV, timestamp +6h after order)
--    back to their ORIGINAL delivered order_id so refunds always inherit the original
--    order's city, date, hour, day_part, week, and experiment group.
CREATE TABLE fact_refunds AS
SELECT
    r.order_id AS refund_order_id,
    CASE
        WHEN r.order_id LIKE '%-R' THEN substr(r.order_id, 1, length(r.order_id) - 2)
        ELSE r.order_id
    END AS orig_order_id,
    r.created_at_ist AS refund_created_at_ist,
    r.gmv AS refund_gmv_signed,
    ABS(r.gmv) AS refund_amount
FROM fact_orders_all_clean r
WHERE r.status = 'REFUNDED';

-- 5. Build complete store x night spine for post-launch nights (16 stores x 56 nights = 896)
--    Guarantees night store cost is counted EVEN IF a store-night has zero orders!
CREATE TABLE fact_store_nights AS
WITH RECURSIVE dates(dt) AS (
    SELECT date(launch_ist) FROM dim_params
    UNION ALL
    SELECT date(dt, '+1 day')
    FROM dates, dim_params
    WHERE dt < end_date_ist
),
night_order_counts AS (
    SELECT
        store_id,
        order_date_ist,
        COUNT(*) AS night_orders
    FROM fact_orders_all_clean
    WHERE status = 'DELIVERED'
      AND is_post_launch = 1
      AND day_part = 'Night'
    GROUP BY store_id, order_date_ist
)
SELECT
    s.store_id,
    s.city,
    d.dt AS night_date_ist,
    COALESCE(n.night_orders, 0) AS night_orders,
    cs.night_store_cost_per_store_per_night_inr AS store_night_cost,
    CASE
        WHEN COALESCE(n.night_orders, 0) > 0
            THEN cs.night_store_cost_per_store_per_night_inr / n.night_orders
        ELSE NULL
    END AS store_cost_per_order
FROM raw_stores s
CROSS JOIN dates d
CROSS JOIN cost_sheet cs
LEFT JOIN night_order_counts n
    ON s.store_id = n.store_id
   AND d.dt = n.order_date_ist
WHERE lower(CAST(s.night_enabled AS TEXT)) IN ('true', '1');

-- 6. Final cleaned DELIVERED fact table with refunds, experiment group, and unit economics
CREATE TABLE fact_orders_clean AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city,
    o.created_at_ist,
    o.order_date_ist,
    o.hour_ist,
    o.day_part,
    o.hour_band,
    o.is_post_launch,
    o.week_num,
    o.gmv,
    o.discount,
    o.delivery_fee,
    o.promo_code,
    o.promised_minutes,
    o.delivered_minutes,
    CASE WHEN o.delivered_minutes <= o.promised_minutes THEN 1 ELSE 0 END AS is_on_time,
    COALESCE(r.refund_amount, 0.0) AS refund_amount,
    CASE WHEN r.orig_order_id IS NOT NULL THEN 1 ELSE 0 END AS is_refunded,
    o.gmv - COALESCE(r.refund_amount, 0.0) AS net_gmv,
    e.experiment_group,
    s.night_enabled,
    -- Revenue & cost components per cost_sheet.json:
    --   Net revenue = 22% * (GMV - discount) + delivery_fee
    --   Also track net_rev_after_refund = 22% * (GMV - refund - discount) + delivery_fee
    --   for sensitivity comparison!
    cs.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee AS net_revenue,
    cs.gross_margin_on_goods * (o.gmv - COALESCE(r.refund_amount, 0.0) - o.discount) + o.delivery_fee AS net_revenue_post_refund,
    rh.rider_cost_per_order AS rider_cost,
    cs.packaging_cost_per_order AS packaging_cost,
    CASE
        WHEN o.day_part = 'Night' AND o.is_post_launch = 1 THEN COALESCE(sn.store_cost_per_order, 0.0)
        ELSE 0.0
    END AS night_store_cost_alloc,
    -- Primary contribution margin (cost_sheet.json literal formula)
    (cs.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee)
        - rh.rider_cost_per_order
        - cs.packaging_cost_per_order
        - CASE WHEN o.day_part = 'Night' AND o.is_post_launch = 1 THEN COALESCE(sn.store_cost_per_order, 0.0) ELSE 0.0 END
        AS contribution_margin,
    -- Alternative contribution margin (deducting gross margin lost on refunded goods)
    (cs.gross_margin_on_goods * (o.gmv - COALESCE(r.refund_amount, 0.0) - o.discount) + o.delivery_fee)
        - rh.rider_cost_per_order
        - cs.packaging_cost_per_order
        - CASE WHEN o.day_part = 'Night' AND o.is_post_launch = 1 THEN COALESCE(sn.store_cost_per_order, 0.0) ELSE 0.0 END
        AS contribution_margin_post_refund
FROM fact_orders_all_clean o
CROSS JOIN cost_sheet cs
LEFT JOIN (
    SELECT orig_order_id, SUM(refund_amount) AS refund_amount
    FROM fact_refunds
    GROUP BY orig_order_id
) r ON o.order_id = r.orig_order_id
LEFT JOIN raw_experiment e ON o.customer_id = e.customer_id
LEFT JOIN raw_stores s ON o.store_id = s.store_id
LEFT JOIN cost_rider_by_hour rh ON o.hour_ist = rh.hour
LEFT JOIN fact_store_nights sn
    ON o.store_id = sn.store_id
   AND o.order_date_ist = sn.night_date_ist
   AND o.day_part = 'Night'
   AND o.is_post_launch = 1
WHERE o.status = 'DELIVERED';

CREATE INDEX IF NOT EXISTS idx_foc_post_daypart ON fact_orders_clean(is_post_launch, day_part);
CREATE INDEX IF NOT EXISTS idx_foc_city_week ON fact_orders_clean(city, week_num);
CREATE INDEX IF NOT EXISTS idx_foc_customer ON fact_orders_clean(customer_id);
CREATE INDEX IF NOT EXISTS idx_foc_exp ON fact_orders_clean(experiment_group);
CREATE INDEX IF NOT EXISTS idx_son_order_id ON stg_orders_normalized(order_id);
CREATE INDEX IF NOT EXISTS idx_sod_order_id ON stg_orders_dedup(order_id);
