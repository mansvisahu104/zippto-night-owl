"""Zippto Night Owl — Interactive Executive Dashboard (Streamlit).

Satisfies M5 (orders, GMV, AOV, margin/order, repeat rate, on-time %, filtered by
city, hour band, week and experiment group, with drill-down) + M1/M2/M3/M4 + Bonus
"Ask the Data" chat & 4-week forecast.

Run locally:
    pip install -r requirements.txt
    streamlit run dashboard/app.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"

st.set_page_config(
    page_title="Zippto Night Owl Analytics",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom subtle styling
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
    div[data-testid="stMetricValue"] { font-size: 1.55rem; font-weight: 700; }
    .verdict-box {
        background: #0f172a; color: #f8fafc; padding: 1rem 1.25rem;
        border-radius: 10px; border-left: 5px solid #f59e0b; margin-bottom: 1rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data
def load_data():
    cube = pd.read_csv(PROC / "cube_weekly.csv")
    cust_post = pd.read_csv(PROC / "cust_post_counts.csv")
    sn = pd.read_csv(PROC / "store_nights.csv")
    with open(PROC / "analysis_summary.json", encoding="utf-8") as f:
        summary = json.load(f)
    with open(PROC / "q01_q12_results.json", encoding="utf-8") as f:
        qres = json.load(f)
    return cube, cust_post, sn, summary, qres


def inr(val: float, decimals: int = 0) -> str:
    sign = "-" if val < 0 else ""
    av = abs(val)
    if decimals == 0:
        return f"{sign}₹{av:,.0f}"
    return f"{sign}₹{av:,.{decimals}f}"


def main():
    cube, cust_post, sn, summary, qres = load_data()

    # ---------------- Sidebar Filters ----------------
    st.sidebar.title("🦉 Zippto Night Owl")
    st.sidebar.caption("10-min grocery delivery · Weeks 1–16 (Aug 3 – Nov 22, 2026)")

    cities = sorted(cube["city"].unique())
    sel_cities = st.sidebar.multiselect("City", cities, default=cities)

    bands = ["00-03 Night", "06-11 Morning", "12-16 Afternoon", "17-21 Evening", "22-23 Late Night"]
    sel_bands = st.sidebar.multiselect("Hour Band (IST)", bands, default=bands)

    wk_min, wk_max = st.sidebar.slider("Week Range", 1, 16, (9, 16), help="Night delivery launched in Week 9 (28 Sep 2026)")

    exps = sorted(cube["experiment_group"].unique())
    sel_exps = st.sidebar.multiselect("Experiment Group", exps, default=exps)

    refund_adj = st.sidebar.toggle("Adjust CM for refund GM loss", value=False, help="Deduct 22% gross margin on refunded GMV")
    st.sidebar.divider()
    st.sidebar.info(
        "**Verdict:** Keep Night Owl alive, **stop blanket free delivery**, "
        "and consolidate Hyderabad & Gurugram night stores (4→2/city) while fixing night refunds."
    )

    # Filter cube
    f = cube[
        cube["city"].isin(sel_cities)
        & cube["hour_band"].isin(sel_bands)
        & cube["week_num"].between(wk_min, wk_max)
        & cube["experiment_group"].isin(sel_exps)
    ].copy()

    if f.empty:
        st.warning("No orders match the selected filters. Adjust sidebar selections.")
        return

    # Aggregate core KPIs
    tot_orders = int(f["orders"].sum())
    tot_gmv = float(f["gmv"].sum())
    tot_ref = float(f["refund_amount"].sum())
    tot_net_gmv = float(f["net_gmv"].sum())
    tot_net_rev = float(f["net_revenue_post_refund" if refund_adj else "net_revenue"].sum())
    tot_rider = float(f["rider_cost"].sum())
    tot_pack = float(f["packaging_cost"].sum())
    tot_store = float(f["night_store_cost_alloc"].sum())
    tot_cm = tot_net_rev - tot_rider - tot_pack - tot_store
    cm_per_ord = tot_cm / tot_orders if tot_orders else 0.0
    aov = tot_gmv / tot_orders if tot_orders else 0.0
    ontime_pct = 100.0 * f["on_time_orders"].sum() / tot_orders if tot_orders else 0.0
    ref_pct = 100.0 * tot_ref / tot_gmv if tot_gmv else 0.0

    # Repeat rate (for post-launch cust_post subset matching city/exp/day_part)
    sel_dp = sorted(f["day_part"].unique())
    cp_sub = cust_post[
        cust_post["city"].isin(sel_cities)
        & cust_post["day_part"].isin(sel_dp)
        & cust_post["experiment_group"].isin(sel_exps)
    ]
    if not cp_sub.empty:
        cust_tot = cp_sub.groupby("customer_id")["ord_cnt"].sum()
        repeat_rate = 100.0 * (cust_tot >= 2).mean()
        repeat_lbl = f"{repeat_rate:.1f}%"
    else:
        repeat_lbl = "N/A"

    # ---------------- Header ----------------
    st.title("Zippto Night Owl — Decision Dashboard")
    st.markdown(
        "<div class='verdict-box'><b>Executive Verdict:</b> Night delivery is <b>variable-margin positive (+₹48.71/order)</b> "
        "with an <b>85.7% repeat rate</b>, but <b>−₹21.52/order fully loaded</b> after ₹70.23/order night store overhead "
        "(−₹6.32L in 8 weeks). <b>Gurugram & Hyderabad drive 83.8% of total night losses.</b> "
        "Do <b>NOT</b> roll out free delivery at night — it lifted orders +14.86% but destroys variable margin per user.</div>",
        unsafe_allow_html=True,
    )

    k1, k2, k3, k4, k5, k6, k7 = st.columns(7)
    k1.metric("Orders", f"{tot_orders:,}")
    k2.metric("Net GMV", f"₹{tot_net_gmv/1e7:.2f} Cr" if tot_net_gmv >= 1e7 else f"₹{tot_net_gmv/1e5:.1f} L")
    k3.metric("AOV (GMV)", inr(aov, 2))
    k4.metric("CM / Order", inr(cm_per_ord, 2))
    k5.metric("Total CM", f"₹{tot_cm/1e5:.2f} L")
    k6.metric("On-Time %", f"{ontime_pct:.2f}%")
    k7.metric("Repeat ≥2 (Post)", repeat_lbl, help="Post-launch customers matching City, Day Part & Experiment filters")

    tabs = st.tabs([
        "📊 Overview & Unit Economics",
        "🧪 Experiment Readout (M4)",
        "❓ 12 Questions & SQL (M3)",
        "🧹 Data Quality (M1)",
        "🔮 Bonus: Halo & Forecast",
        "💬 Ask the Data",
    ])

    # ---------------- TAB 1: Overview & Unit Economics ----------------
    with tabs[0]:
        col_a, col_b = st.columns(2)
        with col_a:
            st.subheader("CM / Order by Hour Band (IST)")
            hb_agg = f.groupby("hour_band", as_index=False).agg(
                orders=("orders", "sum"),
                nr=("net_revenue_post_refund" if refund_adj else "net_revenue", "sum"),
                rider=("rider_cost", "sum"),
                pack=("packaging_cost", "sum"),
                store=("night_store_cost_alloc", "sum"),
            )
            hb_agg["cm_per_ord"] = (hb_agg["nr"] - hb_agg["rider"] - hb_agg["pack"] - hb_agg["store"]) / hb_agg["orders"]
            hb_agg["hour_band"] = pd.Categorical(hb_agg["hour_band"], categories=bands, ordered=True)
            hb_agg = hb_agg.sort_values("hour_band")
            fig_hb = px.bar(
                hb_agg, x="hour_band", y="cm_per_ord", text=hb_agg["cm_per_ord"].map(lambda v: f"₹{v:.1f}"),
                color="cm_per_ord", color_continuous_scale=["#dc2626", "#f59e0b", "#16a34a"],
                labels={"hour_band": "Hour Band", "cm_per_ord": "Contribution Margin / Order (₹)"},
            )
            fig_hb.update_traces(textposition="outside")
            fig_hb.update_layout(showlegend=False, coloraxis_showscale=False, height=360)
            st.plotly_chart(fig_hb, use_container_width=True)

        with col_b:
            st.subheader("CM / Order Waterfall (Filtered Selection)")
            avg_gmv = tot_gmv / tot_orders
            avg_disc = f["discount"].sum() / tot_orders
            avg_gm = 0.22 * (avg_gmv - avg_disc)
            avg_dfee = f["delivery_fee"].sum() / tot_orders
            avg_ref_hit = (0.22 * tot_ref / tot_orders) if refund_adj else 0.0
            avg_rider = tot_rider / tot_orders
            avg_pack = tot_pack / tot_orders
            avg_store = tot_store / tot_orders
            fig_wf = go.Figure(go.Waterfall(
                orientation="v",
                measure=["relative", "relative", "relative", "relative", "relative", "relative", "total"],
                x=["22% GM\n(after disc)", "+ Delivery\nFee", "- Refund\nGM Hit" if refund_adj else "Refund Adj\n(Off)", "- Rider\nCost", "- Packaging", "- Night Store\nOverhead", "CM / Order"],
                y=[avg_gm, avg_dfee, -avg_ref_hit, -avg_rider, -avg_pack, -avg_store, cm_per_ord],
                text=[f"₹{v:.1f}" for v in [avg_gm, avg_dfee, -avg_ref_hit, -avg_rider, -avg_pack, -avg_store, cm_per_ord]],
                textposition="outside",
                increasing={"marker": {"color": "#16a34a"}},
                decreasing={"marker": {"color": "#dc2626"}},
                totals={"marker": {"color": "#0f172a"}},
            ))
            fig_wf.update_layout(height=360, yaxis_title="₹ per Order")
            st.plotly_chart(fig_wf, use_container_width=True)

        col_c, col_d = st.columns(2)
        with col_c:
            st.subheader("Weekly Orders Trend (Day vs Night)")
            wk_agg = f.groupby(["week_num", "day_part"], as_index=False)["orders"].sum()
            fig_wk = px.line(
                wk_agg, x="week_num", y="orders", color="day_part", markers=True,
                color_discrete_map={"Day": "#2563eb", "Night": "#f59e0b"},
                labels={"week_num": "Week", "orders": "Delivered Orders", "day_part": "Day Part"},
            )
            fig_wk.add_vline(x=8.5, line_dash="dash", line_color="gray", annotation_text="Night Launch (W9)")
            fig_wk.update_layout(height=340)
            st.plotly_chart(fig_wk, use_container_width=True)

        with col_d:
            st.subheader("City Drill-Down (Filtered Selection)")
            c_agg = f.groupby(["city", "day_part"], as_index=False).agg(
                orders=("orders", "sum"),
                gmv=("gmv", "sum"),
                refund=("refund_amount", "sum"),
                nr=("net_revenue_post_refund" if refund_adj else "net_revenue", "sum"),
                rider=("rider_cost", "sum"),
                pack=("packaging_cost", "sum"),
                store=("night_store_cost_alloc", "sum"),
                ontime=("on_time_orders", "sum"),
            )
            c_agg["net_gmv"] = c_agg["gmv"] - c_agg["refund"]
            c_agg["aov"] = c_agg["gmv"] / c_agg["orders"]
            c_agg["cm_per_order"] = (c_agg["nr"] - c_agg["rider"] - c_agg["pack"] - c_agg["store"]) / c_agg["orders"]
            c_agg["total_cm"] = c_agg["nr"] - c_agg["rider"] - c_agg["pack"] - c_agg["store"]
            c_agg["on_time_pct"] = 100.0 * c_agg["ontime"] / c_agg["orders"]
            c_agg["refund_pct"] = 100.0 * c_agg["refund"] / c_agg["gmv"]
            st.dataframe(
                c_agg[["city", "day_part", "orders", "net_gmv", "aov", "cm_per_order", "total_cm", "on_time_pct", "refund_pct"]]
                .sort_values(["day_part", "cm_per_order"]),
                use_container_width=True,
                hide_index=True,
                column_config={
                    "net_gmv": st.column_config.NumberColumn("Net GMV (₹)", format="₹%.0f"),
                    "aov": st.column_config.NumberColumn("AOV (₹)", format="₹%.2f"),
                    "cm_per_order": st.column_config.NumberColumn("CM/Order (₹)", format="₹%.2f"),
                    "total_cm": st.column_config.NumberColumn("Total CM (₹)", format="₹%.0f"),
                    "on_time_pct": st.column_config.NumberColumn("On-Time %", format="%.2f%%"),
                    "refund_pct": st.column_config.NumberColumn("Refund %", format="%.2f%%"),
                },
            )

        st.subheader("Store-Level Night Unit Economics Drill-Down (Post-Launch, All 16 Night-Enabled Stores)")
        sn_df = pd.DataFrame(summary["unit_economics"]["store_level_night"])
        sn_df = sn_df[sn_df["city"].isin(sel_cities)]
        st.dataframe(sn_df, use_container_width=True, hide_index=True)

    # ---------------- TAB 2: Experiment Readout ----------------
    with tabs[1]:
        exp = summary["experiment"]
        asgn = exp["assignment"]
        st.subheader("1. Randomisation & Sample Ratio Mismatch (SRM)")
        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Free Delivery Users", f"{asgn['n_treat']:,}", f"{asgn['treat_share_pct']:.2f}%")
        s2.metric("Control Users", f"{asgn['n_ctrl']:,}")
        s3.metric("SRM Test (50/50)", f"p = {asgn['srm_p_value']:.4f}", "PASS" if asgn["srm_pass"] else "FAIL")
        s4.metric("City Balance", f"p = {asgn['city_p_value']:.4f}", "PASS" if asgn["city_balance_pass"] else "FAIL")

        out = exp["outcomes"]
        rows = [
            ("Night Orders / Assigned User (Q12)", out["night_orders_per_user"]["mean_treat"], out["night_orders_per_user"]["mean_ctrl"], out["night_orders_per_user"]["lift_pct"], f"[{out['night_orders_per_user']['lift_ci_low_pct']:.2f}%, {out['night_orders_per_user']['lift_ci_high_pct']:.2f}%]", out["night_orders_per_user"]["p_value"]),
            ("Night Conversion (%)", out["night_conversion"]["rate_treat_pct"], out["night_conversion"]["rate_ctrl_pct"], out["night_conversion"]["lift_pct"], f"[{out['night_conversion']['lift_ci_low_pct']:.2f}%, {out['night_conversion']['lift_ci_high_pct']:.2f}%]", out["night_conversion"]["p_value"]),
            ("Night Orders / Converter (Freq)", out["night_frequency_per_converter"]["mean_treat"], out["night_frequency_per_converter"]["mean_ctrl"], out["night_frequency_per_converter"]["lift_pct"], f"[{out['night_frequency_per_converter']['lift_ci_low_pct']:.2f}%, {out['night_frequency_per_converter']['lift_ci_high_pct']:.2f}%]", out["night_frequency_per_converter"]["p_value"]),
            ("Night Repeat Rate (≥2, converters %)", out["night_repeat_among_converters"]["rate_treat_pct"], out["night_repeat_among_converters"]["rate_ctrl_pct"], out["night_repeat_among_converters"]["lift_pct"], f"[{out['night_repeat_among_converters']['lift_ci_low_pct']:.2f}%, {out['night_repeat_among_converters']['lift_ci_high_pct']:.2f}%]", out["night_repeat_among_converters"]["p_value"]),
            ("Night AOV (₹, order-level)", out["night_aov_gmv_order_level"]["mean_treat"], out["night_aov_gmv_order_level"]["mean_ctrl"], out["night_aov_gmv_order_level"]["lift_pct"], f"[{out['night_aov_gmv_order_level']['lift_ci_low_pct']:.2f}%, {out['night_aov_gmv_order_level']['lift_ci_high_pct']:.2f}%]", out["night_aov_gmv_order_level"]["p_value"]),
            ("Night Variable CM / Order (₹)", out["night_cm_var_per_order"]["mean_treat"], out["night_cm_var_per_order"]["mean_ctrl"], out["night_cm_var_per_order"]["lift_pct"], f"[{out['night_cm_var_per_order']['lift_ci_low_pct']:.2f}%, {out['night_cm_var_per_order']['lift_ci_high_pct']:.2f}%]", out["night_cm_var_per_order"]["p_value"]),
            ("Night Variable CM / User (₹)", out["night_cm_var_per_user"]["mean_treat"], out["night_cm_var_per_user"]["mean_ctrl"], out["night_cm_var_per_user"]["lift_pct"], f"[{out['night_cm_var_per_user']['lift_ci_low_pct']:.2f}%, {out['night_cm_var_per_user']['lift_ci_high_pct']:.2f}%]", out["night_cm_var_per_user"]["p_value"]),
            ("Day Orders / User DiD (W9-16 − W1-8)", out["did_day_orders_per_user"]["mean_treat"], out["did_day_orders_per_user"]["mean_ctrl"], None, f"[{out['did_day_orders_per_user']['ci_low']:.4f}, {out['did_day_orders_per_user']['ci_high']:.4f}]", out["did_day_orders_per_user"]["p_value"]),
        ]
        st.subheader("2. Primary & Secondary Outcomes (Free Delivery vs Control)")
        st.dataframe(
            pd.DataFrame(rows, columns=["Metric", "Free Delivery", "Control", "Lift %", "95% CI", "p-value"]),
            use_container_width=True, hide_index=True,
        )

        st.subheader("3. Weekly Novelty Effect Check (Weeks 9–16)")
        wdf = pd.DataFrame(exp["weekly_novelty"])
        fig_nov = go.Figure()
        fig_nov.add_trace(go.Scatter(x=wdf["week_label"], y=wdf["lift_pct"], mode="lines+markers", name="Lift %", line=dict(color="#f59e0b", width=3)))
        fig_nov.add_trace(go.Scatter(x=wdf["week_label"], y=wdf["lift_ci_high_pct"], mode="lines", line=dict(width=0), showlegend=False))
        fig_nov.add_trace(go.Scatter(x=wdf["week_label"], y=wdf["lift_ci_low_pct"], mode="lines", fill="tonexty", fillcolor="rgba(245,158,11,0.18)", line=dict(width=0), name="95% CI"))
        fig_nov.update_layout(height=340, yaxis_title="Lift in Night Orders/User (%)", xaxis_title="Week")
        st.plotly_chart(fig_nov, use_container_width=True)

    # ---------------- TAB 3: 12 Questions & SQL ----------------
    with tabs[2]:
        st.subheader("The 12 Business Questions — Verified SQL Outputs")
        for qname, payload in qres.items():
            with st.expander(f"**{qname}**", expanded=True):
                st.dataframe(pd.DataFrame(payload["rows"]), use_container_width=True, hide_index=True)
                st.code(payload["sql"], language="sql")

    # ---------------- TAB 4: Data Quality ----------------
    with tabs[3]:
        dq = summary["data_quality"]
        st.subheader("Cleaning Waterfall (Raw → Cleaned Delivered Orders)")
        st.dataframe(pd.DataFrame(dq["waterfall"]), use_container_width=True, hide_index=True)
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Disguised Duplicate Breakdown (3,702 removed)**")
            st.json(dq["duplicate_pair_breakdown"])
        with c2:
            st.markdown("**Naive vs Clean Trap Comparison (M7)**")
            st.json(dq["naive_vs_clean_traps"])
        st.markdown("**City Spellings Normalized (13 → 4)**")
        st.dataframe(pd.DataFrame(dq["city_variant_map"]), use_container_width=True, hide_index=True)

    # ---------------- TAB 5: Bonus ----------------
    with tabs[4]:
        st.subheader("Bonus 1: Do Night Users Order More During the Day Too?")
        bh = summary["bonus_day_halo"]
        st.dataframe(pd.DataFrame(bh["by_night_order_bucket"]), use_container_width=True, hide_index=True)
        st.caption(
            f"Naive comparison: +{bh['naive_post_day_orders_comparison']['lift_pct']:.1f}% post-launch day orders. "
            f"Pre-launch baseline: +{bh['pre_launch_day_orders_comparison']['lift_pct']:.1f}%. "
            f"DiD diff: {bh['did_day_orders_night_vs_non_night']['diff']:.4f} (p={bh['did_day_orders_night_vs_non_night']['p_value']:.4f})."
        )
        st.subheader("Bonus 2: 4-Week Night Demand Forecast (Weeks 17–20)")
        bf = summary["bonus_forecast"]
        act = pd.DataFrame(bf["actual_weekly_w9_w16"])
        act["series"] = "Actual"
        fcw = pd.DataFrame(bf["forecast_weekly_w17_w20"])
        fig_fc = go.Figure()
        fig_fc.add_trace(go.Scatter(x=[f"W{w}" for w in act["week_num"]], y=act["orders"], mode="lines+markers", name="Actual (W9–W16)", line=dict(color="#0f172a", width=3)))
        fig_fc.add_trace(go.Scatter(x=fcw["week_label"], y=fcw["forecast_status_quo"], mode="lines+markers", name="Forecast Status Quo", line=dict(color="#2563eb", width=3, dash="dash")))
        fig_fc.add_trace(go.Scatter(x=fcw["week_label"], y=fcw["scenario_no_free_delivery"], mode="lines+markers", name="Scenario: End Free Delivery", line=dict(color="#dc2626", width=2, dash="dot")))
        fig_fc.add_trace(go.Scatter(x=fcw["week_label"], y=fcw["ci_high"], mode="lines", line=dict(width=0), showlegend=False))
        fig_fc.add_trace(go.Scatter(x=fcw["week_label"], y=fcw["ci_low"], mode="lines", fill="tonexty", fillcolor="rgba(37,99,235,0.15)", line=dict(width=0), name="95% CI"))
        fig_fc.update_layout(height=360, yaxis_title="Weekly Night Orders")
        st.plotly_chart(fig_fc, use_container_width=True)
        st.dataframe(fcw[["week_label", "date_range", "forecast_status_quo", "ci_low", "ci_high", "scenario_no_free_delivery", "scenario_all_free_delivery"]], use_container_width=True, hide_index=True)

    # ---------------- TAB 6: Ask the Data Chat ----------------
    with tabs[5]:
        st.subheader("Ask the Data (Instant Deterministic Analytics Assistant)")
        st.caption("Ask about margin, cities, night share, refunds, duplicates, UTC, experiment lift, novelty, halo, or forecast.")
        if "chat_history" not in st.session_state:
            st.session_state.chat_history = [
                {"role": "assistant", "content": "Hi! Ask me anything about Zippto Night Owl — e.g., *'Which city loses the most at night?'*, *'What if we remove free delivery?'*, *'Is there a novelty effect?'*, or *'How many duplicates were removed?'*"}
            ]
        for msg in st.session_state.chat_history:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
        prompt = st.chat_input("Ask a business question about the dataset...")
        if prompt:
            st.session_state.chat_history.append({"role": "user", "content": prompt})
            q = prompt.lower()
            ue = summary["unit_economics"]
            dq = summary["data_quality"]
            exp = summary["experiment"]
            bf = summary["bonus_forecast"]
            bh = summary["bonus_day_halo"]
            if any(k in q for k in ["worst", "most negative", "lose", "hyderabad", "gurugram", "bengaluru", "mumbai"]):
                lines = ["**Night Contribution Margin by City (post-launch):**"]
                for r in sorted(ue["city_night"], key=lambda x: x["cm_per_order"]):
                    lines.append(f"- **{r['city']}**: ₹{r['cm_per_order']:.2f}/order (total ₹{r['total_cm']:,.0f}, {r['orders']:,} orders, {r['orders_per_store_night']} orders/store-night)")
                ans = "\n".join(lines)
            elif any(k in q for k in ["free delivery", "experiment", "lift", "control", "a/b", "novelty"]):
                o = exp["outcomes"]["night_orders_per_user"]
                v = exp["outcomes"]["night_cm_var_per_user"]
                t = exp["novelty_trends"]["lift_pct_per_week"]
                ans = (
                    f"**Experiment (Free Delivery vs Control):**\n"
                    f"- Night orders/user: **{o['mean_treat']:.4f}** vs **{o['mean_ctrl']:.4f}** (**+{o['lift_pct']:.2f}%**, 95% CI [{o['lift_ci_low_pct']:.2f}%, {o['lift_ci_high_pct']:.2f}%], p={o['p_value']:.2e})\n"
                    f"- Variable CM/user: **₹{v['mean_treat']:.2f}** vs **₹{v['mean_ctrl']:.2f}** (diff **₹{v['diff']:.2f}**, p={v['p_value']:.4f})\n"
                    f"- Novelty trend (W9–W16 lift slope): **{t['slope']:.2f}%/week** (p={t['p_value']:.4f})"
                )
            elif any(k in q for k in ["duplicate", "utc", "refund", "clean", "test"]):
                ans = (
                    f"**Data Quality Highlights:**\n"
                    f"- Raw rows: **{dq['waterfall'][0]['rows_before']:,}** → Clean delivered: **{dq['waterfall'][-1]['rows_after']:,}**\n"
                    f"- Duplicates removed: **{dq['total_order_id_duplicates']:,}** (exact raw `drop_duplicates()` would miss **{dq['missed_by_naive_drop_duplicates']:,}**!)\n"
                    f"- UTC raw rows (`legacy_pos`): **{dq['utc_rows_raw']:,}** ({dq['utc_share_pct']}%)\n"
                    f"- True GMV refund rate: Night **{dq['naive_vs_clean_traps']['true_night_gmv_refund_rate_pct']}%** vs Day **{dq['naive_vs_clean_traps']['true_day_gmv_refund_rate_pct']}%** "
                    f"(naive refund-timestamp method gives {dq['naive_vs_clean_traps']['naive_night_gmv_refund_rate_pct']}% night!)"
                )
            elif any(k in q for k in ["forecast", "next 4", "predict", "w17", "future"]):
                ans = (
                    f"**4-Week Night Demand Forecast (W17–W20, {bf['best_model']}):**\n"
                    f"- Status quo: **{bf['total_4w_status_quo']:,}** orders\n"
                    f"- If free delivery removed: **{bf['total_4w_no_free_delivery']:,}** orders\n"
                    f"- If free delivery expanded 100%: **{bf['total_4w_all_free_delivery']:,}** orders"
                )
            elif any(k in q for k in ["halo", "day too", "more during the day", "selection"]):
                ans = (
                    f"**Daytime Halo Check:**\n"
                    f"- Naive post-launch day orders: Night users order **{bh['naive_post_day_orders_comparison']['lift_pct']:.1f}%** more during the day.\n"
                    f"- Pre-launch baseline: They ALREADY ordered **{bh['pre_launch_day_orders_comparison']['lift_pct']:.1f}%** more before night launched!\n"
                    f"- DiD (post − pre): **{bh['did_day_orders_night_vs_non_night']['diff']:.4f}** (p={bh['did_day_orders_night_vs_non_night']['p_value']:.4f})."
                )
            else:
                ans = (
                    f"**Current Filter Summary ({tot_orders:,} orders):**\n"
                    f"- Net GMV: **{inr(tot_net_gmv)}** | AOV: **{inr(aov, 2)}** | CM/Order: **{inr(cm_per_ord, 2)}**\n"
                    f"- On-time: **{ontime_pct:.2f}%** | Refund Rate: **{ref_pct:.2f}%** | Repeat ≥2: **{repeat_lbl}**\n\n"
                    f"Try asking about *worst city*, *experiment lift*, *duplicates/UTC/refunds*, *halo effect*, or *4-week forecast*."
                )
            st.session_state.chat_history.append({"role": "assistant", "content": ans})
            st.rerun()


if __name__ == "__main__":
    main()
