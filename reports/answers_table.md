# Zippto Night Owl — M3: The 12 Business Questions & SQL Queries

All answers are computed on **cleaned, delivered orders** (IST timestamps, duplicates & test orders removed, 13 raw city spellings mapped to 4 canonical cities, `-R` refunds linked to parent `order_id`, `cost_sheet.json` and `cost_rider_by_hour.csv` applied). Night = `00:00–03:59 IST`. Since launch = `≥ 2026-09-28 00:00:00 IST` (Weeks 9–16).

| # | Business Question | Answer | SQL Query |
|---|---|---|---|
| 1 | Delivered orders after cleaning (all 16 weeks) | **316,981** | `Q01_delivered_orders` |
| 2 | Net GMV (GMV − refunds) by city since launch, ranked | #1 **Bengaluru** ₹32,123,771.74 · #2 **Mumbai** ₹29,164,027.49 · #3 **Gurugram** ₹17,017,372.66 · #4 **Hyderabad** ₹16,815,852.52 | `Q02_net_gmv_by_city` |
| 3 | Share of orders since launch that are night orders (%) | **16.89%** (29,343 of 173,726) | `Q03_night_order_share` |
| 4 | Average order value (GMV) since launch | Night **₹475.08** · Day **₹575.30** (−₹100.22 / −17.4%) | `Q04_aov_night_vs_day` |
| 5 | On-time % (delivered ≤ promised min) since launch | Night **80.31%** (15-min SLA) · Day **66.58%** (10-min SLA) | `Q05_ontime_pct` |
| 6 | Contribution margin per order since launch (incl. all 896 store-nights) | Night **−₹21.52** (refund-adj −₹24.36; var +₹48.71) · Day **+₹97.17** (refund-adj +₹94.88) | `Q06_contribution_margin` |
| 7 | City with most negative CM per night order | **Hyderabad** (**−₹52.14**/order; refund-adj −₹54.67) — Gurugram close second at −₹50.65 | `Q07_city_night_margin` |
| 8 | Night repeat rate (≥2 night orders among night users since launch) | **85.72%** (7,687 of 8,968 night customers; avg 3.27 orders) | `Q08_night_repeat_rate` |
| 9 | Refund rate (refunded GMV as % of GMV) since launch | Night **2.72%** (₹3,78,998 / ₹1,39,40,154) · Day **1.81%** (₹15,03,783 / ₹8,30,63,651) | `Q09_refund_rate` |
| 10 | Duplicate order rows removed | **3,702** (3,477 DELIVERED, 123 REFUNDED, 102 CANCELLED; 17 test; raw exact `drop_duplicates()` catches only 1,133) | `Q10_duplicates_removed` |
| 11 | Raw rows with timestamps stamped in UTC | **102,224** (30.04% of 340,249 raw rows; `source_system='legacy_pos'` and `Z` suffix) | `Q11_utc_raw_rows` |
| 12 | Experiment: night orders/assigned user & % lift | Free delivery **0.746706** (15,754 / 21,098) · Control **0.650129** (13,589 / 20,902) · Lift **+14.86%** (95% CI [9.99%, 19.72%], p=1.66e-10) | `Q12_experiment_night_orders_per_user` |

## SQL Queries (Executable via SQLite / `src/run_pipeline.py`)

### Q1: Delivered orders after cleaning (all 16 weeks)
```sql
SELECT
    COUNT(*) AS delivered_orders_all_16w
FROM fact_orders_clean;
```

### Q2: Net GMV (GMV − refunds) by city since launch, ranked
```sql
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
```

### Q3: Share of orders since launch that are night orders (%)
```sql
SELECT
    COUNT(*) AS total_post_launch_orders,
    SUM(CASE WHEN day_part = 'Night' THEN 1 ELSE 0 END) AS night_orders,
    SUM(CASE WHEN day_part = 'Day' THEN 1 ELSE 0 END) AS day_orders,
    ROUND(100.0 * SUM(CASE WHEN day_part = 'Night' THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_order_share_pct
FROM fact_orders_clean
WHERE is_post_launch = 1;
```

### Q4: Average order value (GMV) since launch
```sql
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
```

### Q5: On-time % (delivered ≤ promised min) since launch
```sql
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
```

### Q6: Contribution margin per order since launch (incl. all 896 store-nights)
```sql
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
```

### Q7: City with most negative CM per night order
```sql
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
```

### Q8: Night repeat rate (≥2 night orders among night users since launch)
```sql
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
```

### Q9: Refund rate (refunded GMV as % of GMV) since launch
```sql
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
```

### Q10: Duplicate order rows removed
```sql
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
```

### Q11: Raw rows with timestamps stamped in UTC
```sql
SELECT
    COUNT(*) AS total_raw_rows,
    SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS legacy_pos_rows,
    SUM(CASE WHEN created_at_raw LIKE '%Z' THEN 1 ELSE 0 END) AS z_suffix_rows,
    SUM(is_utc_source) AS utc_raw_rows,
    ROUND(100.0 * SUM(is_utc_source) / COUNT(*), 2) AS utc_share_pct
FROM stg_orders_normalized;
```

### Q12: Experiment: night orders/assigned user & % lift
```sql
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
```
