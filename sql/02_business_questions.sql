-- ============================================================================
-- Zippto Night Owl — Exact SQL Queries for the 12 Business Questions (M3)
-- Runs directly against zippto.db built by sql/01_clean_and_model.sql
-- ============================================================================

-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
-- @name: Q01_delivered_orders
SELECT
    COUNT(*) AS delivered_orders_all_16w
FROM fact_orders_clean;

-- Q2: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
-- @name: Q02_net_gmv_by_city
SELECT
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank,
    city,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_amount), 2) AS refunded_gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv
FROM fact_orders_clean
WHERE is_post_launch = 1
GROUP BY city
ORDER BY net_gmv DESC;

-- Q3: What share of orders since launch are night orders (%)?
-- @name: Q03_night_order_share
SELECT
    COUNT(*) AS total_post_launch_orders,
    SUM(CASE WHEN day_part = 'Night' THEN 1 ELSE 0 END) AS night_orders,
    SUM(CASE WHEN day_part = 'Day' THEN 1 ELSE 0 END) AS day_orders,
    ROUND(100.0 * SUM(CASE WHEN day_part = 'Night' THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_order_share_pct
FROM fact_orders_clean
WHERE is_post_launch = 1;

-- Q4: What is the average order value (GMV) of night orders and of day orders since launch?
-- @name: Q04_aov_night_vs_day
SELECT
    day_part,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS total_gmv,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_gmv), 2) AS aov_net_gmv
FROM fact_orders_clean
WHERE is_post_launch = 1
GROUP BY day_part
ORDER BY day_part DESC;

-- Q5: What is the on-time % (delivered within promised minutes) for night and day since launch?
-- @name: Q05_ontime_pct
SELECT
    day_part,
    COUNT(*) AS orders,
    SUM(is_on_time) AS on_time_orders,
    ROUND(100.0 * SUM(is_on_time) / COUNT(*), 4) AS on_time_pct,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_min,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min
FROM fact_orders_clean
WHERE is_post_launch = 1
GROUP BY day_part
ORDER BY day_part DESC;

-- Q6: Contribution margin per order for night and day since launch
--     (net revenue after discounts, minus rider, packaging and night store cost,
--     including store-nights with no orders)
-- @name: Q06_contribution_margin
WITH store_night_total AS (
    SELECT
        SUM(store_night_cost) AS total_night_store_cost,
        COUNT(*) AS total_store_nights,
        SUM(CASE WHEN night_orders = 0 THEN 1 ELSE 0 END) AS zero_order_store_nights
    FROM fact_store_nights
)
SELECT
    f.day_part,
    COUNT(*) AS orders,
    ROUND(AVG(f.gmv), 2) AS avg_gmv,
    ROUND(AVG(f.discount), 2) AS avg_discount,
    ROUND(AVG(f.delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(f.net_revenue), 2) AS avg_net_revenue,
    ROUND(AVG(f.rider_cost), 2) AS avg_rider_cost,
    ROUND(AVG(f.packaging_cost), 2) AS avg_packaging_cost,
    ROUND(
        CASE WHEN f.day_part = 'Night'
             THEN snt.total_night_store_cost / COUNT(*)
             ELSE 0.0 END,
        2
    ) AS avg_night_store_cost,
    ROUND(
        (SUM(f.net_revenue)
         - SUM(f.rider_cost)
         - SUM(f.packaging_cost)
         - CASE WHEN f.day_part = 'Night' THEN snt.total_night_store_cost ELSE 0.0 END
        ) / COUNT(*),
        2
    ) AS contribution_margin_per_order,
    ROUND(
        (SUM(f.net_revenue_post_refund)
         - SUM(f.rider_cost)
         - SUM(f.packaging_cost)
         - CASE WHEN f.day_part = 'Night' THEN snt.total_night_store_cost ELSE 0.0 END
        ) / COUNT(*),
        2
    ) AS cm_per_order_after_refund_adj,
    ROUND(
        (SUM(f.net_revenue)
         - SUM(f.rider_cost)
         - SUM(f.packaging_cost)
         - CASE WHEN f.day_part = 'Night' THEN snt.total_night_store_cost ELSE 0.0 END
        ),
        2
    ) AS total_contribution_margin
FROM fact_orders_clean f
CROSS JOIN store_night_total snt
WHERE f.is_post_launch = 1
GROUP BY f.day_part
ORDER BY f.day_part DESC;

-- Q7: Which city has the most negative contribution margin per night order?
-- @name: Q07_city_night_margin
WITH city_store_cost AS (
    SELECT
        city,
        SUM(store_night_cost) AS total_night_store_cost,
        COUNT(*) AS store_nights,
        SUM(CASE WHEN night_orders = 0 THEN 1 ELSE 0 END) AS zero_order_store_nights
    FROM fact_store_nights
    GROUP BY city
)
SELECT
    f.city,
    COUNT(*) AS night_orders,
    csc.store_nights,
    ROUND(AVG(f.gmv), 2) AS avg_gmv,
    ROUND(AVG(f.net_revenue), 2) AS avg_net_revenue,
    ROUND(AVG(f.rider_cost), 2) AS avg_rider_cost,
    ROUND(AVG(f.packaging_cost), 2) AS avg_packaging_cost,
    ROUND(csc.total_night_store_cost / COUNT(*), 2) AS avg_night_store_cost,
    ROUND(
        (SUM(f.net_revenue) - SUM(f.rider_cost) - SUM(f.packaging_cost) - csc.total_night_store_cost) / COUNT(*),
        2
    ) AS cm_per_night_order,
    ROUND(
        (SUM(f.net_revenue_post_refund) - SUM(f.rider_cost) - SUM(f.packaging_cost) - csc.total_night_store_cost) / COUNT(*),
        2
    ) AS cm_per_night_order_after_refund_adj,
    ROUND(
        SUM(f.net_revenue) - SUM(f.rider_cost) - SUM(f.packaging_cost) - csc.total_night_store_cost,
        2
    ) AS total_night_cm
FROM fact_orders_clean f
JOIN city_store_cost csc ON f.city = csc.city
WHERE f.is_post_launch = 1
  AND f.day_part = 'Night'
GROUP BY f.city
ORDER BY cm_per_night_order ASC;

-- Q8: Night repeat rate: of customers with >=1 night order since launch, what % placed 2 or more?
-- @name: Q08_night_repeat_rate
WITH customer_night_orders AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM fact_orders_clean
    WHERE is_post_launch = 1
      AND day_part = 'Night'
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_repeat_rate_pct,
    ROUND(AVG(night_orders), 4) AS avg_night_orders_per_night_customer
FROM customer_night_orders;

-- Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch
-- @name: Q09_refund_rate
SELECT
    day_part,
    COUNT(*) AS orders,
    SUM(is_refunded) AS refunded_orders,
    ROUND(100.0 * SUM(is_refunded) / COUNT(*), 4) AS order_refund_rate_pct,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_amount), 2) AS refunded_gmv,
    ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 4) AS gmv_refund_rate_pct
FROM fact_orders_clean
WHERE is_post_launch = 1
GROUP BY day_part
ORDER BY day_part DESC;

-- Q10: How many duplicate order rows did you remove?
-- @name: Q10_duplicates_removed
WITH dup_flagged AS (
    SELECT
        order_id,
        status,
        is_test,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY
                CASE WHEN source_system = 'app' THEN 0 ELSE 1 END,
                CASE WHEN city_raw = city THEN 0 ELSE 1 END,
                raw_rowid
        ) AS rn
    FROM stg_orders_normalized
)
SELECT
    COUNT(*) AS raw_rows,
    SUM(CASE WHEN rn = 1 THEN 1 ELSE 0 END) AS unique_order_id_rows,
    SUM(CASE WHEN rn > 1 THEN 1 ELSE 0 END) AS duplicate_rows_removed,
    SUM(CASE WHEN rn > 1 AND status = 'DELIVERED' THEN 1 ELSE 0 END) AS dup_delivered_removed,
    SUM(CASE WHEN rn > 1 AND status = 'REFUNDED' THEN 1 ELSE 0 END) AS dup_refunded_removed,
    SUM(CASE WHEN rn > 1 AND status = 'CANCELLED' THEN 1 ELSE 0 END) AS dup_cancelled_removed,
    SUM(CASE WHEN rn > 1 AND is_test = 1 THEN 1 ELSE 0 END) AS dup_test_removed
FROM dup_flagged;

-- Q11: How many raw rows have timestamps stamped in UTC?
-- @name: Q11_utc_raw_rows
SELECT
    COUNT(*) AS total_raw_rows,
    SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS legacy_pos_rows,
    SUM(CASE WHEN created_at_raw LIKE '%Z' THEN 1 ELSE 0 END) AS z_suffix_rows,
    SUM(is_utc_source) AS utc_raw_rows,
    ROUND(100.0 * SUM(is_utc_source) / COUNT(*), 2) AS utc_share_pct
FROM stg_orders_normalized;

-- Q12: Experiment: night orders per assigned user in free_delivery and control since launch, and % lift
-- @name: Q12_experiment_night_orders_per_user
WITH group_users AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users
    FROM raw_experiment
    GROUP BY experiment_group
),
group_night AS (
    SELECT
        experiment_group,
        COUNT(*) AS night_orders,
        COUNT(DISTINCT customer_id) AS night_converters
    FROM fact_orders_clean
    WHERE is_post_launch = 1
      AND day_part = 'Night'
    GROUP BY experiment_group
),
joined AS (
    SELECT
        u.experiment_group,
        u.assigned_users,
        COALESCE(n.night_orders, 0) AS night_orders,
        COALESCE(n.night_converters, 0) AS night_converters,
        1.0 * COALESCE(n.night_orders, 0) / u.assigned_users AS night_orders_per_user
    FROM group_users u
    LEFT JOIN group_night n ON u.experiment_group = n.experiment_group
)
SELECT
    j.experiment_group,
    j.assigned_users,
    j.night_orders,
    j.night_converters,
    ROUND(100.0 * j.night_converters / j.assigned_users, 4) AS conversion_pct,
    ROUND(j.night_orders_per_user, 6) AS night_orders_per_user,
    ROUND(
        100.0 * (j.night_orders_per_user - (SELECT night_orders_per_user FROM joined WHERE experiment_group = 'control'))
        / (SELECT night_orders_per_user FROM joined WHERE experiment_group = 'control'),
        4
    ) AS pct_lift_vs_control
FROM joined j
ORDER BY j.experiment_group DESC;
