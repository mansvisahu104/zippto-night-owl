# Zippto Night Owl — Walkthrough Prep Notes

The brief states the walkthrough will ask about:
1. **A cleaning decision**
2. **How you computed margin**
3. **Whether the experiment result could be wrong**

Here are concise, exact answers backed by our pipeline and SQL queries.

---

## 1. Cleaning Decision (Pick Either — Both Are Strong!)

### Option A: Deduplicating on `order_id` *After* Normalization (Not Raw `drop_duplicates()`)
- **What we found:** `orders.csv` has **340,249** raw rows and **336,547** unique `order_id`s (**3,702** duplicate rows: 3,477 DELIVERED, 123 REFUNDED, 102 CANCELLED; 17 test orders).
- **Why naive cleaning fails:** Raw exact-row `df.drop_duplicates()` only catches **1,133** rows and leaves **2,569 disguised duplicates** in the dataset:
  - 1,022 pairs differ only in raw `city` spelling (e.g., `Mumbai` vs `mumbai`, `Bombay` vs `Mumbai`).
  - 775 pairs differ only in `source_system` / timestamp timezone (`app` IST vs `legacy_pos` UTC, exactly −05:30).
  - 772 pairs differ in both city spelling and timezone.
- **Proof it was right:** After normalizing 13 raw city spellings → 4 canonical cities and converting `legacy_pos` UTC → IST (`+05:30`), **all 3,702 duplicate pairs are 100% identical across all 14 business columns** (zero conflicts on GMV, discount, fee, customer, store, rider, status, or minutes).
- **Tie-breaker rule in SQL (`sql/01_clean_and_model.sql`):** `ROW_NUMBER() OVER (PARTITION BY order_id ...)` deterministically keeps the native `app` (IST) row and canonical city spelling first.

### Option B: Linking `-R` Refund Rows Back to Their Parent Order's Timestamp
- **What we found:** All **10,005** unique `REFUNDED` rows carry negative GMV (partial/full 20–100%, mean **60.0%**) and have `order_id` ending in `-R`. Every single one matches a valid, non-test `DELIVERED` order (`10,005 / 10,005 = 100%`).
- **The trap:** Every refund row's `created_at` is **exactly +6.0 hours** after the parent order.
  - Because Night = `00:00–03:59 IST`, **all 1,357 night-order refunds** are stamped `06:00–09:59 IST` (they look like *day* refunds if you don't join back!).
  - **1,459 post-launch day-order refunds** (ordered `18:00–21:59 IST`) are stamped `00:00–03:59 IST` (they look like *night* refunds!).
- **Impact:** Using refund timestamps inflates the night GMV refund rate from **2.72% → 3.71%** (+36% overstatement). Joining on `orig_order_id = substr(order_id, 1, length(order_id) - 2)` fixes it cleanly.

---

## 2. How Contribution Margin Was Computed

From `cost_sheet.json` and `cost_rider_by_hour.csv`:

```text
Net Revenue        = 0.22 × (GMV − discount) + delivery_fee
Variable CM        = Net Revenue − rider_cost − packaging_cost
Loaded Night CM    = Variable CM − night_store_cost_allocated
```

- **Inputs:**
  - `gross_margin_on_goods` = **22%**
  - `packaging_cost_per_order` = **₹7.00**
  - `rider_cost_per_order` = **₹58** (`00–03`), **₹42** (`22–23`), **₹34** (`06–21`)
  - `night_store_cost_per_store_per_night_inr` = **₹2,300** across all **16** `night_enabled = True` stores × **56** nights (`2026-09-28` to `2026-11-22`) = **896 store-nights = ₹20,60,800**.
- **Handling zero-order store-nights:** `fact_store_nights` in `sql/01_clean_and_model.sql` uses a recursive date spine (`CROSS JOIN` of 16 night-enabled stores × 56 post-launch dates, `LEFT JOIN` to order counts). In Q6 & Q7 we subtract the **total** store-night cost numerator directly so even zero-order store-nights would be included. In practice, all 896 store-nights had ≥10 orders (0 empty nights; mean 32.75 orders/store-night).
- **Results (post-launch W9–W16):**
  - **Day:** Net Rev ₹138.99 − Rider ₹34.81 − Pkg ₹7.00 = **+₹97.17/order** (total +₹1.40 Cr).
  - **Night:** Net Rev ₹113.71 − Rider ₹58.00 − Pkg ₹7.00 = **+₹48.71 variable CM/order** − Store ₹70.23 = **−₹21.52/order loaded** (total **−₹6,31,513.43**).
- **Sensitivity checked (refund-adjusted CM):** Deducting the 22% gross margin lost on refunded GMV moves Night from **−₹21.52 → −₹24.36/order** (−₹7.15L total) and Day from **+₹97.17 → +₹94.88/order**. The business conclusion does not change.
- **Why this insight matters:** Every city has nearly identical **positive variable CM (₹47.68–₹49.65/order)**. Fixed store cost per order drives 100% of the gap: Bengaluru **₹51.16** (44.96 ord/sn, CM **−₹1.77**) vs Hyderabad **₹101.80** (22.59 ord/sn, CM **−₹52.14**).

---

## 3. Could the Experiment Result Be Wrong?

Overall, the headline result — *free delivery lifts volume temporarily (+14.86% avg) but destroys variable margin (−₹12.48/user) and decays to ~0% by W16* — is **robust**, because:
- **SRM check passes:** 21,098 `free_delivery` vs 20,902 `control` (50.23% / 49.77%, χ² = 0.9147, **p = 0.3389**).
- **City balance passes:** χ² = 2.4062, **p = 0.4925**.
- **Pre-launch (W1–W8) behavior is balanced:** orders/user p = 0.8257, GMV/user p = 0.5337, CM/user p = 0.4845, promo orders/user p = 0.5944.
- **Compliance is 100%:** Every post-launch night order paid ₹0 in `free_delivery` and ₹25 in `control`.

**Five legitimate reasons the estimate could still be biased or fail to generalize:**
1. **Novelty effect / time horizon (biggest finding):** The 8-week average **+14.86%** hides a steep decay of **−4.26 pp/week (p = 0.0022)** — from **+36.57% (W9)** to **−0.03% (W16, p = 0.994)**. Even a 4-week test would have looked great; steady-state lift is likely near 0–4%.
2. **Small tenure imbalance:** `signup_tenure_days` differs by **3.0 days** (253.6 vs 256.6, **p = 0.0088**). Practically tiny (1.1%) and unlikely to move results given exact balance on pre-launch orders/GMV/CM, though worth flagging honestly.
3. **Fixed cost allocation artifact:** Comparing loaded CM/order mixes user-level treatment with shared fixed store costs. We therefore judge free delivery on **variable CM/user (−₹12.48, p = 5.5e−48)** rather than loaded CM/order.
4. **SUTVA / spillovers & rider contention:** User-level randomization means treated and control users share the same 16 stores and 240 riders (though night on-time % was identical: **80.36% vs 80.26%**), and household/word-of-mouth spillovers could slightly attenuate differences.
5. **Unmodeled costs & concurrent promos:** `NIGHT15` ran on 18.1% of night orders (balanced: 18.01% vs 18.25%, p = 0.59), and rider cost (₹58/order) excludes minimum shift guarantees or idle rider burn. Also, if ending free delivery creates a permanent backlash/churn greater than Control's baseline, short-term volume could dip below the W16 Control rate.
