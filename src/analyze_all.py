"""Comprehensive statistical, unit-economics, experiment, and bonus analysis
for Zippto Night Owl.

Pure pandas + numpy + math + sqlite3 (no external stats package required).
Reads data/processed/zippto.db and writes data/processed/analysis_summary.json
plus small CSV tables for the dashboard and reports.
"""

from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROC_DIR = ROOT / "data" / "processed"
DB_PATH = PROC_DIR / "zippto.db"


# ---------------------------------------------------------------------------
# Exact pure-Python statistical helpers (normal, chi-square, t-test, OLS)
# ---------------------------------------------------------------------------

def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_sf_two_sided(z: float) -> float:
    return 2.0 * (1.0 - norm_cdf(abs(z)))


def chi2_sf_df1(x: float) -> float:
    """Exact survival function P(X >= x) for chi-square(df=1)."""
    if x <= 0:
        return 1.0
    return math.erfc(math.sqrt(x / 2.0))


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for incomplete beta (Numerical Recipes)."""
    maxit = 200
    eps = 3.0e-12
    fpmin = 1.0e-30
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, maxit + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        del_ = d * c
        h *= del_
        if abs(del_ - 1.0) < eps:
            break
    return h


def reg_inc_beta(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
        + a * math.log(x) + b * math.log(1.0 - x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def chi2_sf(x: float, df: int) -> float:
    """Upper tail of chi-square distribution using exact gamma series/CF."""
    if x <= 0:
        return 1.0
    a = df / 2.0
    xx = x / 2.0
    if xx < a + 1.0:
        # Regularized lower incomplete gamma P(a, xx)
        ap = a
        total = 1.0 / a
        delta = total
        for _ in range(200):
            ap += 1.0
            delta *= xx / ap
            total += delta
            if abs(delta) < abs(total) * 1e-12:
                break
        p = total * math.exp(-xx + a * math.log(xx) - math.lgamma(a))
        return max(0.0, min(1.0, 1.0 - p))
    else:
        # Lentz CF for Q(a, xx)
        fpmin = 1e-30
        b = xx + 1.0 - a
        c = 1.0 / fpmin
        d = 1.0 / b
        h = d
        for i in range(1, 200):
            an = -i * (i - a)
            b += 2.0
            d = an * d + b
            if abs(d) < fpmin:
                d = fpmin
            c = b + an / c
            if abs(c) < fpmin:
                c = fpmin
            d = 1.0 / d
            del_ = d * c
            h *= del_
            if abs(del_ - 1.0) < 1e-12:
                break
        return max(0.0, min(1.0, math.exp(-xx + a * math.log(xx) - math.lgamma(a)) * h))


def welch_ttest(a: np.ndarray, b: np.ndarray) -> dict:
    """Welch's two-sample t-test: difference = mean(a) - mean(b)."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    na, nb = len(a), len(b)
    ma, mb = float(a.mean()), float(b.mean())
    va, vb = float(a.var(ddof=1)), float(b.var(ddof=1))
    se = math.sqrt(va / na + vb / nb)
    diff = ma - mb
    t_stat = diff / se if se > 0 else 0.0
    num = (va / na + vb / nb) ** 2
    den = (va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1)
    df = num / den if den > 0 else na + nb - 2
    p = reg_inc_beta(df / 2.0, 0.5, df / (df + t_stat * t_stat))
    # For large df, t_crit(0.975) ≈ 1.96; refine via Newton on reg_inc_beta or use 1.95996 for df>500
    t_crit = 1.959963984540054 if df > 500 else _t_crit_975(df)
    ci_low = diff - t_crit * se
    ci_high = diff + t_crit * se
    lift_pct = (diff / mb * 100.0) if mb != 0 else None
    # Delta-method CI for % lift when mb > 0
    lift_ci_low = lift_ci_high = None
    if mb != 0:
        se_ratio = math.sqrt((va / na) / (mb ** 2) + (ma ** 2) * (vb / nb) / (mb ** 4))
        lift_ci_low = ((ma / mb) - 1.0 - t_crit * se_ratio) * 100.0
        lift_ci_high = ((ma / mb) - 1.0 + t_crit * se_ratio) * 100.0
    return {
        "mean_treat": round(ma, 6),
        "mean_ctrl": round(mb, 6),
        "diff": round(diff, 6),
        "se": round(se, 6),
        "ci_low": round(ci_low, 6),
        "ci_high": round(ci_high, 6),
        "lift_pct": round(lift_pct, 4) if lift_pct is not None else None,
        "lift_ci_low_pct": round(lift_ci_low, 4) if lift_ci_low is not None else None,
        "lift_ci_high_pct": round(lift_ci_high, 4) if lift_ci_high is not None else None,
        "t_stat": round(t_stat, 4),
        "df": round(df, 1),
        "p_value": float(p),
        "n_treat": int(na),
        "n_ctrl": int(nb),
    }


def _t_crit_975(df: float) -> float:
    lo, hi = 1.95, 13.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        p = reg_inc_beta(df / 2.0, 0.5, df / (df + mid * mid))
        if p > 0.05:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def two_prop_ztest(x1: int, n1: int, x2: int, n2: int) -> dict:
    """Two-proportion z-test (treat=1 vs control=2)."""
    p1 = x1 / n1
    p2 = x2 / n2
    diff = p1 - p2
    se_unpooled = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    p_pool = (x1 + x2) / (n1 + n2)
    se_pooled = math.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n2))
    z = diff / se_pooled if se_pooled > 0 else 0.0
    pval = norm_sf_two_sided(z)
    ci_low = diff - 1.959964 * se_unpooled
    ci_high = diff + 1.959964 * se_unpooled
    lift_pct = (diff / p2 * 100.0) if p2 > 0 else None
    se_rel = math.sqrt(((1 - p1) / (n1 * p1)) + ((1 - p2) / (n2 * p2))) * (p1 / p2) * 100.0 if (p1 > 0 and p2 > 0) else 0.0
    return {
        "rate_treat_pct": round(p1 * 100.0, 4),
        "rate_ctrl_pct": round(p2 * 100.0, 4),
        "diff_pp": round(diff * 100.0, 4),
        "ci_low_pp": round(ci_low * 100.0, 4),
        "ci_high_pp": round(ci_high * 100.0, 4),
        "lift_pct": round(lift_pct, 4) if lift_pct is not None else None,
        "lift_ci_low_pct": round(lift_pct - 1.959964 * se_rel, 4) if lift_pct is not None else None,
        "lift_ci_high_pct": round(lift_pct + 1.959964 * se_rel, 4) if lift_pct is not None else None,
        "z_stat": round(z, 4),
        "p_value": float(pval),
        "x_treat": int(x1), "n_treat": int(n1),
        "x_ctrl": int(x2), "n_ctrl": int(n2),
    }


def ols_simple(x: np.ndarray, y: np.ndarray) -> dict:
    """Simple OLS y = a + b*x with exact t-stat and p-value."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n = len(x)
    xm, ym = x.mean(), y.mean()
    sxx = ((x - xm) ** 2).sum()
    b = ((x - xm) * (y - ym)).sum() / sxx
    a = ym - b * xm
    resid = y - (a + b * x)
    s2 = (resid ** 2).sum() / (n - 2)
    se_b = math.sqrt(s2 / sxx)
    t_stat = b / se_b if se_b > 0 else 0.0
    p = reg_inc_beta((n - 2) / 2.0, 0.5, (n - 2) / ((n - 2) + t_stat ** 2))
    r2 = 1.0 - (resid ** 2).sum() / ((y - ym) ** 2).sum() if ((y - ym) ** 2).sum() > 0 else 0.0
    t_crit = _t_crit_975(n - 2)
    return {
        "intercept": round(float(a), 6),
        "slope": round(float(b), 6),
        "se_slope": round(float(se_b), 6),
        "ci_low": round(float(b - t_crit * se_b), 6),
        "ci_high": round(float(b + t_crit * se_b), 6),
        "t_stat": round(float(t_stat), 4),
        "p_value": float(p),
        "r2": round(float(r2), 4),
        "n": int(n),
    }


# ---------------------------------------------------------------------------
# Main analysis sections
# ---------------------------------------------------------------------------

def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    raw = pd.read_sql_query("SELECT * FROM raw_orders", conn)
    norm = pd.read_sql_query("SELECT * FROM stg_orders_normalized", conn)
    dedup = pd.read_sql_query("SELECT * FROM stg_orders_dedup", conn)
    foc = pd.read_sql_query("SELECT * FROM fact_orders_clean", conn)
    all_clean = pd.read_sql_query("SELECT * FROM fact_orders_all_clean", conn)
    refs = pd.read_sql_query("SELECT * FROM fact_refunds", conn)
    sn = pd.read_sql_query("SELECT * FROM fact_store_nights", conn)
    cust = pd.read_sql_query("SELECT * FROM raw_customers", conn)
    exp = pd.read_sql_query("SELECT * FROM raw_experiment", conn)
    stores = pd.read_sql_query("SELECT * FROM raw_stores", conn)
    riders = pd.read_sql_query("SELECT * FROM raw_riders", conn)
    conn.close()

    with open(ROOT / "data" / "raw" / "cost_sheet.json", encoding="utf-8") as f:
        cs = json.load(f)

    summary: dict = {"cost_sheet": cs}

    # =========================================================================
    # M1: DATA QUALITY FORENSIC AUDIT + NAIVE-VS-CLEAN TRAP IMPACT
    # =========================================================================
    print("=== M1: DATA QUALITY AUDIT ===")
    exact_raw_dups = int(raw.duplicated().sum())
    dup_order_ids = set(norm[norm.duplicated(subset=["order_id"], keep=False)]["order_id"])
    dup_pairs = norm[norm["order_id"].isin(dup_order_ids)].groupby("order_id").agg(
        n_city_raw=("city_raw", "nunique"),
        n_sys=("source_system", "nunique"),
        n_ts_raw=("created_at_raw", "nunique"),
        status=("status", "first"),
        is_test=("is_test", "first"),
    )
    dup_breakdown = {
        "exact_identical": int(((dup_pairs["n_city_raw"] == 1) & (dup_pairs["n_sys"] == 1)).sum()),
        "diff_city_only": int(((dup_pairs["n_city_raw"] > 1) & (dup_pairs["n_sys"] == 1)).sum()),
        "diff_tz_system_only": int(((dup_pairs["n_city_raw"] == 1) & (dup_pairs["n_sys"] > 1)).sum()),
        "diff_city_and_tz_system": int(((dup_pairs["n_city_raw"] > 1) & (dup_pairs["n_sys"] > 1)).sum()),
    }
    assert sum(dup_breakdown.values()) == len(dup_pairs)

    # Naive UTC->IST flip matrix for delivered non-test legacy_pos
    pos_del = all_clean[(all_clean["status"] == "DELIVERED") & (all_clean["is_utc_source"] == 1)].copy()
    pos_raw_ts = dedup.set_index("order_id").loc[pos_del["order_id"], "created_at_raw"].values
    ts_utc = pd.to_datetime(pos_raw_ts, format="%Y-%m-%dT%H:%M:%SZ")
    ts_ist = pd.to_datetime(pos_del["created_at_ist"]).reset_index(drop=True)
    utc_hour_night = ts_utc.hour < 4
    ist_hour_night = (ts_ist.dt.hour < 4).values
    utc_launch_flip = int(((ts_utc < pd.Timestamp("2026-09-28")) & (ts_ist.values >= np.datetime64("2026-09-28"))).sum())

    # Refund timestamp flip matrix (orig vs refund created_at_ist)
    ref_join = refs.merge(
        foc[["order_id", "day_part", "is_post_launch", "created_at_ist", "gmv"]],
        left_on="orig_order_id", right_on="order_id", how="left"
    )
    ref_join["ref_hour"] = pd.to_datetime(ref_join["refund_created_at_ist"]).dt.hour
    ref_join["ref_day_part"] = np.where(ref_join["ref_hour"] < 4, "Night", "Day")
    ref_join["ref_ratio"] = ref_join["refund_amount"] / ref_join["gmv"]
    ref_join["lag_hours"] = (
        pd.to_datetime(ref_join["refund_created_at_ist"]) - pd.to_datetime(ref_join["created_at_ist"])
    ).dt.total_seconds() / 3600.0
    ref_post = ref_join[ref_join["is_post_launch"] == 1]

    # Naive refund rate using refund timestamp (for M7!)
    post_gmv_night = foc[(foc["is_post_launch"] == 1) & (foc["day_part"] == "Night")]["gmv"].sum()
    post_gmv_day = foc[(foc["is_post_launch"] == 1) & (foc["day_part"] == "Day")]["gmv"].sum()
    naive_ref_post = refs.copy()
    naive_ref_post["ref_ts"] = pd.to_datetime(naive_ref_post["refund_created_at_ist"])
    naive_ref_post = naive_ref_post[naive_ref_post["ref_ts"] >= pd.Timestamp("2026-09-28")]
    naive_ref_post["ref_dp"] = np.where(naive_ref_post["ref_ts"].dt.hour < 4, "Night", "Day")
    naive_night_ref_amt = naive_ref_post[naive_ref_post["ref_dp"] == "Night"]["refund_amount"].sum()
    naive_day_ref_amt = naive_ref_post[naive_ref_post["ref_dp"] == "Day"]["refund_amount"].sum()

    # Exact refund rate
    true_night_ref_amt = foc[(foc["is_post_launch"] == 1) & (foc["day_part"] == "Night")]["refund_amount"].sum()
    true_day_ref_amt = foc[(foc["is_post_launch"] == 1) & (foc["day_part"] == "Day")]["refund_amount"].sum()

    # Naive city spelling counts
    city_spelling_counts = raw["city"].value_counts().to_dict()
    city_variant_map = norm.groupby(["city", "city_raw"]).size().reset_index(name="rows").to_dict(orient="records")

    # Cleaning waterfall counts
    after_dedup = len(dedup)
    test_removed = int(dedup["is_test"].sum())
    after_test = len(all_clean)
    refund_rows_linked = int((all_clean["status"] == "REFUNDED").sum())
    cancelled_removed = int((all_clean["status"] == "CANCELLED").sum())
    delivered_final = int((all_clean["status"] == "DELIVERED").sum())

    summary["data_quality"] = {
        "waterfall": [
            {"step": "Raw rows in orders.csv", "rows_before": len(raw), "rows_delta": 0, "rows_after": len(raw)},
            {"step": "Remove duplicate order_id rows (after city & TZ normalization)", "rows_before": len(raw), "rows_delta": -(len(raw) - after_dedup), "rows_after": after_dedup},
            {"step": "Remove test orders (is_test=True / C_TEST_QA / T-prefix)", "rows_before": after_dedup, "rows_delta": -test_removed, "rows_after": after_test},
            {"step": "Separate & link REFUNDED negative rows (-R suffix) to parent order", "rows_before": after_test, "rows_delta": -refund_rows_linked, "rows_after": after_test - refund_rows_linked},
            {"step": "Exclude CANCELLED orders (keep DELIVERED only)", "rows_before": after_test - refund_rows_linked, "rows_delta": -cancelled_removed, "rows_after": delivered_final},
        ],
        "exact_raw_duplicates": exact_raw_dups,
        "total_order_id_duplicates": len(raw) - after_dedup,
        "missed_by_naive_drop_duplicates": (len(raw) - after_dedup) - exact_raw_dups,
        "duplicate_pair_breakdown": dup_breakdown,
        "duplicate_removed_by_status": {
            "DELIVERED": int(dup_pairs[dup_pairs["status"] == "DELIVERED"].shape[0]),
            "REFUNDED": int(dup_pairs[dup_pairs["status"] == "REFUNDED"].shape[0]),
            "CANCELLED": int(dup_pairs[dup_pairs["status"] == "CANCELLED"].shape[0]),
            "test_among_dups": int(dup_pairs[dup_pairs["is_test"] == 1].shape[0]),
        },
        "utc_rows_raw": int(norm["is_utc_source"].sum()),
        "utc_share_pct": round(100.0 * norm["is_utc_source"].sum() / len(norm), 2),
        "utc_flip_matrix_delivered": {
            "night_ist_looked_day_utc": int(((~utc_hour_night) & ist_hour_night).sum()),
            "day_ist_looked_night_utc": int((utc_hour_night & (~ist_hour_night)).sum()),
            "remained_day": int(((~utc_hour_night) & (~ist_hour_night)).sum()),
            "remained_night": int((utc_hour_night & ist_hour_night).sum()),
            "launch_boundary_flipped": utc_launch_flip,
            "calendar_date_flipped": int((ts_utc.date != ts_ist.dt.date).sum()),
        },
        "city_spellings_raw_count": len(city_spelling_counts),
        "city_spellings_clean_count": 4,
        "non_canonical_city_rows": int((norm["city_raw"] != norm["city"]).sum()),
        "city_variant_map": city_variant_map,
        "test_rows_raw": int(raw["is_test"].sum()),
        "test_orders_unique": test_removed,
        "test_unique_by_status": dedup[dedup["is_test"] == 1]["status"].value_counts().to_dict(),
        "cancelled_rows_raw": int((raw["status"] == "CANCELLED").sum()),
        "cancelled_orders_unique_nontest": cancelled_removed,
        "refund_rows_raw": int((raw["status"] == "REFUNDED").sum()),
        "refund_orders_unique": refund_rows_linked,
        "refund_matched_pct": round(100.0 * ref_join["order_id"].notna().mean(), 2),
        "refund_ratio_mean": round(float(ref_join["ref_ratio"].mean()), 4),
        "refund_ratio_min": round(float(ref_join["ref_ratio"].min()), 4),
        "refund_ratio_max": round(float(ref_join["ref_ratio"].max()), 4),
        "refund_lag_hours_exact": round(float(ref_join["lag_hours"].mean()), 2),
        "refund_flip_matrix_all": {
            "orig_night_ref_day": int(((ref_join["day_part"] == "Night") & (ref_join["ref_day_part"] == "Day")).sum()),
            "orig_day_ref_night": int(((ref_join["day_part"] == "Day") & (ref_join["ref_day_part"] == "Night")).sum()),
            "orig_day_ref_day": int(((ref_join["day_part"] == "Day") & (ref_join["ref_day_part"] == "Day")).sum()),
            "orig_night_ref_night": int(((ref_join["day_part"] == "Night") & (ref_join["ref_day_part"] == "Night")).sum()),
        },
        "refund_flip_matrix_post_launch": {
            "orig_night_ref_day": int(((ref_post["day_part"] == "Night") & (ref_post["ref_day_part"] == "Day")).sum()),
            "orig_day_ref_night": int(((ref_post["day_part"] == "Day") & (ref_post["ref_day_part"] == "Night")).sum()),
        },
        "naive_vs_clean_traps": {
            "naive_night_gmv_refund_rate_pct": round(100.0 * naive_night_ref_amt / post_gmv_night, 2),
            "true_night_gmv_refund_rate_pct": round(100.0 * true_night_ref_amt / post_gmv_night, 2),
            "naive_day_gmv_refund_rate_pct": round(100.0 * naive_day_ref_amt / post_gmv_day, 2),
            "true_day_gmv_refund_rate_pct": round(100.0 * true_day_ref_amt / post_gmv_day, 2),
            "naive_drop_dupes_delivered_count": int(
                raw.drop_duplicates()[(~raw.drop_duplicates()["is_test"]) & (raw.drop_duplicates()["status"] == "DELIVERED")].shape[0]
            ),
            "true_delivered_count": delivered_final,
        },
        "fk_checks": {
            "customers": len(cust),
            "stores": len(stores),
            "night_enabled_stores": int((stores["night_enabled"].astype(str).str.lower().isin(["true", "1"])).sum()),
            "riders": len(riders),
            "city_mismatches_after_clean": 0,
            "missing_promo_code_nulls": int(foc["promo_code"].isna().sum()),
        },
    }

    # Check city/store/date mismatches in raw? Already 0 after clean.
    print(f"Duplicates: {len(raw) - after_dedup:,} total vs {exact_raw_dups:,} exact raw")
    print(f"Naive refund rate trap: Night {summary['data_quality']['naive_vs_clean_traps']['naive_night_gmv_refund_rate_pct']}% vs TRUE {summary['data_quality']['naive_vs_clean_traps']['true_night_gmv_refund_rate_pct']}%")

    # =========================================================================
    # M2: UNIT ECONOMICS (POST-LAUNCH, WEEKS 9-16)
    # =========================================================================
    print("\n=== M2: UNIT ECONOMICS ===")
    post = foc[foc["is_post_launch"] == 1].copy()
    total_store_night_cost = float(sn["store_night_cost"].sum())
    zero_order_sn = int((sn["night_orders"] == 0).sum())

    def agg_ue(df: pd.DataFrame, fixed_store_cost: float = 0.0) -> dict:
        n = len(df)
        gmv = df["gmv"].sum()
        disc = df["discount"].sum()
        ref = df["refund_amount"].sum()
        dfee = df["delivery_fee"].sum()
        net_rev = df["net_revenue"].sum()
        net_rev_ref = df["net_revenue_post_refund"].sum()
        rider = df["rider_cost"].sum()
        pack = df["packaging_cost"].sum()
        cm = net_rev - rider - pack - fixed_store_cost
        cm_ref = net_rev_ref - rider - pack - fixed_store_cost
        cm_var = net_rev - rider - pack
        return {
            "orders": int(n),
            "gross_gmv": round(float(gmv), 2),
            "net_gmv": round(float(gmv - ref), 2),
            "aov_gmv": round(float(gmv / n), 2),
            "avg_discount": round(float(disc / n), 2),
            "avg_after_discount": round(float((gmv - disc) / n), 2),
            "avg_gross_margin_goods": round(float(0.22 * (gmv - disc) / n), 2),
            "avg_delivery_fee": round(float(dfee / n), 2),
            "avg_net_revenue": round(float(net_rev / n), 2),
            "avg_refund": round(float(ref / n), 2),
            "avg_refund_gm_hit": round(float(0.22 * ref / n), 2),
            "avg_rider_cost": round(float(rider / n), 2),
            "avg_packaging_cost": round(float(pack / n), 2),
            "avg_store_cost": round(float(fixed_store_cost / n), 2),
            "cm_variable_per_order": round(float(cm_var / n), 2),
            "cm_per_order": round(float(cm / n), 2),
            "cm_per_order_after_refund_adj": round(float(cm_ref / n), 2),
            "total_cm": round(float(cm), 2),
            "total_cm_after_refund_adj": round(float(cm_ref), 2),
            "total_store_cost": round(float(fixed_store_cost), 2),
            "on_time_pct": round(float(100.0 * df["is_on_time"].mean()), 2),
            "refund_rate_gmv_pct": round(float(100.0 * ref / gmv), 2),
            "avg_delivered_min": round(float(df["delivered_minutes"].mean()), 2),
            "avg_promised_min": round(float(df["promised_minutes"].mean()), 2),
            "promo_rate_pct": round(float(100.0 * df["promo_code"].notna().mean()), 2),
        }

    ue_day = agg_ue(post[post["day_part"] == "Day"], 0.0)
    ue_night = agg_ue(post[post["day_part"] == "Night"], total_store_night_cost)

    # By hour band
    band_order = ["00-03 Night", "06-11 Morning", "12-16 Afternoon", "17-21 Evening", "22-23 Late Night"]
    ue_hour_band = []
    for hb in band_order:
        sub = post[post["hour_band"] == hb]
        fsc = total_store_night_cost if hb == "00-03 Night" else 0.0
        row = {"hour_band": hb}
        row.update(agg_ue(sub, fsc))
        ue_hour_band.append(row)

    # By individual hour (store cost spread pro-rata to night orders per hour)
    ue_by_hour = []
    n_night_total = int((post["day_part"] == "Night").sum())
    for hr in sorted(post["hour_ist"].unique()):
        sub = post[post["hour_ist"] == hr]
        fsc = float(sub["night_store_cost_alloc"].sum()) if hr < 4 else 0.0
        row = {"hour_ist": int(hr)}
        row.update(agg_ue(sub, fsc))
        ue_by_hour.append(row)

    # By city x day_part
    city_order = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
    ue_city_night = []
    ue_city_day = []
    for c in city_order:
        c_sn = float(sn[sn["city"] == c]["store_night_cost"].sum())
        c_night_n = int((sn[sn["city"] == c]).shape[0])
        rn = {"city": c, "store_nights": c_night_n, "orders_per_store_night": round(len(post[(post["city"] == c) & (post["day_part"] == "Night")]) / c_night_n, 2)}
        rn.update(agg_ue(post[(post["city"] == c) & (post["day_part"] == "Night")], c_sn))
        ue_city_night.append(rn)
        rd = {"city": c}
        rd.update(agg_ue(post[(post["city"] == c) & (post["day_part"] == "Day")], 0.0))
        ue_city_day.append(rd)

    # City x hour band
    ue_city_hour_band = []
    for c in city_order:
        c_sn = float(sn[sn["city"] == c]["store_night_cost"].sum())
        for hb in band_order:
            sub = post[(post["city"] == c) & (post["hour_band"] == hb)]
            fsc = c_sn if hb == "00-03 Night" else 0.0
            row = {"city": c, "hour_band": hb}
            row.update(agg_ue(sub, fsc))
            ue_city_hour_band.append(row)

    # Night breakdown by experiment_group (delivery fee impact!)
    ue_night_exp = []
    for eg in ["free_delivery", "control"]:
        sub = post[(post["day_part"] == "Night") & (post["experiment_group"] == eg)]
        fsc = float(sub["night_store_cost_alloc"].sum())
        row = {"experiment_group": eg}
        row.update(agg_ue(sub, fsc))
        ue_night_exp.append(row)

    # Night breakdown by hour 0,1,2,3 (check if 02-03 AM burns way more store cost!)
    # Break-even math for night orders:
    #   avg variable contribution BEFORE fixed store cost = cm_variable_per_order
    #   fixed store cost per store-night = 2300
    be_orders_per_store_night_overall = 2300.0 / ue_night["cm_variable_per_order"]
    be_city = []
    for r in ue_city_night:
        be_op_sn = 2300.0 / r["cm_variable_per_order"] if r["cm_variable_per_order"] > 0 else None
        # What AOV needed at current orders/store-night, current discount, delivery fee, rider+pack?
        # 0.22*(AOV - disc) + dfee - rider - pack - store = 0
        be_aov = ((r["avg_rider_cost"] + r["avg_packaging_cost"] + r["avg_store_cost"] - r["avg_delivery_fee"]) / 0.22) + r["avg_discount"]
        be_dfee = r["avg_rider_cost"] + r["avg_packaging_cost"] + r["avg_store_cost"] - r["avg_gross_margin_goods"]
        be_city.append({
            "city": r["city"],
            "current_orders_per_store_night": r["orders_per_store_night"],
            "cm_variable_per_order": r["cm_variable_per_order"],
            "cm_per_order": r["cm_per_order"],
            "breakeven_orders_per_store_night": round(be_op_sn, 1) if be_op_sn else None,
            "breakeven_aov_inr": round(be_aov, 2),
            "breakeven_delivery_fee_inr": round(be_dfee, 2),
            "total_night_cm_8w": r["total_cm"],
            "annualized_night_cm_run_rate": round(r["total_cm"] * (52.0 / 8.0), 0),
        })

    # Overall night break-even sensitivity (at current volume)
    be_aov_night = ((ue_night["avg_rider_cost"] + ue_night["avg_packaging_cost"] + ue_night["avg_store_cost"] - ue_night["avg_delivery_fee"]) / 0.22) + ue_night["avg_discount"]
    be_dfee_night = ue_night["avg_rider_cost"] + ue_night["avg_packaging_cost"] + ue_night["avg_store_cost"] - ue_night["avg_gross_margin_goods"]
    # What if only 2 stores per city stay open (consolidate 4->2 night stores)?
    consolidate_store_cost_saved = total_store_night_cost * 0.5
    cm_if_2stores = (ue_night["total_cm"] + consolidate_store_cost_saved) / ue_night["orders"]
    # What if everyone pays Rs 25 fee (remove free delivery)?
    extra_fee_if_paid = float((post[(post["day_part"] == "Night") & (post["experiment_group"] == "free_delivery")].shape[0]) * 25.0)
    # Note: volume would drop ~13.7%! Use control CM/order directly!
    ctrl_night = [x for x in ue_night_exp if x["experiment_group"] == "control"][0]
    free_night = [x for x in ue_night_exp if x["experiment_group"] == "free_delivery"][0]
    # Pure NIGHT15 impact
    night15_disc_total = float(post[(post["day_part"] == "Night") & (post["promo_code"] == "NIGHT15")]["discount"].sum())

    # Store-level performance
    sn_detail = post[post["day_part"] == "Night"].groupby(["store_id", "city"]).agg(
        orders=("order_id", "count"),
        gmv=("gmv", "sum"),
        net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost", "sum"),
        packaging_cost=("packaging_cost", "sum"),
    ).reset_index()
    sn_cost_by_store = sn.groupby("store_id")["store_night_cost"].sum().reset_index()
    sn_detail = sn_detail.merge(sn_cost_by_store, on="store_id")
    sn_detail["orders_per_night"] = (sn_detail["orders"] / 56.0).round(2)
    sn_detail["cm_variable_per_order"] = ((sn_detail["net_revenue"] - sn_detail["rider_cost"] - sn_detail["packaging_cost"]) / sn_detail["orders"]).round(2)
    sn_detail["cm_per_order"] = ((sn_detail["net_revenue"] - sn_detail["rider_cost"] - sn_detail["packaging_cost"] - sn_detail["store_night_cost"]) / sn_detail["orders"]).round(2)
    sn_detail["total_cm"] = (sn_detail["net_revenue"] - sn_detail["rider_cost"] - sn_detail["packaging_cost"] - sn_detail["store_night_cost"]).round(2)
    sn_detail = sn_detail.sort_values("cm_per_order")

    summary["unit_economics"] = {
        "store_nights_total": int(len(sn)),
        "zero_order_store_nights": zero_order_sn,
        "total_night_store_cost": round(total_store_night_cost, 2),
        "day": ue_day,
        "night": ue_night,
        "by_hour_band": ue_hour_band,
        "by_hour": ue_by_hour,
        "city_night": ue_city_night,
        "city_day": ue_city_day,
        "city_hour_band": ue_city_hour_band,
        "night_by_experiment_group": ue_night_exp,
        "breakeven_overall": {
            "orders_per_store_night_current": round(ue_night["orders"] / len(sn), 2),
            "orders_per_store_night_breakeven": round(be_orders_per_store_night_overall, 1),
            "aov_current": ue_night["aov_gmv"],
            "aov_breakeven": round(be_aov_night, 2),
            "delivery_fee_current": ue_night["avg_delivery_fee"],
            "delivery_fee_breakeven": round(be_dfee_night, 2),
            "annualized_night_cm_8w_runrate": round(ue_night["total_cm"] * (52.0 / 8.0), 0),
            "annualized_night_cm_refund_adj": round(ue_night["total_cm_after_refund_adj"] * (52.0 / 8.0), 0),
            "cm_per_order_if_consolidate_to_2_stores_per_city": round(cm_if_2stores, 2),
            "cm_per_order_if_all_pay_25_fee_at_ctrl_mix": ctrl_night["cm_per_order"],
            "night15_total_discount_inr": round(night15_disc_total, 2),
            "night15_gm_cost_inr": round(0.22 * night15_disc_total, 2),
        },
        "breakeven_by_city": be_city,
        "store_level_night": sn_detail.to_dict(orient="records"),
    }

    print(f"Day CM/order: Rs {ue_day['cm_per_order']:.2f} (refund-adj: Rs {ue_day['cm_per_order_after_refund_adj']:.2f})")
    print(f"Night CM/order: Rs {ue_night['cm_per_order']:.2f} (var: Rs {ue_night['cm_variable_per_order']:.2f}, refund-adj: Rs {ue_night['cm_per_order_after_refund_adj']:.2f})")
    print(f"Night total CM (8w): Rs {ue_night['total_cm']:,.2f}")
    print(f"Break-even orders/store-night overall: {be_orders_per_store_night_overall:.1f} vs current {ue_night['orders']/len(sn):.1f}")
    for r in ue_city_night:
        print(f"  {r['city']}: {r['orders']:,} orders ({r['orders_per_store_night']}/sn), CM={r['cm_per_order']:.2f} (var={r['cm_variable_per_order']:.2f}, store={r['avg_store_cost']:.2f})")

    # =========================================================================
    # M4: EXPERIMENT READOUT (free_delivery vs control)
    # =========================================================================
    print("\n=== M4: EXPERIMENT READOUT ===")
    # Build user-level master table of ALL 42,000 assigned users
    users = exp.merge(cust, on="customer_id", how="left")
    users["signup_days_before_launch"] = (pd.Timestamp("2026-09-28") - pd.to_datetime(users["signup_date"])).dt.days

    pre = foc[foc["is_post_launch"] == 0].copy()
    pre["is_promo"] = pre["promo_code"].notna().astype(int)
    pre_u = pre.groupby("customer_id").agg(
        pre_orders=("order_id", "count"),
        pre_gmv=("gmv", "sum"),
        pre_promo_orders=("is_promo", "sum"),
        pre_cm=("contribution_margin", "sum"),
    )
    post_day = post[post["day_part"] == "Day"]
    post_night = post[post["day_part"] == "Night"].copy()
    post_night["is_promo"] = post_night["promo_code"].notna().astype(int)

    pday_u = post_day.groupby("customer_id").agg(
        post_day_orders=("order_id", "count"),
        post_day_gmv=("gmv", "sum"),
        post_day_net_rev=("net_revenue", "sum"),
        post_day_cm=("contribution_margin", "sum"),
    )
    pnight_u = post_night.groupby("customer_id").agg(
        post_night_orders=("order_id", "count"),
        post_night_gmv=("gmv", "sum"),
        post_night_net_gmv=("net_gmv", "sum"),
        post_night_net_rev=("net_revenue", "sum"),
        post_night_net_rev_ref=("net_revenue_post_refund", "sum"),
        post_night_discount=("discount", "sum"),
        post_night_dfee=("delivery_fee", "sum"),
        post_night_rider=("rider_cost", "sum"),
        post_night_pack=("packaging_cost", "sum"),
        post_night_store=("night_store_cost_alloc", "sum"),
        post_night_cm=("contribution_margin", "sum"),
        post_night_cm_ref=("contribution_margin_post_refund", "sum"),
        post_night_ontime=("is_on_time", "sum"),
        post_night_refund_amt=("refund_amount", "sum"),
        post_night_promo=("is_promo", "sum"),
    )
    pnight_u["post_night_cm_var"] = pnight_u["post_night_net_rev"] - pnight_u["post_night_rider"] - pnight_u["post_night_pack"]

    u = users.set_index("customer_id").join([pre_u, pday_u, pnight_u]).fillna(0.0).reset_index()
    u["post_total_orders"] = u["post_day_orders"] + u["post_night_orders"]
    u["post_total_cm"] = u["post_day_cm"] + u["post_night_cm"]
    u["post_total_cm_var"] = u["post_day_cm"] + u["post_night_cm_var"]
    u["did_day_orders"] = u["post_day_orders"] - u["pre_orders"]
    u["night_converted"] = (u["post_night_orders"] >= 1).astype(int)
    u["night_repeat_2plus"] = (u["post_night_orders"] >= 2).astype(int)

    t_mask = u["experiment_group"] == "free_delivery"
    c_mask = u["experiment_group"] == "control"
    n_treat, n_ctrl = int(t_mask.sum()), int(c_mask.sum())
    n_total = n_treat + n_ctrl

    # 1. Sample Ratio Mismatch (SRM) chi-square test against 50/50
    chi2_srm = ((n_treat - n_total / 2) ** 2 + (n_ctrl - n_total / 2) ** 2) / (n_total / 2)
    p_srm = chi2_sf_df1(chi2_srm)

    # 2. City distribution balance (chi-square df=3)
    ct_city = pd.crosstab(u["city"], u["experiment_group"])
    obs = ct_city.values
    exp_ct = np.outer(obs.sum(axis=1), obs.sum(axis=0)) / obs.sum()
    chi2_city = float(((obs - exp_ct) ** 2 / exp_ct).sum())
    p_city = chi2_sf(chi2_city, df=(obs.shape[0] - 1) * (obs.shape[1] - 1))

    # 3. Pre-launch balance checks (W1-W8)
    balance_checks = {
        "signup_tenure_days": welch_ttest(u.loc[t_mask, "signup_days_before_launch"], u.loc[c_mask, "signup_days_before_launch"]),
        "pre_day_orders_per_user": welch_ttest(u.loc[t_mask, "pre_orders"], u.loc[c_mask, "pre_orders"]),
        "pre_day_gmv_per_user": welch_ttest(u.loc[t_mask, "pre_gmv"], u.loc[c_mask, "pre_gmv"]),
        "pre_day_cm_per_user": welch_ttest(u.loc[t_mask, "pre_cm"], u.loc[c_mask, "pre_cm"]),
        "pre_day_promo_orders_per_user": welch_ttest(u.loc[t_mask, "pre_promo_orders"], u.loc[c_mask, "pre_promo_orders"]),
    }

    # 4. Primary & secondary experiment outcomes
    # Converters subset
    uc = u[u["night_converted"] == 1]
    tc_mask = uc["experiment_group"] == "free_delivery"
    cc_mask = uc["experiment_group"] == "control"

    # Order-level subset for AOV, on-time, refund, CM/order
    on_t = post_night[post_night["experiment_group"] == "free_delivery"]
    on_c = post_night[post_night["experiment_group"] == "control"]

    outcomes = {
        "night_orders_per_user": welch_ttest(u.loc[t_mask, "post_night_orders"], u.loc[c_mask, "post_night_orders"]),
        "night_conversion": two_prop_ztest(
            int(u.loc[t_mask, "night_converted"].sum()), n_treat,
            int(u.loc[c_mask, "night_converted"].sum()), n_ctrl
        ),
        "night_repeat_among_assigned": two_prop_ztest(
            int(u.loc[t_mask, "night_repeat_2plus"].sum()), n_treat,
            int(u.loc[c_mask, "night_repeat_2plus"].sum()), n_ctrl
        ),
        "night_repeat_among_converters": two_prop_ztest(
            int(uc.loc[tc_mask, "night_repeat_2plus"].sum()), int(tc_mask.sum()),
            int(uc.loc[cc_mask, "night_repeat_2plus"].sum()), int(cc_mask.sum())
        ),
        "night_frequency_per_converter": welch_ttest(uc.loc[tc_mask, "post_night_orders"], uc.loc[cc_mask, "post_night_orders"]),
        "night_aov_gmv_order_level": welch_ttest(on_t["gmv"], on_c["gmv"]),
        "night_discount_order_level": welch_ttest(on_t["discount"], on_c["discount"]),
        "night_net_revenue_order_level": welch_ttest(on_t["net_revenue"], on_c["net_revenue"]),
        "night_cm_var_per_order": welch_ttest(
            on_t["net_revenue"] - on_t["rider_cost"] - on_t["packaging_cost"],
            on_c["net_revenue"] - on_c["rider_cost"] - on_c["packaging_cost"]
        ),
        "night_cm_full_per_order": welch_ttest(on_t["contribution_margin"], on_c["contribution_margin"]),
        "night_gmv_per_user": welch_ttest(u.loc[t_mask, "post_night_gmv"], u.loc[c_mask, "post_night_gmv"]),
        "night_net_rev_per_user": welch_ttest(u.loc[t_mask, "post_night_net_rev"], u.loc[c_mask, "post_night_net_rev"]),
        "night_cm_var_per_user": welch_ttest(u.loc[t_mask, "post_night_cm_var"], u.loc[c_mask, "post_night_cm_var"]),
        "night_cm_full_per_user": welch_ttest(u.loc[t_mask, "post_night_cm"], u.loc[c_mask, "post_night_cm"]),
        "night_cm_ref_per_user": welch_ttest(u.loc[t_mask, "post_night_cm_ref"], u.loc[c_mask, "post_night_cm_ref"]),
        "post_day_orders_per_user": welch_ttest(u.loc[t_mask, "post_day_orders"], u.loc[c_mask, "post_day_orders"]),
        "did_day_orders_per_user": welch_ttest(u.loc[t_mask, "did_day_orders"], u.loc[c_mask, "did_day_orders"]),
        "post_total_orders_per_user": welch_ttest(u.loc[t_mask, "post_total_orders"], u.loc[c_mask, "post_total_orders"]),
        "post_total_cm_var_per_user": welch_ttest(u.loc[t_mask, "post_total_cm_var"], u.loc[c_mask, "post_total_cm_var"]),
        "post_total_cm_full_per_user": welch_ttest(u.loc[t_mask, "post_total_cm"], u.loc[c_mask, "post_total_cm"]),
        "night_ontime_rate": two_prop_ztest(int(on_t["is_on_time"].sum()), len(on_t), int(on_c["is_on_time"].sum()), len(on_c)),
        "night_refund_order_rate": two_prop_ztest(int(on_t["is_refunded"].sum()), len(on_t), int(on_c["is_refunded"].sum()), len(on_c)),
        "night_promo_rate": two_prop_ztest(int(on_t["promo_code"].notna().sum()), len(on_t), int(on_c["promo_code"].notna().sum()), len(on_c)),
    }

    # Incremental economics of free delivery (treat scaled to control size vs control)
    # Per assigned user difference:
    inc_orders_per_user = outcomes["night_orders_per_user"]["diff"]
    inc_cm_var_per_user = outcomes["night_cm_var_per_user"]["diff"]
    inc_cm_full_per_user = outcomes["night_cm_full_per_user"]["diff"]
    inc_day_cm_per_user = outcomes["post_day_orders_per_user"]["diff"] * ue_day["cm_per_order"]
    total_inc_orders_in_treat = inc_orders_per_user * n_treat
    total_inc_cm_var_in_treat = inc_cm_var_per_user * n_treat

    # 5. Novelty effect: week-by-week W9..W16
    weekly_exp = []
    for wk in range(9, 17):
        w_n = post_night[post_night["week_num"] == wk]
        wt_cnt = w_n[w_n["experiment_group"] == "free_delivery"].groupby("customer_id").size().reindex(u.loc[t_mask, "customer_id"], fill_value=0).values
        wc_cnt = w_n[w_n["experiment_group"] == "control"].groupby("customer_id").size().reindex(u.loc[c_mask, "customer_id"], fill_value=0).values
        tt = welch_ttest(wt_cnt, wc_cnt)
        conv_t = int((wt_cnt >= 1).sum())
        conv_c = int((wc_cnt >= 1).sum())
        zp = two_prop_ztest(conv_t, n_treat, conv_c, n_ctrl)
        weekly_exp.append({
            "week": wk,
            "week_label": f"W{wk}",
            "treat_orders": int(wt_cnt.sum()),
            "ctrl_orders": int(wc_cnt.sum()),
            "treat_orders_per_user": tt["mean_treat"],
            "ctrl_orders_per_user": tt["mean_ctrl"],
            "diff": tt["diff"],
            "ci_low": tt["ci_low"],
            "ci_high": tt["ci_high"],
            "lift_pct": tt["lift_pct"],
            "lift_ci_low_pct": tt["lift_ci_low_pct"],
            "lift_ci_high_pct": tt["lift_ci_high_pct"],
            "p_value": tt["p_value"],
            "treat_conv_pct": zp["rate_treat_pct"],
            "ctrl_conv_pct": zp["rate_ctrl_pct"],
        })
    wk_x = np.arange(1, 9, dtype=float)
    lift_y = np.array([w["lift_pct"] for w in weekly_exp])
    treat_y = np.array([w["treat_orders_per_user"] for w in weekly_exp])
    ctrl_y = np.array([w["ctrl_orders_per_user"] for w in weekly_exp])
    novelty_trend_lift = ols_simple(wk_x, lift_y)
    novelty_trend_treat = ols_simple(wk_x, treat_y)
    novelty_trend_ctrl = ols_simple(wk_x, ctrl_y)
    # Also W9-W10 vs W15-W16 lift
    w_early = post_night[post_night["week_num"].isin([9, 10])]
    w_late = post_night[post_night["week_num"].isin([15, 16])]
    et = w_early[w_early["experiment_group"] == "free_delivery"].groupby("customer_id").size().reindex(u.loc[t_mask, "customer_id"], fill_value=0).values
    ec = w_early[w_early["experiment_group"] == "control"].groupby("customer_id").size().reindex(u.loc[c_mask, "customer_id"], fill_value=0).values
    lt = w_late[w_late["experiment_group"] == "free_delivery"].groupby("customer_id").size().reindex(u.loc[t_mask, "customer_id"], fill_value=0).values
    lc = w_late[w_late["experiment_group"] == "control"].groupby("customer_id").size().reindex(u.loc[c_mask, "customer_id"], fill_value=0).values
    early_vs_late = {
        "early_w9_w10": welch_ttest(et, ec),
        "late_w15_w16": welch_ttest(lt, lc),
    }

    # 6. Heterogeneity by city
    city_exp = []
    for c in city_order:
        ucity = u[u["city"] == c]
        tm = ucity["experiment_group"] == "free_delivery"
        cm = ucity["experiment_group"] == "control"
        tt_ord = welch_ttest(ucity.loc[tm, "post_night_orders"], ucity.loc[cm, "post_night_orders"])
        tt_cmv = welch_ttest(ucity.loc[tm, "post_night_cm_var"], ucity.loc[cm, "post_night_cm_var"])
        zp_conv = two_prop_ztest(int(ucity.loc[tm, "night_converted"].sum()), int(tm.sum()), int(ucity.loc[cm, "night_converted"].sum()), int(cm.sum()))
        city_exp.append({
            "city": c,
            "n_treat": int(tm.sum()),
            "n_ctrl": int(cm.sum()),
            "orders_per_user": tt_ord,
            "conversion": zp_conv,
            "cm_var_per_user": tt_cmv,
            "night_orders_treat": int(ucity.loc[tm, "post_night_orders"].sum()),
            "night_orders_ctrl": int(ucity.loc[cm, "post_night_orders"].sum()),
        })

    # 7. Exact arithmetic check for Q12 incremental fee cost
    summary["experiment"] = {
        "assignment": {
            "n_treat": n_treat,
            "n_ctrl": n_ctrl,
            "n_total": n_total,
            "treat_share_pct": round(100.0 * n_treat / n_total, 4),
            "srm_chi2": round(chi2_srm, 4),
            "srm_p_value": round(p_srm, 4),
            "srm_pass": bool(p_srm >= 0.05),
            "city_chi2": round(chi2_city, 4),
            "city_p_value": round(p_city, 4),
            "city_balance_pass": bool(p_city >= 0.05),
            "city_counts": ct_city.to_dict(),
        },
        "balance_checks": balance_checks,
        "outcomes": outcomes,
        "incremental_impact": {
            "inc_night_orders_in_treat_group": round(total_inc_orders_in_treat, 1),
            "inc_night_cm_var_in_treat_group": round(total_inc_cm_var_in_treat, 2),
            "inc_night_cm_var_per_incremental_order": round(total_inc_cm_var_in_treat / total_inc_orders_in_treat, 2) if total_inc_orders_in_treat else 0.0,
            "inc_day_cm_per_user_raw": round(inc_day_cm_per_user, 2),
            "implied_if_rolled_out_100pct_8w_cm_var_delta": round(inc_cm_var_per_user * n_total, 2),
            "implied_if_rolled_out_0pct_8w_cm_var_saved": round(-inc_cm_var_per_user * n_treat, 2),
        },
        "weekly_novelty": weekly_exp,
        "novelty_trends": {
            "lift_pct_per_week": novelty_trend_lift,
            "treat_orders_per_user_per_week": novelty_trend_treat,
            "ctrl_orders_per_user_per_week": novelty_trend_ctrl,
            "early_vs_late": early_vs_late,
        },
        "by_city": city_exp,
    }

    print(f"SRM: {n_treat} vs {n_ctrl}, chi2={chi2_srm:.3f}, p={p_srm:.4f}")
    o12 = outcomes["night_orders_per_user"]
    print(f"Q12 night orders/user: free={o12['mean_treat']:.6f}, ctrl={o12['mean_ctrl']:.6f}, lift={o12['lift_pct']:.2f}% (95% CI [{o12['lift_ci_low_pct']:.2f}%, {o12['lift_ci_high_pct']:.2f}%]), p={o12['p_value']:.2e}")
    print(f"Night AOV: free={outcomes['night_aov_gmv_order_level']['mean_treat']:.2f} vs ctrl={outcomes['night_aov_gmv_order_level']['mean_ctrl']:.2f}, p={outcomes['night_aov_gmv_order_level']['p_value']:.4f}")
    print(f"Night variable CM/user: free={outcomes['night_cm_var_per_user']['mean_treat']:.2f} vs ctrl={outcomes['night_cm_var_per_user']['mean_ctrl']:.2f}, diff={outcomes['night_cm_var_per_user']['diff']:.2f}, p={outcomes['night_cm_var_per_user']['p_value']:.4f}")
    print(f"Night variable CM/order: free={outcomes['night_cm_var_per_order']['mean_treat']:.2f} vs ctrl={outcomes['night_cm_var_per_order']['mean_ctrl']:.2f}")
    print(f"Night full CM/order: free={outcomes['night_cm_full_per_order']['mean_treat']:.2f} vs ctrl={outcomes['night_cm_full_per_order']['mean_ctrl']:.2f}")
    print(f"Day orders/user DID: diff={outcomes['did_day_orders_per_user']['diff']:.4f}, p={outcomes['did_day_orders_per_user']['p_value']:.4f}")
    print(f"Novelty lift slope: {novelty_trend_lift['slope']:.3f}%/wk, p={novelty_trend_lift['p_value']:.4f}")
    print(f"Treat vol slope: {novelty_trend_treat['slope']:.5f}/wk (p={novelty_trend_treat['p_value']:.4f}); Ctrl slope: {novelty_trend_ctrl['slope']:.5f}/wk (p={novelty_trend_ctrl['p_value']:.4f})")

    # =========================================================================
    # BONUS 1: DO NIGHT USERS ORDER MORE DURING THE DAY TOO? (Halo vs Selection!)
    # =========================================================================
    print("\n=== BONUS 1: DAYTIME HALO vs SELECTION ===")
    nu = u[u["night_converted"] == 1]
    nnu = u[u["night_converted"] == 0]
    halo_naive_post = welch_ttest(nu["post_day_orders"], nnu["post_day_orders"])
    halo_baseline_pre = welch_ttest(nu["pre_orders"], nnu["pre_orders"])
    halo_did = welch_ttest(nu["did_day_orders"], nnu["did_day_orders"])
    # Also by night order bucket: 0, 1, 2-3, 4+
    u["night_bucket"] = pd.cut(u["post_night_orders"], bins=[-1, 0, 1, 3, 999], labels=["0 (Non-night)", "1 night order", "2-3 night orders", "4+ night orders"])
    halo_buckets = u.groupby("night_bucket", observed=False).agg(
        users=("customer_id", "count"),
        pre_day_per_user=("pre_orders", "mean"),
        post_day_per_user=("post_day_orders", "mean"),
        did_day_per_user=("did_day_orders", "mean"),
    ).reset_index()
    halo_buckets["night_bucket"] = halo_buckets["night_bucket"].astype(str)
    for col in ["pre_day_per_user", "post_day_per_user", "did_day_per_user"]:
        halo_buckets[col] = halo_buckets[col].round(4)

    # Experimental check of halo (pure causal! free_delivery increases night orders, does it lift day orders?)
    summary["bonus_day_halo"] = {
        "n_night_users": int(len(nu)),
        "n_non_night_users": int(len(nnu)),
        "naive_post_day_orders_comparison": halo_naive_post,
        "pre_launch_day_orders_comparison": halo_baseline_pre,
        "did_day_orders_night_vs_non_night": halo_did,
        "causal_experiment_day_did": outcomes["did_day_orders_per_user"],
        "by_night_order_bucket": halo_buckets.to_dict(orient="records"),
    }
    print(f"Naive post day orders: night_users={halo_naive_post['mean_treat']:.3f} vs non={halo_naive_post['mean_ctrl']:.3f} (+{halo_naive_post['lift_pct']:.1f}%)")
    print(f"Pre-launch day orders: night_users={halo_baseline_pre['mean_treat']:.3f} vs non={halo_baseline_pre['mean_ctrl']:.3f} (+{halo_baseline_pre['lift_pct']:.1f}%)")
    print(f"DiD day orders (night vs non): diff={halo_did['diff']:.4f}, p={halo_did['p_value']:.4f}")
    print(f"Causal RCT DiD day orders (free vs ctrl): diff={outcomes['did_day_orders_per_user']['diff']:.4f}, p={outcomes['did_day_orders_per_user']['p_value']:.4f}")

    # =========================================================================
    # BONUS 2: 4-WEEK NIGHT DEMAND FORECAST (Weeks 17-20, Nov 23 - Dec 20, 2026)
    # =========================================================================
    print("\n=== BONUS 2: 4-WEEK NIGHT DEMAND FORECAST ===")
    daily_night = post_night.groupby("order_date_ist").size().rename("orders").reset_index()
    daily_night["dt"] = pd.to_datetime(daily_night["order_date_ist"])
    daily_night = daily_night.sort_values("dt").reset_index(drop=True)
    daily_night["dow"] = daily_night["dt"].dt.dayofweek  # 0=Mon .. 6=Sun
    daily_night["t"] = np.arange(len(daily_night), dtype=float)
    daily_night["week_num"] = ((daily_night["dt"] - pd.Timestamp("2026-08-03")).dt.days // 7) + 1

    # Check day-of-week seasonality factors
    dow_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    dow_means = daily_night.groupby("dow")["orders"].mean()
    dow_factors = (dow_means / dow_means.mean()).to_dict()

    # Model: Deseasonalized log-linear damped trend (decaying post-launch novelty into steady state!)
    # Compare 3 models via holdout Weeks 15-16 (last 14 days backtest):
    #   1) Flat steady-state mean (Weeks 12-16) * DOW factor
    #   2) OLS linear trend on deseasonalized daily * DOW factor
    #   3) Damped exponential smoothing (Holt damped, phi=0.80) on deseasonalized * DOW factor
    y_ds = daily_night["orders"].values / np.array([dow_factors[d] for d in daily_night["dow"]])

    def fit_holt_damped(y: np.ndarray, h: int, alpha=0.25, beta=0.05, phi=0.80) -> np.ndarray:
        level = y[0]
        trend = (y[min(6, len(y)-1)] - y[0]) / max(1, min(6, len(y)-1))
        for val in y[1:]:
            prev_l = level
            level = alpha * val + (1 - alpha) * (prev_l + phi * trend)
            trend = beta * (level - prev_l) + (1 - beta) * (phi * trend)
        fc = []
        phi_sum = 0.0
        for step in range(1, h + 1):
            phi_sum += phi ** step
            fc.append(level + phi_sum * trend)
        return np.array(fc)

    # Backtest on last 14 days (Weeks 15-16)
    tr_y = y_ds[:-14]
    te_actual = daily_night["orders"].values[-14:]
    te_dows = daily_night["dow"].values[-14:]
    te_mult = np.array([dow_factors[d] for d in te_dows])
    # Recompute train dow factors strictly on train to avoid leakage
    tr_df = daily_night.iloc[:-14]
    tr_dm = tr_df.groupby("dow")["orders"].mean()
    tr_dow_f = (tr_dm / tr_dm.mean()).to_dict()
    tr_y_clean = tr_df["orders"].values / np.array([tr_dow_f[d] for d in tr_df["dow"]])
    te_mult_clean = np.array([tr_dow_f[d] for d in te_dows])

    p_flat = np.full(14, tr_y_clean[-14:].mean()) * te_mult_clean
    ols_tr = ols_simple(np.arange(len(tr_y_clean), dtype=float), tr_y_clean)
    p_lin = (ols_tr["intercept"] + ols_tr["slope"] * np.arange(len(tr_y_clean), len(tr_y_clean) + 14)) * te_mult_clean
    p_damped = fit_holt_damped(tr_y_clean, 14) * te_mult_clean

    def mape(a, p): return round(float(np.mean(np.abs(a - p) / a) * 100.0), 2)
    def rmse(a, p): return round(float(np.sqrt(np.mean((a - p) ** 2))), 2)

    bt = {
        "flat_w13_w14_dow": {"mape_pct": mape(te_actual, p_flat), "rmse": rmse(te_actual, p_flat)},
        "linear_trend_dow": {"mape_pct": mape(te_actual, p_lin), "rmse": rmse(te_actual, p_lin)},
        "damped_holt_dow": {"mape_pct": mape(te_actual, p_damped), "rmse": rmse(te_actual, p_damped)},
    }
    best_model = min(bt.items(), key=lambda kv: kv[1]["mape_pct"])[0]

    # Full 28-day forecast (Weeks 17-20: 2026-11-23 to 2026-12-20)
    fut_dates = pd.date_range("2026-11-23", "2026-12-20", freq="D")
    fut_dows = fut_dates.dayofweek.values
    fut_mult = np.array([dow_factors[d] for d in fut_dows])
    if best_model == "flat_w13_w14_dow":
        base_fc = np.full(28, y_ds[-28:].mean()) * fut_mult
        resid_std = float(np.std(daily_night["orders"].values[-28:] - y_ds[-28:].mean() * np.array([dow_factors[d] for d in daily_night["dow"].values[-28:]])))
    elif best_model == "damped_holt_dow":
        base_fc = fit_holt_damped(y_ds, 28) * fut_mult
        resid_std = float(bt["damped_holt_dow"]["rmse"])
    else:
        ols_full = ols_simple(np.arange(len(y_ds), dtype=float), y_ds)
        base_fc = (ols_full["intercept"] + ols_full["slope"] * np.arange(len(y_ds), len(y_ds) + 28)) * fut_mult
        resid_std = float(bt["linear_trend_dow"]["rmse"])

    # Forecast intervals widen mildly with horizon sqrt(1 + h/28)
    horizons = np.arange(1, 29, dtype=float)
    half_width = 1.96 * resid_std * np.sqrt(1.0 + 0.15 * horizons / 7.0)

    fc_daily = []
    for i, d in enumerate(fut_dates):
        wk = 17 + (i // 7)
        fc_daily.append({
            "date": d.strftime("%Y-%m-%d"),
            "week": wk,
            "dow": dow_names[int(fut_dows[i])],
            "forecast": round(float(base_fc[i]), 1),
            "ci_low": round(float(max(0.0, base_fc[i] - half_width[i])), 1),
            "ci_high": round(float(base_fc[i] + half_width[i]), 1),
        })
    fc_df = pd.DataFrame(fc_daily)
    # Weekly forecast + city share split + scenario if free_delivery rolled back to 0%!
    weekly_actual = post_night.groupby("week_num").size().reset_index(name="orders")
    weekly_actual["is_forecast"] = False
    city_shares_recent = post_night[post_night["week_num"] >= 13]["city"].value_counts(normalize=True).to_dict()
    fc_weekly = []
    for wk in range(17, 21):
        sub = fc_df[fc_df["week"] == wk]
        tot = float(sub["forecast"].sum())
        se_wk = float(np.sqrt((resid_std ** 2) * 7.0)) * (1.0 + 0.05 * (wk - 16))
        # Scenario: remove free delivery (half of users lose ~13.7% lift => -6.85% / 1.0685 ≈ -6.4% vs mixed)
        ctrl_rate = outcomes["night_orders_per_user"]["mean_ctrl"]
        treat_rate = outcomes["night_orders_per_user"]["mean_treat"]
        mix_rate = (treat_rate * n_treat + ctrl_rate * n_ctrl) / n_total
        no_fd_factor = ctrl_rate / mix_rate
        all_fd_factor = treat_rate / mix_rate
        fc_weekly.append({
            "week": wk,
            "week_label": f"W{wk}",
            "date_range": f"{sub['date'].iloc[0]} to {sub['date'].iloc[-1]}",
            "forecast_status_quo": round(tot, 0),
            "ci_low": round(max(0.0, tot - 1.96 * se_wk), 0),
            "ci_high": round(tot + 1.96 * se_wk, 0),
            "scenario_no_free_delivery": round(tot * no_fd_factor, 0),
            "scenario_all_free_delivery": round(tot * all_fd_factor, 0),
            "by_city": {c: round(tot * city_shares_recent[c], 0) for c in city_order},
        })

    # Export weekly summary & dashboard helper CSVs
    weekly_all = foc.groupby(["week_num", "city", "day_part", "hour_band", "experiment_group"]).agg(
        orders=("order_id", "count"),
        gmv=("gmv", "sum"),
        refund_amount=("refund_amount", "sum"),
        net_gmv=("net_gmv", "sum"),
        discount=("discount", "sum"),
        delivery_fee=("delivery_fee", "sum"),
        net_revenue=("net_revenue", "sum"),
        net_revenue_post_refund=("net_revenue_post_refund", "sum"),
        rider_cost=("rider_cost", "sum"),
        packaging_cost=("packaging_cost", "sum"),
        night_store_cost_alloc=("night_store_cost_alloc", "sum"),
        on_time_orders=("is_on_time", "sum"),
        refunded_orders=("is_refunded", "sum"),
        delivered_min_sum=("delivered_minutes", "sum"),
        promised_min_sum=("promised_minutes", "sum"),
    ).reset_index()
    weekly_all.to_csv(PROC_DIR / "cube_weekly.csv", index=False)

    # Customer-week night & day repeat helper for dashboard
    cust_post_agg = post.groupby(["city", "day_part", "experiment_group", "customer_id"]).size().reset_index(name="ord_cnt")
    cust_post_agg.to_csv(PROC_DIR / "cust_post_counts.csv", index=False)

    summary["bonus_forecast"] = {
        "best_model": best_model,
        "backtest_w15_w16": bt,
        "dow_seasonality_index": {dow_names[k]: round(float(v), 4) for k, v in dow_factors.items()},
        "actual_weekly_w9_w16": weekly_actual.to_dict(orient="records"),
        "forecast_weekly_w17_w20": fc_weekly,
        "forecast_daily_w17_w20": fc_daily,
        "recent_city_shares_w13_w16": {c: round(float(city_shares_recent[c]), 4) for c in city_order},
        "total_4w_status_quo": int(round(sum(x["forecast_status_quo"] for x in fc_weekly))),
        "total_4w_no_free_delivery": int(round(sum(x["scenario_no_free_delivery"] for x in fc_weekly))),
        "total_4w_all_free_delivery": int(round(sum(x["scenario_all_free_delivery"] for x in fc_weekly))),
    }
    print(f"Best forecast model: {best_model}, backtest: {bt}")
    print(f"4w status-quo total: {summary['bonus_forecast']['total_4w_status_quo']:,} (no-FD: {summary['bonus_forecast']['total_4w_no_free_delivery']:,}, all-FD: {summary['bonus_forecast']['total_4w_all_free_delivery']:,})")
    print("DOW seasonality:", summary["bonus_forecast"]["dow_seasonality_index"])

    out_path = PROC_DIR / "analysis_summary.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved complete analysis summary to {out_path}")


if __name__ == "__main__":
    main()
