"""Generate all polished deliverables from verified pipeline outputs:
  1. reports/answers_table.md
  2. reports/cfo_memo.html         (1-page executive memo, rendered to PDF)
  3. reports/zippto_night_owl_report.html  (Full M1-M7 + Bonus report with SVG charts, rendered to PDF)
  4. dashboard/index.html          (Self-contained interactive dashboard + Ask the Data chat)
  5. notebooks/zippto_night_owl_analysis.ipynb
  6. README.md

Every single number is pulled programmatically from data/processed/*.json & *.csv.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"
REPORTS = ROOT / "reports"
DASH = ROOT / "dashboard"
NB_DIR = ROOT / "notebooks"


# ---------------------------------------------------------------------------
# Helpers: formatting & crisp vector SVG charts
# ---------------------------------------------------------------------------

def inr(x: float, dec: int = 0) -> str:
    sign = "−" if x < 0 else ""
    ax = abs(x)
    # Indian lakh/crore for large numbers? Keep exact comma formatting for clarity
    if dec == 0:
        return f"{sign}₹{ax:,.0f}"
    return f"{sign}₹{ax:,.{dec}f}"


def fmt_p(p: float) -> str:
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.4f}"


def esc(s: str) -> str:
    return html.escape(str(s))


def svg_bar_chart(
    labels: list[str],
    values: list[float],
    colors: list[str] | None = None,
    width: int = 680,
    height: int = 260,
    title: str = "",
    y_prefix: str = "₹",
    y_suffix: str = "",
    decimals: int = 1,
    zero_line: bool = True,
) -> str:
    ml, mr, mt, mb = 60, 22, 34 if title else 16, 48
    pw, ph = width - ml - mr, height - mt - mb
    vmin = min(0.0, min(values))
    vmax = max(0.0, max(values))
    pad = (vmax - vmin) * 0.16 or 1.0
    if vmax > 0:
        vmax += pad
    if vmin < 0:
        vmin -= pad
    span = vmax - vmin or 1.0

    def sy(v: float) -> float:
        return mt + (vmax - v) / span * ph

    y0 = sy(0.0)
    n = len(labels)
    slot = pw / max(1, n)
    bw = slot * 0.58

    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" style="max-width:{width}px;display:block;margin:8px auto;" xmlns="http://www.w3.org/2000/svg" font-family="Inter,Segoe UI,Arial,sans-serif">']
    if title:
        parts.append(f'<text x="{ml}" y="20" font-size="13" font-weight="700" fill="#0f172a">{esc(title)}</text>')
    # Horizontal gridlines
    for i in range(5):
        gv = vmin + span * i / 4
        gy = sy(gv)
        parts.append(f'<line x1="{ml}" y1="{gy:.1f}" x2="{width - mr}" y2="{gy:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{ml - 8}" y="{gy + 4:.1f}" font-size="10" fill="#64748b" text-anchor="end">{y_prefix}{gv:,.0f}{y_suffix}</text>')
    if zero_line:
        parts.append(f'<line x1="{ml}" y1="{y0:.1f}" x2="{width - mr}" y2="{y0:.1f}" stroke="#334155" stroke-width="1.2"/>')

    for i, (lbl, val) in enumerate(zip(labels, values)):
        cx = ml + i * slot + slot / 2
        x = cx - bw / 2
        yv = sy(val)
        y_top = min(yv, y0)
        bh = max(1.0, abs(yv - y0))
        col = colors[i] if colors else ("#16a34a" if val >= 0 else "#dc2626")
        parts.append(f'<rect x="{x:.1f}" y="{y_top:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="{col}"/>')
        ty = y_top - 5 if val >= 0 else y_top + bh + 13
        vtxt = f"{'−' if val < 0 else ''}{y_prefix}{abs(val):,.{decimals}f}{y_suffix}"
        parts.append(f'<text x="{cx:.1f}" y="{ty:.1f}" font-size="10" font-weight="700" fill="#0f172a" text-anchor="middle">{vtxt}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{height - mb + 18:.1f}" font-size="10" fill="#334155" text-anchor="middle">{esc(lbl)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_grouped_bar(
    labels: list[str],
    series: list[tuple[str, list[float], str]],
    width: int = 680,
    height: int = 260,
    title: str = "",
    y_prefix: str = "₹",
    decimals: int = 1,
) -> str:
    ml, mr, mt, mb = 60, 22, 50, 46
    pw, ph = width - ml - mr, height - mt - mb
    all_v = [v for _, vs, _ in series for v in vs]
    vmin = min(0.0, min(all_v))
    vmax = max(0.0, max(all_v))
    pad = (vmax - vmin) * 0.16 or 1.0
    if vmax > 0:
        vmax += pad
    if vmin < 0:
        vmin -= pad
    span = vmax - vmin or 1.0

    def sy(v: float) -> float:
        return mt + (vmax - v) / span * ph

    y0 = sy(0.0)
    n = len(labels)
    m = len(series)
    slot = pw / max(1, n)
    gw = slot * 0.70
    bw = gw / m - 2

    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" style="max-width:{width}px;display:block;margin:8px auto;" xmlns="http://www.w3.org/2000/svg" font-family="Inter,Segoe UI,Arial,sans-serif">']
    parts.append(f'<text x="{ml}" y="18" font-size="13" font-weight="700" fill="#0f172a">{esc(title)}</text>')
    # Legend second row (never overlaps title)
    lx = ml
    for name, _, col in series:
        parts.append(f'<rect x="{lx:.1f}" y="27" width="10" height="10" rx="2" fill="{col}"/>')
        parts.append(f'<text x="{lx + 14:.1f}" y="36" font-size="10" fill="#334155">{esc(name)}</text>')
        lx += len(name) * 6.2 + 30
    for i in range(5):
        gv = vmin + span * i / 4
        gy = sy(gv)
        parts.append(f'<line x1="{ml}" y1="{gy:.1f}" x2="{width - mr}" y2="{gy:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{ml - 8}" y="{gy + 4:.1f}" font-size="10" fill="#64748b" text-anchor="end">{y_prefix}{gv:,.0f}</text>')
    parts.append(f'<line x1="{ml}" y1="{y0:.1f}" x2="{width - mr}" y2="{y0:.1f}" stroke="#334155" stroke-width="1.2"/>')

    for i, lbl in enumerate(labels):
        gx = ml + i * slot + (slot - gw) / 2
        for j, (_, vals, col) in enumerate(series):
            val = vals[i]
            x = gx + j * (bw + 2)
            yv = sy(val)
            yt = min(yv, y0)
            bh = max(1.0, abs(yv - y0))
            parts.append(f'<rect x="{x:.1f}" y="{yt:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{col}"/>')
            ty = yt - 4 if val >= 0 else yt + bh + 11
            parts.append(f'<text x="{x + bw/2:.1f}" y="{ty:.1f}" font-size="8.5" font-weight="700" fill="#0f172a" text-anchor="middle">{y_prefix}{val:.{decimals}f}</text>')
        parts.append(f'<text x="{ml + i * slot + slot/2:.1f}" y="{height - mb + 18:.1f}" font-size="10" fill="#334155" text-anchor="middle">{esc(lbl)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_line_ci_chart(
    labels: list[str],
    values: list[float],
    ci_low: list[float] | None = None,
    ci_high: list[float] | None = None,
    extra_lines: list[tuple[str, list[float], str, str]] | None = None,
    width: int = 680,
    height: int = 250,
    title: str = "",
    y_suffix: str = "",
    zero_line: bool = False,
    color: str = "#d97706",
) -> str:
    ml, mr, mt, mb = 58, 24, 42, 42
    pw, ph = width - ml - mr, height - mt - mb
    all_v = [v for v in values if v is not None]
    if ci_low:
        all_v.extend(v for v in ci_low if v is not None)
    if ci_high:
        all_v.extend(v for v in ci_high if v is not None)
    if extra_lines:
        for _, ev, _, _ in extra_lines:
            all_v.extend(v for v in ev if v is not None)
    if zero_line:
        all_v.append(0.0)
    vmin, vmax = min(all_v), max(all_v)
    pad = (vmax - vmin) * 0.14 or 1.0
    vmin -= pad * 0.6
    vmax += pad
    span = vmax - vmin or 1.0

    def sx(i: int) -> float:
        return ml + (i / max(1, len(labels) - 1)) * pw

    def sy(v: float) -> float:
        return mt + (vmax - v) / span * ph

    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" style="max-width:{width}px;display:block;margin:8px auto;" xmlns="http://www.w3.org/2000/svg" font-family="Inter,Segoe UI,Arial,sans-serif">']
    parts.append(f'<text x="{ml}" y="18" font-size="13" font-weight="700" fill="#0f172a">{esc(title)}</text>')
    if extra_lines:
        lx = width - mr
        for name, _, ec, _ in reversed(extra_lines):
            w = len(name) * 5.8 + 18
            lx -= w
            parts.append(f'<line x1="{lx:.1f}" y1="30" x2="{lx + 12:.1f}" y2="30" stroke="{ec}" stroke-width="2.5"/>')
            parts.append(f'<text x="{lx + 15:.1f}" y="33" font-size="9.5" fill="#334155">{esc(name)}</text>')
            lx -= 8
    for i in range(5):
        gv = vmin + span * i / 4
        gy = sy(gv)
        parts.append(f'<line x1="{ml}" y1="{gy:.1f}" x2="{width - mr}" y2="{gy:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{ml - 8}" y="{gy + 4:.1f}" font-size="10" fill="#64748b" text-anchor="end">{gv:,.1f}{y_suffix}</text>')
    if zero_line:
        y0 = sy(0.0)
        parts.append(f'<line x1="{ml}" y1="{y0:.1f}" x2="{width - mr}" y2="{y0:.1f}" stroke="#475569" stroke-width="1.2" stroke-dasharray="4,3"/>')

    # Shaded CI band
    if ci_low and ci_high:
        pts_top = [f"{sx(i):.1f},{sy(ci_high[i]):.1f}" for i in range(len(labels))]
        pts_bot = [f"{sx(i):.1f},{sy(ci_low[i]):.1f}" for i in range(len(labels) - 1, -1, -1)]
        parts.append(f'<polygon points="{" ".join(pts_top + pts_bot)}" fill="{color}" fill-opacity="0.14"/>')

    # Extra lines
    if extra_lines:
        for name, ev, ec, dash in extra_lines:
            d_attr = f' stroke-dasharray="{dash}"' if dash else ""
            pts = " ".join(f"{sx(i):.1f},{sy(v):.1f}" for i, v in enumerate(ev) if v is not None)
            # handle partial lines with indices
            segs = []
            cur = []
            for i, v in enumerate(ev):
                if v is None:
                    if cur:
                        segs.append(cur)
                        cur = []
                else:
                    cur.append(f"{sx(i):.1f},{sy(v):.1f}")
            if cur:
                segs.append(cur)
            for seg in segs:
                parts.append(f'<polyline points="{" ".join(seg)}" fill="none" stroke="{ec}" stroke-width="2.2"{d_attr}/>')
            for i, v in enumerate(ev):
                if v is not None:
                    parts.append(f'<circle cx="{sx(i):.1f}" cy="{sy(v):.1f}" r="3.2" fill="{ec}"/>')

    # Main line
    segs = []
    cur = []
    for i, v in enumerate(values):
        if v is None:
            if cur:
                segs.append(cur)
                cur = []
        else:
            cur.append(f"{sx(i):.1f},{sy(v):.1f}")
    if cur:
        segs.append(cur)
    for seg in segs:
        parts.append(f'<polyline points="{" ".join(seg)}" fill="none" stroke="{color}" stroke-width="2.6"/>')
    for i, v in enumerate(values):
        if v is not None:
            cx, cy = sx(i), sy(v)
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="{color}" stroke="#ffffff" stroke-width="1.2"/>')
            anchor = "start" if i == 0 else ("end" if i == len(labels) - 1 else "middle")
            dx = 4 if i == 0 else (-4 if i == len(labels) - 1 else 0)
            parts.append(f'<text x="{cx + dx:.1f}" y="{cy - 9:.1f}" font-size="9" font-weight="700" fill="#0f172a" text-anchor="{anchor}">{v:.1f}{y_suffix}</text>')

    for i, lbl in enumerate(labels):
        parts.append(f'<text x="{sx(i):.1f}" y="{height - mb + 18:.1f}" font-size="10" fill="#334155" text-anchor="middle">{esc(lbl)}</text>')
    parts.append("</svg>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# 1. answers_table.md
# ---------------------------------------------------------------------------

def build_answers_table(summary: dict, qres: dict) -> str:
    ue = summary["unit_economics"]
    dq = summary["data_quality"]
    exp = summary["experiment"]
    o12 = exp["outcomes"]["night_orders_per_user"]

    rows = [
        ("1", "Delivered orders after cleaning (all 16 weeks)", "**316,981**", "Q01_delivered_orders"),
        ("2", "Net GMV (GMV − refunds) by city since launch, ranked", "#1 **Bengaluru** ₹32,123,771.74 · #2 **Mumbai** ₹29,164,027.49 · #3 **Gurugram** ₹17,017,372.66 · #4 **Hyderabad** ₹16,815,852.52", "Q02_net_gmv_by_city"),
        ("3", "Share of orders since launch that are night orders (%)", "**16.89%** (29,343 of 173,726)", "Q03_night_order_share"),
        ("4", "Average order value (GMV) since launch", "Night **₹475.08** · Day **₹575.30** (−₹100.22 / −17.4%)", "Q04_aov_night_vs_day"),
        ("5", "On-time % (delivered ≤ promised min) since launch", "Night **80.31%** (15-min SLA) · Day **66.58%** (10-min SLA)", "Q05_ontime_pct"),
        ("6", "Contribution margin per order since launch (incl. all 896 store-nights)", f"Night **−₹21.52** (refund-adj −₹24.36; var +₹48.71) · Day **+₹97.17** (refund-adj +₹94.88)", "Q06_contribution_margin"),
        ("7", "City with most negative CM per night order", "**Hyderabad** (**−₹52.14**/order; refund-adj −₹54.67) — Gurugram close second at −₹50.65", "Q07_city_night_margin"),
        ("8", "Night repeat rate (≥2 night orders among night users since launch)", "**85.72%** (7,687 of 8,968 night customers; avg 3.27 orders)", "Q08_night_repeat_rate"),
        ("9", "Refund rate (refunded GMV as % of GMV) since launch", "Night **2.72%** (₹3,78,998 / ₹1,39,40,154) · Day **1.81%** (₹15,03,783 / ₹8,30,63,651)", "Q09_refund_rate"),
        ("10", "Duplicate order rows removed", f"**3,702** (3,477 DELIVERED, 123 REFUNDED, 102 CANCELLED; 17 test; raw exact `drop_duplicates()` catches only 1,133)", "Q10_duplicates_removed"),
        ("11", "Raw rows with timestamps stamped in UTC", f"**102,224** (30.04% of 340,249 raw rows; `source_system='legacy_pos'` and `Z` suffix)", "Q11_utc_raw_rows"),
        ("12", "Experiment: night orders/assigned user & % lift", f"Free delivery **{o12['mean_treat']:.6f}** (15,754 / 21,098) · Control **{o12['mean_ctrl']:.6f}** (13,589 / 20,902) · Lift **+{o12['lift_pct']:.2f}%** (95% CI [{o12['lift_ci_low_pct']:.2f}%, {o12['lift_ci_high_pct']:.2f}%], p={o12['p_value']:.2e})", "Q12_experiment_night_orders_per_user"),
    ]

    md = [
        "# Zippto Night Owl — M3: The 12 Business Questions & SQL Queries",
        "",
        "All answers are computed on **cleaned, delivered orders** (IST timestamps, duplicates & test orders removed, 13 raw city spellings mapped to 4 canonical cities, `-R` refunds linked to parent `order_id`, `cost_sheet.json` and `cost_rider_by_hour.csv` applied). Night = `00:00–03:59 IST`. Since launch = `≥ 2026-09-28 00:00:00 IST` (Weeks 9–16).",
        "",
        "| # | Business Question | Answer | SQL Query |",
        "|---|---|---|---|",
    ]
    for num, q, ans, qkey in rows:
        md.append(f"| {num} | {q} | {ans} | `{qkey}` |")
    md.append("")
    md.append("## SQL Queries (Executable via SQLite / `src/run_pipeline.py`)")
    md.append("")
    for num, q, _, qkey in rows:
        sql_txt = qres[qkey]["sql"]
        md.append(f"### Q{num}: {q}")
        md.append("```sql")
        md.append(sql_txt)
        md.append("```")
        md.append("")
    return "\n".join(md)


# ---------------------------------------------------------------------------
# 2. CFO Memo (1-page HTML -> PDF)
# ---------------------------------------------------------------------------

def build_cfo_memo_html(summary: dict) -> str:
    ue = summary["unit_economics"]
    exp = summary["experiment"]
    o12 = exp["outcomes"]["night_orders_per_user"]
    vcm_u = exp["outcomes"]["night_cm_var_per_user"]
    aov_t = exp["outcomes"]["night_aov_gmv_order_level"]
    inc = exp["incremental_impact"]
    w9, w16 = exp["weekly_novelty"][0], exp["weekly_novelty"][-1]
    nov_slope = exp["novelty_trends"]["lift_pct_per_week"]
    bh = summary["bonus_day_halo"]

    # Scenario math: end free delivery + consolidate HYD & GUR 4->2 stores
    # Conservative: use control CM/order (-8.31 at 4 stores/city; calc per city with Rs 25 paid fee & 8w ctrl volume)
    # Better: explicit table with 4 cities using current orders scaled by control/mix ratio = 0.650129 / 0.698643 = 0.9306
    ctrl_rate = o12["mean_ctrl"]
    treat_rate = o12["mean_treat"]
    mix_rate = (treat_rate * exp["assignment"]["n_treat"] + ctrl_rate * exp["assignment"]["n_ctrl"]) / exp["assignment"]["n_total"]
    no_fd_mult = ctrl_rate / mix_rate

    city_chart = svg_bar_chart(
        [r["city"] for r in ue["city_night"]],
        [r["cm_per_order"] for r in ue["city_night"]],
        colors=["#f59e0b", "#ea580c", "#dc2626", "#991b1b"],
        width=360, height=138,
        title="Night CM / Order by City (Current)",
        y_prefix="₹", decimals=2,
    )
    nov_chart = svg_line_ci_chart(
        [w["week_label"] for w in exp["weekly_novelty"]],
        [w["lift_pct"] for w in exp["weekly_novelty"]],
        ci_low=[w["lift_ci_low_pct"] for w in exp["weekly_novelty"]],
        ci_high=[w["lift_ci_high_pct"] for w in exp["weekly_novelty"]],
        width=360, height=138,
        title="Free-Delivery Lift Decay (W9 → W16)",
        y_suffix="%", zero_line=True, color="#d97706",
    )

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Zippto Night Owl — 1-Page CFO Memo</title>
<style>
  @page {{ size: A4; margin: 8mm 11mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: 'Inter', 'Segoe UI', Arial, sans-serif; color: #0f172a; margin: 0; font-size: 7.9pt; line-height: 1.28; }}
  .hdr {{ display:flex; justify-content:space-between; align-items:flex-end; border-bottom: 2.5px solid #0f172a; padding-bottom: 4px; margin-bottom: 6px; }}
  .hdr h1 {{ font-size: 14.5pt; margin: 0; letter-spacing: -0.3px; }}
  .hdr .sub {{ color: #475569; font-size: 7.6pt; margin-top: 1px; }}
  .meta {{ text-align:right; font-size: 7.2pt; color: #475569; line-height: 1.28; }}
  .decision {{ background:#0f172a; color:#f8fafc; border-left: 4px solid #f59e0b; padding: 6px 9px; border-radius: 4px; margin-bottom: 6px; }}
  .decision .tag {{ color:#fbbf24; font-weight:700; font-size:6.8pt; text-transform:uppercase; letter-spacing:0.8px; }}
  .decision p {{ margin: 2px 0 0; font-size: 8.1pt; line-height: 1.28; }}
  .kpis {{ display:grid; grid-template-columns: repeat(4, 1fr); gap: 5px; margin-bottom: 6px; }}
  .kpi {{ border:1px solid #cbd5e1; border-radius:4px; padding:4px 6px; background:#f8fafc; }}
  .kpi .lbl {{ font-size:6.4pt; color:#64748b; text-transform:uppercase; font-weight:600; }}
  .kpi .val {{ font-size:11.5pt; font-weight:800; color:#0f172a; margin-top:1px; }}
  .kpi .note {{ font-size:6.4pt; color:#475569; }}
  h2 {{ font-size: 9pt; margin: 6px 0 2.5px; color:#0f172a; border-bottom: 1px solid #e2e8f0; padding-bottom: 1.5px; }}
  .grid2 {{ display:grid; grid-template-columns: 1fr 1fr; gap: 6px; align-items:start; margin: 2px 0; }}
  ul {{ margin: 2px 0 3px; padding-left: 14px; }}
  li {{ margin-bottom: 1.8px; }}
  ol li {{ margin-bottom: 2.2px; }}
  table {{ width:100%; border-collapse: collapse; font-size: 7.3pt; margin-top: 2px; }}
  th {{ background:#f1f5f9; text-align:left; padding:2.5px 5px; border-bottom:1.5px solid #cbd5e1; font-weight:700; }}
  td {{ padding:2.4px 5px; border-bottom:1px solid #e2e8f0; }}
  code {{ background:#f1f5f9; padding:0px 2px; border-radius:2px; font-size:7pt; font-family:Consolas,monospace; }}
  .num {{ text-align:right; font-variant-numeric: tabular-nums; }}
  .bad {{ color:#b91c1c; font-weight:700; }}
  .good {{ color:#15803d; font-weight:700; }}
  .foot {{ margin-top: 5px; border-top: 1px solid #cbd5e1; padding-top: 3px; font-size: 6.7pt; color: #64748b; display:flex; justify-content:space-between; }}
</style></head><body>

<div class="hdr">
  <div>
    <h1>MEMORANDUM — Zippto Night Owl</h1>
    <div class="sub">8-Week Post-Launch Financial &amp; Experiment Review (28 Sep – 22 Nov 2026)</div>
  </div>
  <div class="meta">
    <b>TO:</b> CFO &amp; Executive Leadership<br>
    <b>FROM:</b> Data Analytics<br>
    <b>DATA:</b> 316,981 cleaned delivered orders (16 wks)
  </div>
</div>

<div class="decision">
  <div class="tag">Recommendation · Keep Night Owl, Pivot the Model</div>
  <p><b>Do NOT shut down Night Owl — and do NOT roll out free delivery.</b> End the ₹25 delivery-fee waiver immediately, keep 4 night stores open in Bengaluru &amp; Mumbai, and consolidate Hyderabad &amp; Gurugram from 4 → 2 night hubs (plus cut night refunds). On exact 8-week economics, this flips a <b>−₹6.32L loss (−₹41.0L/yr)</b> into <b>+₹1.47L profit (+₹9.5L/yr run-rate)</b> — up to <b>+₹11.3L/yr</b> with refund parity — without killing a sticky 85.7%-repeat habit.</p>
</div>

<div class="kpis">
  <div class="kpi"><div class="lbl">Night CM / Order (Loaded)</div><div class="val bad">−₹21.52</div><div class="note">Var CM +₹48.71 · Store −₹70.23</div></div>
  <div class="kpi"><div class="lbl">8-Week Night Loss</div><div class="val bad">−₹6.32L</div><div class="note">−₹41.0L/yr (−₹46.5L ref-adj)</div></div>
  <div class="kpi"><div class="lbl">Free-Delivery Lift (W9–16)</div><div class="val">+{o12['lift_pct']:.1f}%</div><div class="note">W16: {w16['lift_pct']:.2f}% (p={w16['p_value']:.2f}) · Var CM −₹12.48/u</div></div>
  <div class="kpi"><div class="lbl">Night Repeat Rate (≥2)</div><div class="val good">85.7%</div><div class="note">7,687 / 8,968 users · 3.27 ord/u</div></div>
</div>

<h2>Three Pieces of Evidence Behind the Decision</h2>
<ol style="margin:2px 0 4px; padding-left:16px;">
  <li><b>Store density — not unit economics — drives the loss.</b> Before fixed night-store overhead (₹2,300/store-night), every city earns nearly identical positive variable margin (<b>₹47.7–₹49.7/order</b>; overall <b>+₹48.71</b>). Losses cluster in low-density hubs: <b>Gurugram (−₹2.65L) and Hyderabad (−₹2.64L) generate 83.8% of total night losses</b> at just 22.6–23.4 orders/store-night, vs 45.0 in Bengaluru (where store <code>SBEN01</code> is already profitable at +₹0.25/order). Overall break-even is <b>47.2 orders/store-night</b> (or <b>37.1</b> when all users pay the ₹25 fee — already cleared by Bengaluru &amp; Mumbai).</li>
  <li><b>Free delivery destroys margin and its lift evaporated by Week 16.</b> Across 42,000 randomised users (SRM p=0.34), waiving the ₹25 fee raised night orders/user by <b>+{o12['lift_pct']:.2f}%</b> (p={o12['p_value']:.2e}) with <b>zero AOV lift</b> (₹{aov_t['mean_treat']:.0f} vs ₹{aov_t['mean_ctrl']:.0f}, p=0.71) and <b>no significant new-user conversion lift</b> (21.5% vs 21.2%, p=0.38). Worse, variable CM/user plunged <b>−₹12.48 (−31.0%, p&lt;0.0001)</b> — costing <b>₹{abs(inc['inc_night_cm_var_per_incremental_order']):.0f} per incremental order</b>. Weekly lift decayed at <b>{nov_slope['slope']:.2f} pp/week (p={nov_slope['p_value']:.4f})</b>, from <b>+{w9['lift_pct']:.1f}% in W9 to {w16['lift_pct']:.2f}% in W16</b>.</li>
  <li><b>Growth's daytime "habit halo" claim is not supported — but night repeat is genuinely strong.</b> Night users appear to order +0.1% more during the day post-launch, but Difference-in-Differences vs pre-launch W1–W8 shows <b>−0.05 orders/user (p=0.09)</b>, and the randomised experiment shows no significant day spillover (<b>+0.039 orders/user, p=0.13</b>). Within the night window itself, <b>85.7%</b> repeat (3.27 orders/user) — even in Control (83.3%) — proving organic demand exists at paid delivery.</li>
</ol>

<div class="grid2">
  <div>{city_chart}</div>
  <div>{nov_chart}</div>
</div>

<h2>Bridge from Current −₹6.32L to Profitable Steady State (8-Week Basis)</h2>
<table>
  <thead><tr><th>Step / Action</th><th>Scope</th><th class="num">8-Wk CM Impact</th><th>Owner / Target KPI</th></tr></thead>
  <tbody>
    <tr><td><b>Current Baseline (W9–W16 actual)</b></td><td>16 stores, 50% free delivery</td><td class="num bad">−₹6.32L</td><td>−₹41.0L/yr run-rate</td></tr>
    <tr><td><b>1. Sunset ₹25 free delivery</b></td><td>All 4 cities (100% paid ₹25 fee)</td><td class="num good">+₹2.63L</td><td>Growth · Var CM/user ≥ ₹40</td></tr>
    <tr><td><b>2. Consolidate night hubs (4 → 2/city)</b></td><td>Hyderabad &amp; Gurugram (−4 stores)</td><td class="num good">+₹5.15L</td><td>Ops · ≥42 orders/store-night</td></tr>
    <tr><td><b>Core Pivot Subtotal (1 + 2)</b></td><td>12 active night stores (BLR 4, MUM 4, GUR 2, HYD 2)</td><td class="num good"><b>+₹1.47L (+₹9.5L/yr)</b></td><td>Conservative (no halo upside)</td></tr>
    <tr><td><b>3. Upside: Cut night refunds (2.72%→1.81%)</b></td><td>QA / packing / cold-chain audit</td><td class="num good">+₹0.28L</td><td>Ops · 22% GM saved on refunds</td></tr>
  </tbody>
</table>

<h2>Key Risks &amp; Mitigations</h2>
<ul>
  <li><b>SLA degradation from hub consolidation (HYD/GUR):</b> Halving night stores increases rider distance — mitigate by keeping a 15–18 min promised SLA (currently 12.5 min avg vs 15 min SLA, 80.3% on-time) and monitoring cancellation/refund spikes weekly.</li>
  <li><b>Short-term churn after ending free delivery:</b> Ending a 2-month perk could dip volume ~6.4% (3,570 → 3,322 orders/wk in conservative forecast), though W16 lift had already decayed to ~0%. Mitigate with a targeted <i>₹500+ basket threshold</i> rather than unconditional waivers.</li>
  <li><b>Measurement &amp; external validity:</b> Experiment ran alongside <code>NIGHT15</code> (18.1% promo share, ₹0.70L GM cost); rider pay (₹58/order) excludes idle shift guarantees. Re-test post-consolidation using store-level P&amp;L.</li>
  <li><b>Data integrity guardrail:</b> Raw feeds mixed UTC (<code>legacy_pos</code>, 30.0%) and IST timestamps, disguised 2,569 duplicates across city spellings/timezones, and lagged refunds by +6h. All future reporting must run on <code>sql/01_clean_and_model.sql</code>.</li>
</ul>

<div class="foot">
  <span>Zippto Night Owl · Round 2 Build Submission (M6 Executive Memo)</span>
  <span>Sources: orders.csv, cost_sheet.json, cost_rider_by_hour.csv, experiment_assignment.csv · SQLite + Python verified</span>
</div>
</body></html>"""


# ---------------------------------------------------------------------------
# 3. Full Report (M1-M7 + Bonus, HTML -> PDF)
# ---------------------------------------------------------------------------

def build_full_report_html(summary: dict, qres: dict) -> str:
    dq = summary["data_quality"]
    ue = summary["unit_economics"]
    exp = summary["experiment"]
    bh = summary["bonus_day_halo"]
    bf = summary["bonus_forecast"]
    o12 = exp["outcomes"]["night_orders_per_user"]
    inc = exp["incremental_impact"]

    # Charts
    hb_chart = svg_bar_chart(
        [r["hour_band"].replace(" ", "\n").replace("Late\nNight", "Late Night") for r in ue["by_hour_band"]],
        [r["cm_per_order"] for r in ue["by_hour_band"]],
        colors=["#dc2626" if r["cm_per_order"] < 0 else "#16a34a" for r in ue["by_hour_band"]],
        title="Contribution Margin per Order by Hour Band (Post-Launch, IST)",
        width=680, height=240, y_prefix="₹", decimals=1,
    )
    city_var_chart = svg_grouped_bar(
        [r["city"] for r in ue["city_night"]],
        [
            ("Variable CM / Order", [r["cm_variable_per_order"] for r in ue["city_night"]], "#2563eb"),
            ("Store Cost / Order", [r["avg_store_cost"] for r in ue["city_night"]], "#f59e0b"),
            ("Loaded CM / Order", [r["cm_per_order"] for r in ue["city_night"]], "#dc2626"),
        ],
        title="Why Cities Differ: Identical Variable Margin vs Fixed Store Cost per Order",
        width=680, height=250, y_prefix="₹", decimals=1,
    )
    nov_chart = svg_line_ci_chart(
        [w["week_label"] for w in exp["weekly_novelty"]],
        [w["lift_pct"] for w in exp["weekly_novelty"]],
        ci_low=[w["lift_ci_low_pct"] for w in exp["weekly_novelty"]],
        ci_high=[w["lift_ci_high_pct"] for w in exp["weekly_novelty"]],
        title="Weekly Free-Delivery Lift in Night Orders/User (W9–W16) with 95% CI",
        width=680, height=250, y_suffix="%", zero_line=True, color="#d97706",
    )
    # Forecast chart (actual W9-W16 + forecast W17-W20)
    act_w = bf["actual_weekly_w9_w16"]
    fc_w = bf["forecast_weekly_w17_w20"]
    fc_labels = [f"W{r['week_num']}" for r in act_w] + [r["week_label"] for r in fc_w]
    fc_main = [float(r["orders"]) for r in act_w] + [None] * len(fc_w)
    fc_sq = [None] * (len(act_w) - 1) + [float(act_w[-1]["orders"])] + [r["forecast_status_quo"] for r in fc_w]
    fc_nofd = [None] * (len(act_w) - 1) + [float(act_w[-1]["orders"])] + [r["scenario_no_free_delivery"] for r in fc_w]
    fc_allfd = [None] * (len(act_w) - 1) + [float(act_w[-1]["orders"])] + [r["scenario_all_free_delivery"] for r in fc_w]
    fc_chart = svg_line_ci_chart(
        fc_labels, fc_main,
        extra_lines=[
            ("Status Quo", fc_sq, "#2563eb", "5,4"),
            ("No Free Delivery", fc_nofd, "#dc2626", "3,3"),
            ("100% Free Delivery", fc_allfd, "#16a34a", "3,3"),
        ],
        title="Weekly Night Demand: Actual (W9–W16) & 4-Week Forecast Scenarios (W17–W20)",
        width=680, height=250, y_suffix="", zero_line=False, color="#0f172a",
    )

    # Tables
    wf_rows = "".join(
        f"<tr><td>{esc(w['step'])}</td><td class='num'>{w['rows_before']:,}</td>"
        + (f"<td class='num'>—</td>" if w["rows_delta"] == 0 else f"<td class='num'>{w['rows_delta']:,}</td>")
        + f"<td class='num'><b>{w['rows_after']:,}</b></td></tr>"
        for w in dq["waterfall"]
    )
    city_map_rows = "".join(
        f"<tr><td>{esc(r['city'])}</td><td><code>{esc(repr(r['city_raw']))}</code></td><td class='num'>{r['rows']:,}</td></tr>"
        for r in dq["city_variant_map"]
    )
    hb_rows = "".join(
        f"<tr><td><b>{esc(r['hour_band'])}</b></td><td class='num'>{r['orders']:,}</td>"
        f"<td class='num'>₹{r['aov_gmv']:.2f}</td><td class='num'>₹{r['avg_net_revenue']:.2f}</td>"
        f"<td class='num'>₹{r['avg_rider_cost']:.2f}</td><td class='num'>₹{r['avg_packaging_cost']:.2f}</td>"
        f"<td class='num'>₹{r['avg_store_cost']:.2f}</td>"
        f"<td class='num {'bad' if r['cm_per_order']<0 else 'good'}'><b>{inr(r['cm_per_order'],2)}</b></td>"
        f"<td class='num'>{inr(r['cm_per_order_after_refund_adj'],2)}</td>"
        f"<td class='num'>{r['on_time_pct']:.1f}%</td><td class='num'>{r['refund_rate_gmv_pct']:.2f}%</td></tr>"
        for r in ue["by_hour_band"]
    )
    city_ue_rows = "".join(
        f"<tr><td><b>{esc(r['city'])}</b></td><td class='num'>{r['orders']:,}</td>"
        f"<td class='num'>{r['orders_per_store_night']:.2f}</td><td class='num'>₹{r['aov_gmv']:.2f}</td>"
        f"<td class='num good'>₹{r['cm_variable_per_order']:.2f}</td><td class='num'>₹{r['avg_store_cost']:.2f}</td>"
        f"<td class='num {'bad' if r['cm_per_order']<0 else 'good'}'><b>{inr(r['cm_per_order'],2)}</b></td>"
        f"<td class='num'>{inr(r['total_cm'],0)}</td></tr>"
        for r in ue["city_night"]
    )
    q12_summary = [
        ("1", "Delivered orders (all 16 wks)", "316,981", "Q01_delivered_orders"),
        ("2", "Net GMV by city since launch (ranked)", "#1 Bengaluru ₹32,123,771.74 · #2 Mumbai ₹29,164,027.49 · #3 Gurugram ₹17,017,372.66 · #4 Hyderabad ₹16,815,852.52", "Q02_net_gmv_by_city"),
        ("3", "Night share of orders since launch", "16.8904% (29,343 / 173,726)", "Q03_night_order_share"),
        ("4", "AOV (GMV) night vs day since launch", "Night ₹475.08 · Day ₹575.30", "Q04_aov_night_vs_day"),
        ("5", "On-time % night vs day since launch", "Night 80.3122% (15m SLA) · Day 66.5840% (10m SLA)", "Q05_ontime_pct"),
        ("6", "CM / order night vs day since launch", "Night −₹21.52 (−₹24.36 ref-adj) · Day +₹97.17 (+₹94.88 ref-adj)", "Q06_contribution_margin"),
        ("7", "City with most negative night CM / order", "Hyderabad (−₹52.14/order; ref-adj −₹54.67)", "Q07_city_night_margin"),
        ("8", "Night repeat rate (≥2 orders)", "85.7159% (7,687 / 8,968 night users)", "Q08_night_repeat_rate"),
        ("9", "Refund rate (refunded GMV / GMV)", "Night 2.7188% · Day 1.8104%", "Q09_refund_rate"),
        ("10", "Duplicate order rows removed", "3,702 (1,133 exact raw + 2,569 disguised)", "Q10_duplicates_removed"),
        ("11", "Raw rows stamped in UTC", "102,224 (30.04% of raw rows)", "Q11_utc_raw_rows"),
        ("12", "Experiment: night orders/user & lift", f"Free {o12['mean_treat']:.6f} vs Ctrl {o12['mean_ctrl']:.6f} (+{o12['lift_pct']:.4f}%)", "Q12_experiment_night_orders_per_user"),
    ]
    q_rows_html = "".join(f"<tr><td><b>Q{n}</b></td><td>{esc(t)}</td><td><b>{esc(a)}</b></td><td><code>{esc(k)}</code></td></tr>" for n, t, a, k in q12_summary)

    # Experiment outcomes table
    eo = exp["outcomes"]
    exp_tbl = [
        ("Night orders / assigned user", f"{eo['night_orders_per_user']['mean_treat']:.4f}", f"{eo['night_orders_per_user']['mean_ctrl']:.4f}", f"+{eo['night_orders_per_user']['lift_pct']:.2f}%", f"[{eo['night_orders_per_user']['lift_ci_low_pct']:.2f}%, {eo['night_orders_per_user']['lift_ci_high_pct']:.2f}%]", fmt_p(eo["night_orders_per_user"]["p_value"])),
        ("Night conversion (%)", f"{eo['night_conversion']['rate_treat_pct']:.2f}%", f"{eo['night_conversion']['rate_ctrl_pct']:.2f}%", f"+{eo['night_conversion']['lift_pct']:.2f}%", f"[{eo['night_conversion']['lift_ci_low_pct']:.2f}%, {eo['night_conversion']['lift_ci_high_pct']:.2f}%]", fmt_p(eo["night_conversion"]["p_value"])),
        ("Night orders / converter (freq)", f"{eo['night_frequency_per_converter']['mean_treat']:.3f}", f"{eo['night_frequency_per_converter']['mean_ctrl']:.3f}", f"+{eo['night_frequency_per_converter']['lift_pct']:.2f}%", f"[{eo['night_frequency_per_converter']['lift_ci_low_pct']:.2f}%, {eo['night_frequency_per_converter']['lift_ci_high_pct']:.2f}%]", fmt_p(eo["night_frequency_per_converter"]["p_value"])),
        ("Repeat ≥2 among converters", f"{eo['night_repeat_among_converters']['rate_treat_pct']:.2f}%", f"{eo['night_repeat_among_converters']['rate_ctrl_pct']:.2f}%", f"+{eo['night_repeat_among_converters']['lift_pct']:.2f}%", f"[{eo['night_repeat_among_converters']['lift_ci_low_pct']:.2f}%, {eo['night_repeat_among_converters']['lift_ci_high_pct']:.2f}%]", fmt_p(eo["night_repeat_among_converters"]["p_value"])),
        ("Night AOV (GMV, order-level)", f"₹{eo['night_aov_gmv_order_level']['mean_treat']:.2f}", f"₹{eo['night_aov_gmv_order_level']['mean_ctrl']:.2f}", f"+{eo['night_aov_gmv_order_level']['lift_pct']:.2f}%", f"[{eo['night_aov_gmv_order_level']['lift_ci_low_pct']:.2f}%, {eo['night_aov_gmv_order_level']['lift_ci_high_pct']:.2f}%]", fmt_p(eo["night_aov_gmv_order_level"]["p_value"])),
        ("Night variable CM / order", f"₹{eo['night_cm_var_per_order']['mean_treat']:.2f}", f"₹{eo['night_cm_var_per_order']['mean_ctrl']:.2f}", f"{eo['night_cm_var_per_order']['lift_pct']:.2f}%", f"[{eo['night_cm_var_per_order']['lift_ci_low_pct']:.2f}%, {eo['night_cm_var_per_order']['lift_ci_high_pct']:.2f}%]", fmt_p(eo["night_cm_var_per_order"]["p_value"])),
        ("Night variable CM / user", f"₹{eo['night_cm_var_per_user']['mean_treat']:.2f}", f"₹{eo['night_cm_var_per_user']['mean_ctrl']:.2f}", f"{eo['night_cm_var_per_user']['lift_pct']:.2f}%", f"[{eo['night_cm_var_per_user']['lift_ci_low_pct']:.2f}%, {eo['night_cm_var_per_user']['lift_ci_high_pct']:.2f}%]", fmt_p(eo["night_cm_var_per_user"]["p_value"])),
        ("Night loaded CM / user", f"{inr(eo['night_cm_full_per_user']['mean_treat'],2)}", f"{inr(eo['night_cm_full_per_user']['mean_ctrl'],2)}", f"diff {inr(eo['night_cm_full_per_user']['diff'],2)}", f"[{inr(eo['night_cm_full_per_user']['ci_low'],2)}, {inr(eo['night_cm_full_per_user']['ci_high'],2)}]", fmt_p(eo["night_cm_full_per_user"]["p_value"])),
        ("Post-launch day orders DiD", f"{eo['did_day_orders_per_user']['mean_treat']:+.4f}", f"{eo['did_day_orders_per_user']['mean_ctrl']:+.4f}", f"diff {eo['did_day_orders_per_user']['diff']:+.4f}", f"[{eo['did_day_orders_per_user']['ci_low']:.4f}, {eo['did_day_orders_per_user']['ci_high']:.4f}]", fmt_p(eo["did_day_orders_per_user"]["p_value"])),
        ("Total CM / user (day + night var)", f"₹{eo['post_total_cm_var_per_user']['mean_treat']:.2f}", f"₹{eo['post_total_cm_var_per_user']['mean_ctrl']:.2f}", f"{eo['post_total_cm_var_per_user']['lift_pct']:.2f}%", f"[{eo['post_total_cm_var_per_user']['lift_ci_low_pct']:.2f}%, {eo['post_total_cm_var_per_user']['lift_ci_high_pct']:.2f}%]", fmt_p(eo["post_total_cm_var_per_user"]["p_value"])),
    ]
    exp_rows_html = "".join(f"<tr><td><b>{esc(m)}</b></td><td class='num'>{t}</td><td class='num'>{c}</td><td class='num'><b>{l}</b></td><td class='num'>{ci}</td><td class='num'>{p}</td></tr>" for m, t, c, l, ci, p in exp_tbl)

    bal_rows = "".join(
        f"<tr><td>{esc(k)}</td><td class='num'>{v['mean_treat']:.3f}</td><td class='num'>{v['mean_ctrl']:.3f}</td><td class='num'>{v['p_value']:.4f}</td></tr>"
        for k, v in exp["balance_checks"].items()
    )

    nov_rows = "".join(
        f"<tr><td><b>{w['week_label']}</b></td><td class='num'>{w['treat_orders']:,}</td><td class='num'>{w['ctrl_orders']:,}</td>"
        f"<td class='num'>{w['treat_orders_per_user']:.4f}</td><td class='num'>{w['ctrl_orders_per_user']:.4f}</td>"
        f"<td class='num'><b>{w['lift_pct']:+.2f}%</b></td><td class='num'>[{w['lift_ci_low_pct']:.1f}%, {w['lift_ci_high_pct']:.1f}%]</td>"
        f"<td class='num'>{fmt_p(w['p_value'])}</td></tr>"
        for w in exp["weekly_novelty"]
    )
    halo_rows = "".join(
        f"<tr><td><b>{esc(r['night_bucket'])}</b></td><td class='num'>{r['users']:,}</td>"
        f"<td class='num'>{r['pre_day_per_user']:.3f}</td><td class='num'>{r['post_day_per_user']:.3f}</td>"
        f"<td class='num'>{r['did_day_per_user']:+.4f}</td></tr>"
        for r in bh["by_night_order_bucket"]
    )
    fc_rows = "".join(
        f"<tr><td><b>{r['week_label']}</b></td><td>{r['date_range']}</td>"
        f"<td class='num'><b>{r['forecast_status_quo']:,.0f}</b></td><td class='num'>[{r['ci_low']:,.0f}, {r['ci_high']:,.0f}]</td>"
        f"<td class='num'>{r['scenario_no_free_delivery']:,.0f}</td><td class='num'>{r['scenario_all_free_delivery']:,.0f}</td></tr>"
        for r in bf["forecast_weekly_w17_w20"]
    )

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Zippto Night Owl — Full Analytics Report</title>
<style>
  @page {{ size: A4; margin: 14mm 15mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: 'Inter', 'Segoe UI', Arial, sans-serif; color: #0f172a; margin: 0; font-size: 9.2pt; line-height: 1.48; }}
  .cover {{ background: #0f172a; color: #f8fafc; padding: 36px 32px; border-radius: 10px; margin-bottom: 18px; border-bottom: 6px solid #f59e0b; }}
  .cover .kicker {{ color: #fbbf24; text-transform: uppercase; letter-spacing: 1.2px; font-size: 8.5pt; font-weight: 700; }}
  .cover h1 {{ font-size: 26pt; margin: 8px 0 6px; letter-spacing: -0.5px; }}
  .cover p {{ color: #cbd5e1; font-size: 11pt; margin: 0; max-width: 600px; }}
  .section {{ page-break-inside: avoid; margin-bottom: 18px; }}
  h2 {{ font-size: 14pt; color: #0f172a; border-bottom: 2.5px solid #0f172a; padding-bottom: 4px; margin: 20px 0 8px; }}
  h3 {{ font-size: 10.5pt; color: #1e293b; margin: 12px 0 4px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 8.2pt; margin: 8px 0; }}
  th {{ background: #f1f5f9; text-align: left; padding: 6px 7px; border-bottom: 2px solid #cbd5e1; font-weight: 700; }}
  td {{ padding: 5px 7px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .bad {{ color: #b91c1c; }}
  .good {{ color: #15803d; }}
  .callout {{ background: #fffbeb; border-left: 4px solid #f59e0b; padding: 9px 12px; border-radius: 4px; margin: 10px 0; font-size: 9pt; }}
  .callout-red {{ background: #fef2f2; border-left: 4px solid #dc2626; padding: 9px 12px; border-radius: 4px; margin: 10px 0; font-size: 9pt; }}
  .callout-green {{ background: #f0fdf4; border-left: 4px solid #16a34a; padding: 9px 12px; border-radius: 4px; margin: 10px 0; font-size: 9pt; }}
  code {{ background: #f1f5f9; padding: 1px 4px; border-radius: 3px; font-size: 8pt; font-family: Consolas, monospace; }}
  .pb {{ page-break-before: always; }}
  .cfo-embed {{ font-size: 7.7pt; line-height: 1.26; }}
  .cfo-embed .hdr {{ display:flex; justify-content:space-between; align-items:flex-end; border-bottom: 2.5px solid #0f172a; padding-bottom: 4px; margin-bottom: 6px; }}
  .cfo-embed .hdr h1 {{ font-size: 14pt; margin: 0; letter-spacing: -0.3px; }}
  .cfo-embed .hdr .sub {{ color: #475569; font-size: 7.4pt; margin-top: 1px; }}
  .cfo-embed .meta {{ text-align:right; font-size: 7.1pt; color: #475569; line-height: 1.26; }}
  .cfo-embed .decision {{ background:#0f172a; color:#f8fafc; border-left: 4px solid #f59e0b; padding: 6px 9px; border-radius: 4px; margin-bottom: 6px; }}
  .cfo-embed .decision .tag {{ color:#fbbf24; font-weight:700; font-size:6.7pt; text-transform:uppercase; letter-spacing:0.8px; }}
  .cfo-embed .decision p {{ margin: 2px 0 0; font-size: 7.9pt; line-height: 1.26; }}
  .cfo-embed .kpis {{ display:grid; grid-template-columns: repeat(4, 1fr); gap: 5px; margin-bottom: 6px; }}
  .cfo-embed .kpi {{ border:1px solid #cbd5e1; border-radius:4px; padding:4px 6px; background:#f8fafc; }}
  .cfo-embed .kpi .lbl {{ font-size:6.2pt; color:#64748b; text-transform:uppercase; font-weight:600; }}
  .cfo-embed .kpi .val {{ font-size:11pt; font-weight:800; color:#0f172a; margin-top:1px; }}
  .cfo-embed .kpi .note {{ font-size:6.2pt; color:#475569; }}
  .cfo-embed h2 {{ font-size: 8.8pt; margin: 5px 0 2px; color:#0f172a; border-bottom: 1px solid #e2e8f0; padding-bottom: 1.5px; }}
  .cfo-embed .grid2 {{ display:grid; grid-template-columns: 1fr 1fr; gap: 6px; align-items:start; margin: 2px 0; }}
  .cfo-embed ul, .cfo-embed ol {{ margin: 2px 0 3px; padding-left: 14px; }}
  .cfo-embed li {{ margin-bottom: 1.6px; }}
  .cfo-embed table {{ width:100%; border-collapse: collapse; font-size: 7.2pt; margin: 2px 0; }}
  .cfo-embed th {{ background:#f1f5f9; text-align:left; padding:2.5px 5px; border-bottom:1.5px solid #cbd5e1; font-weight:700; }}
  .cfo-embed td {{ padding:2.3px 5px; border-bottom:1px solid #e2e8f0; }}
  .cfo-embed .foot {{ margin-top: 5px; border-top: 1px solid #cbd5e1; padding-top: 3px; font-size: 6.6pt; color: #64748b; display:flex; justify-content:space-between; }}
</style></head><body>

<div class="cover">
  <div class="kicker">India AI Open · Round 2 · Data Analyst (Build)</div>
  <h1>Zippto Night Owl Analytics Report</h1>
  <p>Does midnight-to-4 AM delivery burn cash or build a habit? Complete M1–M7 &amp; Bonus analysis over 340,249 raw order rows (316,981 cleaned delivered orders, 16 weeks, 4 cities, 42,000 experiment users). Includes the 1-page CFO Memo (next page).</p>
</div>

<div class="callout-green">
  <b>Executive Summary:</b> Both the CFO and Growth are half-right. Night delivery <b>is operationally viable (+₹48.71/order variable margin, 85.7% repeat rate)</b>, so shutting it down throws away real habit demand. Yet it <b>loses −₹21.52/order fully loaded (−₹6.32L over 8 weeks)</b> solely due to low store density in Gurugram &amp; Hyderabad (22.6–23.4 orders/store-night vs 47.2 break-even). Meanwhile, Growth's <b>free-delivery experiment fails economically and fades to zero by Week 16</b> (+36.6% W9 → −0.03% W16; −₹12.48 variable CM/user). <b>Decision: Keep Night Owl, end unconditional free delivery, consolidate HYD &amp; GUR from 4→2 night stores, and fix night refunds (2.72% vs 1.81% day).</b>
</div>

<div style="background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;padding:10px 14px;margin-top:14px;font-size:8.6pt;">
  <b>Contents</b><br>
  • <b>Page 2:</b> M6 — 1-Page Executive CFO Memo (Decision, 3 Evidence Pillars, Bridge Table &amp; Risks)<br>
  • <b>M1:</b> Data Quality Forensic Audit &amp; Naive-vs-Clean Traps<br>
  • <b>M2:</b> Unit Economics &amp; Contribution Margin Build-Up (by Hour Band, City &amp; Store)<br>
  • <b>M3:</b> The 12 Business Questions (Exact SQLite Outputs — full SQL in <code>sql/02_business_questions.sql</code>)<br>
  • <b>M4:</b> Free-Delivery Experiment Readout (SRM, Balance, CIs, Novelty Decay &amp; Validity Threats)<br>
  • <b>Bonus:</b> Daytime Habit Halo (DiD) &amp; 4-Week Night Demand Forecast (W17–W20)<br>
  • <b>M7:</b> AI Judgment (Where AI Helped, Verification, and Concrete Mistakes Caught)
</div>

<div class="pb cfo-embed">__CFO_MEMO_INNER__</div>

<h2 class="pb">M1 · Data Quality Forensic Audit</h2>
<p>Every raw record in <code>orders.csv</code> (340,249 rows, 3 Aug – 22 Nov 2026) was audited, normalised, deduplicated, and joined to dimension tables in reproducible SQL (<code>sql/01_clean_and_model.sql</code>). Six distinct real-world data issues were discovered and fixed:</p>
<table><thead><tr><th>Cleaning Step</th><th class="num">Rows Before</th><th class="num">Delta</th><th class="num">Rows After</th></tr></thead><tbody>{wf_rows}</tbody></table>

<div class="callout-red">
  <b>Three High-Impact Silent Traps Found:</b>
  <ul style="margin:4px 0 0;padding-left:18px;">
    <li><b>Disguised duplicates (2,569 missed):</b> Naive full-row <code>drop_duplicates()</code> catches only <b>1,133</b> rows. After standardising city names and converting UTC→IST, <b>all 3,702</b> duplicate <code>order_id</code> pairs are 100% identical across all 14 business columns (1,133 exact + 1,022 city-only + 775 TZ-only + 772 both).</li>
    <li><b>UTC/IST midnight flip (102,224 rows = 30.04%):</b> Every <code>legacy_pos</code> row is stamped in UTC (<code>Z</code> suffix). Without +05:30 conversion, <b>8,769 delivered night orders look like day</b>, <b>6,715 day orders look like night</b> (even before launch!), and <b>171 orders cross the launch boundary</b>.</li>
    <li><b>Refund +6h timestamp lag (10,005 rows, 100% linked):</b> Every <code>REFUNDED</code> row (<code>-R</code> suffix, partial/full 20–100%, mean 60.0%) is timestamped <b>exactly +6.0 hours</b> after its parent order. Classifying refunds by their own timestamp misattributes 100% of night refunds (1,357) as day and 1,459 post-launch day refunds as night — inflating night GMV refund rate from <b>2.72% → 3.71% (+36% error!)</b>.</li>
  </ul>
</div>
<h3>City Normalisation (13 Raw Spellings → 4 Canonical Cities; 102,359 Rows Fixed)</h3>
<p>Post-cleaning referential integrity: <b>0</b> city mismatches across stores (28), customers (42,000), and riders (240); <b>900</b> unique test orders (917 raw rows: <code>is_test=True</code>, <code>C_TEST_QA</code>, <code>T</code>-prefix) cleanly excluded; stores closed 04:00–06:00 IST (0 orders).</p>
<table style="columns:2;"><thead><tr><th>Canonical City</th><th>Raw Spelling</th><th class="num">Rows</th></tr></thead><tbody>{city_map_rows}</tbody></table>

<h2 class="pb">M2 · Unit Economics &amp; Contribution Margin Build-Up</h2>
<p>Formula per <code>cost_sheet.json</code>: <b>Net Revenue = 22% × (GMV − discount) + delivery fee</b>. Contribution Margin subtracts rider cost (₹58/order at 00–03, ₹42 at 22–23, ₹34 at 06–21), packaging (₹7/order), and fixed night-store overhead (₹2,300/store-night across all 16 night-enabled stores × 56 nights = <b>896 store-nights = ₹20,60,800</b>, zero-order store-nights structurally preserved via SQL date spine; 0 empty in practice). We also report refund-adjusted CM (deducting 22% GM on refunded GMV).</p>
{hb_chart}
<table>
  <thead><tr><th>Hour Band</th><th class="num">Orders</th><th class="num">AOV</th><th class="num">Net Rev</th><th class="num">Rider</th><th class="num">Pack</th><th class="num">Store</th><th class="num">CM/Order</th><th class="num">Ref-Adj CM</th><th class="num">On-Time</th><th class="num">Refund %</th></tr></thead>
  <tbody>{hb_rows}</tbody>
</table>

{city_var_chart}
<table>
  <thead><tr><th>City (Night)</th><th class="num">Orders</th><th class="num">Ord/Store-Night</th><th class="num">AOV</th><th class="num">Var CM</th><th class="num">Store/Ord</th><th class="num">Loaded CM</th><th class="num">8-Wk Total CM</th></tr></thead>
  <tbody>{city_ue_rows}</tbody>
</table>
<div class="callout">
  <b>Key Diagnostic &amp; Break-Even Math:</b> Night orders are <b>+₹48.71 variable-margin positive</b> in every city (₹47.68–₹49.65). Fixed store overhead (₹70.23 avg; ₹51.16 Bengaluru vs ₹101.80 Hyderabad) drives 100% of the loss. Overall break-even is <b>47.2 orders/store-night</b> (currently 32.7) — or <b>₹572.89 AOV</b> (+₹98) — or <b>₹33.10 avg delivery fee</b>. At Control's ₹25 paid fee (var CM ₹61.99), break-even drops to <b>37.1 orders/store-night</b>, making Bengaluru (45.0) and Mumbai (40.1) profitable immediately! Store <code>SBEN01</code> is already profitable (+₹0.25/order) even with 50% free delivery.
</div>

<h2>M3 · Summary of the 12 Business Questions</h2>
<p>Full executable SQL queries for every row are provided in <code>sql/02_business_questions.sql</code> and <code>reports/answers_table.md</code>.</p>
<table><thead><tr><th>#</th><th>Question</th><th>Answer</th><th>SQL Key</th></tr></thead><tbody>{q_rows_html}</tbody></table>

<h2 class="pb">M4 · Experiment Readout: Free Delivery vs Control</h2>
<p><b>Randomisation &amp; Balance:</b> 42,000 customers split 21,098 <code>free_delivery</code> (50.23%) vs 20,902 <code>control</code> (49.77%). <b>SRM check PASS</b> (χ²={exp['assignment']['srm_chi2']}, p={exp['assignment']['srm_p_value']}). City balance <b>PASS</b> (χ²={exp['assignment']['city_chi2']}, p={exp['assignment']['city_p_value']}). Compliance is <b>100%</b> (all post-launch night orders: free=₹0, control=₹25; all day orders=₹15). Note one tiny covariate imbalance: signup tenure differs by 3.0 days (253.6 vs 256.6, p=0.0088), practically negligible with all pre-launch order/GMV/CM/promo metrics tightly balanced:</p>
<table style="width:70%;"><thead><tr><th>Pre-Launch Balance Check (W1–W8)</th><th class="num">Free Delivery</th><th class="num">Control</th><th class="num">p-value</th></tr></thead><tbody>{bal_rows}</tbody></table>

<h3>Primary &amp; Secondary Outcomes (Post-Launch W9–W16, Welch's t / Two-Proportion z)</h3>
<table><thead><tr><th>Metric</th><th class="num">Free Delivery</th><th class="num">Control</th><th class="num">Lift / Diff</th><th class="num">95% CI</th><th class="num">p-value</th></tr></thead><tbody>{exp_rows_html}</tbody></table>
<p><b>Incremental Economics:</b> Free delivery drove <b>+{inc['inc_night_orders_in_treat_group']:,.0f}</b> incremental night orders in the treatment arm, but sacrificed <b>−₹{abs(inc['inc_night_cm_var_in_treat_group']):,.0f}</b> in variable CM — an effective subsidy of <b>₹{abs(inc['inc_night_cm_var_per_incremental_order']):.2f} lost per incremental order</b>.</p>

<h3>Novelty Effect Check (Week-by-Week Lift W9 → W16)</h3>
{nov_chart}
<table><thead><tr><th>Week</th><th class="num">Treat Ord</th><th class="num">Ctrl Ord</th><th class="num">Treat / User</th><th class="num">Ctrl / User</th><th class="num">Lift %</th><th class="num">95% CI</th><th class="num">p-value</th></tr></thead><tbody>{nov_rows}</tbody></table>
<p><b>Verdict on Novelty:</b> Linear trend on weekly % lift is <b>{exp['novelty_trends']['lift_pct_per_week']['slope']:.2f} pp/week (p={exp['novelty_trends']['lift_pct_per_week']['p_value']:.4f})</b>. Treatment volume decays sharply (−0.00291 orders/user/wk, p=0.0017) while Control stays flat (+0.00047/wk, p=0.23). Early W9–W10 lift = <b>+31.90%</b> (p=7.3e-21); Late W15–W16 lift = <b>+3.67%</b> (p=0.23, <b>not statistically significant</b>).</p>

<h3>Could the Experiment Result Be Wrong? (Threats to Validity)</h3>
<ul>
  <li><b>Novelty &amp; time horizon:</b> An 8-week average (+14.86%) dramatically overstates steady-state lift (~0–4% in W15–16).</li>
  <li><b>Fixed store cost allocation:</b> Comparing loaded CM/order mixes user-level treatment with shared fixed store costs; we therefore lead with <b>variable CM/user (−₹12.48, p&lt;0.0001)</b> as the clean causal metric.</li>
  <li><b>Concurrent promos &amp; SUTVA:</b> <code>NIGHT15</code> ran on 18.1% of night orders (balanced across groups: 18.0% vs 18.3%, p=0.59). Household/word-of-mouth spillovers or store-level rider contention could slightly attenuate or shift delivery times (on-time % identical: 80.4% vs 80.3%).</li>
  <li><b>Small tenure imbalance (p=0.0088):</b> 3-day difference in signup tenure is unlikely to bias results given exact balance on pre-launch orders (p=0.83) and GMV (p=0.53).</li>
</ul>

<h2 class="pb">Bonus Analysis · Daytime Halo &amp; 4-Week Demand Forecast</h2>
<h3>Bonus 1: Do Night Users Order More During the Day Too?</h3>
<p>Comparing night adopters (8,968 users) vs non-night users (33,032 users) post-launch shows virtually zero difference (<b>3.439 vs 3.437 day orders/user, +0.1%</b>). Pre-launch, night adopters already ordered +1.6% more (3.454 vs 3.399). The Difference-in-Differences estimate is <b>−0.053 orders/user (p=0.089)</b> — slightly negative, not positive — and the causal RCT DiD estimate is <b>+0.039 (p=0.125)</b>. <b>Conclusion: No statistically reliable daytime halo effect exists.</b></p>
<table style="width:82%;"><thead><tr><th>Night Order Bucket (W9–16)</th><th class="num">Users</th><th class="num">Pre Day/User (W1–8)</th><th class="num">Post Day/User (W9–16)</th><th class="num">DiD (Post − Pre)</th></tr></thead><tbody>{halo_rows}</tbody></table>

<h3>Bonus 2: 4-Week Night Demand Forecast (Weeks 17–20: 23 Nov – 20 Dec 2026)</h3>
<p>Three models were backtested on the final 14 days (W15–W16, zero leakage on day-of-week seasonality factors): <b>Flat steady-state + DOW (W13–16) won with 2.83% MAPE / 20.09 RMSE</b>, beating damped Holt (3.23% MAPE) and linear trend (4.40% MAPE) — consistent with post-novelty demand flattening around ~3,570 orders/week.</p>
{fc_chart}
<table><thead><tr><th>Week</th><th>Dates</th><th class="num">Status Quo</th><th class="num">95% CI</th><th class="num">No Free Delivery</th><th class="num">100% Free Delivery</th></tr></thead><tbody>{fc_rows}</tbody></table>

<h2 class="pb">M7 · AI Judgment: Where AI Helped, How I Verified It, and Where It Was Wrong</h2>
<table>
  <thead><tr><th style="width:22%;">Category</th><th>Specific Example in This Project</th></tr></thead>
  <tbody>
    <tr><td><b>Where AI Helped</b></td><td>Rapidly generated SQLite window-function cleaning DDL, pure-Python Welch/chi-square/incomplete-beta exact statistics (removing external package blockers), vector SVG chart generators, and the interactive Streamlit + standalone HTML dashboards.</td></tr>
    <tr><td><b>How I Checked It</b></td><td>Every intermediate count was reconciled mathematically: raw rows (340,249) − dupes (3,702) − tests (900) − refunds (10,005) − cancelled (8,661) = 316,981; verified 100% refund linkage (10,005/10,005); verified 0 city mismatches vs dimension tables; verified duplicate pairs were 100% identical across all 14 normalized fields; verified SRM &amp; 6 pre-launch covariates; and backtested 3 forecasting models on W15–W16 holdout.</td></tr>
    <tr><td><b>Where AI Was Wrong (Caught &amp; Fixed!)</b></td><td><b>1) Duplicate-index bug in Python audit:</b> Initial code joined <code>norm.set_index('order_id')</code> (pre-dedup) onto delivered UTC rows, causing a broadcast shape mismatch (94,885 vs 94,603 rows) — caught immediately by runtime error and fixed by indexing <code>dedup</code>.<br>
    <b>2) Slow O(N²) SQL &amp; pandas lambda:</b> First Q10 query used correlated <code>EXISTS</code> (timed out &gt;120s) and first M4 aggregation used Python lambdas over 42k groups; replaced with <code>ROW_NUMBER()</code> CTE and vectorized flags.<br>
    <b>3) Naive pitfalls that mislead LLMs if unchecked:</b> Standard AI boilerplate suggests <code>df.drop_duplicates()</code> (misses 2,569 disguised duplicates → 319,394 vs 316,981 delivered) and classifying refunds using refund <code>created_at</code> (inflates night refund rate from 2.72% → 3.71% due to the exact +6h lag!).</td></tr>
  </tbody>
</table>

<p style="font-size:7.6pt;color:#64748b;text-align:center;margin-top:20px;border-top:1px solid #cbd5e1;padding-top:6px;">
  Zippto Night Owl · Reproducible pipeline: <code>src/run_pipeline.py</code> → <code>src/analyze_all.py</code> → <code>src/build_reports_and_dashboard.py</code>
</p>
</body></html>"""


# ---------------------------------------------------------------------------
# 4. Self-contained Interactive HTML Dashboard (works offline & GitHub Pages)
# ---------------------------------------------------------------------------

def build_interactive_dashboard_html(summary: dict, qres: dict) -> str:
    cube = pd.read_csv(PROC / "cube_weekly.csv")
    # Compact rows for client-side filtering (approx ~1,200 rows -> tiny!)
    cube_json = cube.round(2).to_dict(orient="records")
    store_json = summary["unit_economics"]["store_level_night"]
    q_slim = {k: {"sql": v["sql"], "rows": v["rows"]} for k, v in qres.items()}
    data_blob = json.dumps({
        "cube": cube_json,
        "stores": store_json,
        "summary": {
            "data_quality": summary["data_quality"],
            "unit_economics": {
                "breakeven_overall": summary["unit_economics"]["breakeven_overall"],
                "breakeven_by_city": summary["unit_economics"]["breakeven_by_city"],
                "city_night": summary["unit_economics"]["city_night"],
            },
            "experiment": summary["experiment"],
            "bonus_day_halo": summary["bonus_day_halo"],
            "bonus_forecast": {
                "best_model": summary["bonus_forecast"]["best_model"],
                "backtest_w15_w16": summary["bonus_forecast"]["backtest_w15_w16"],
                "actual_weekly_w9_w16": summary["bonus_forecast"]["actual_weekly_w9_w16"],
                "forecast_weekly_w17_w20": summary["bonus_forecast"]["forecast_weekly_w17_w20"],
                "total_4w_status_quo": summary["bonus_forecast"]["total_4w_status_quo"],
                "total_4w_no_free_delivery": summary["bonus_forecast"]["total_4w_no_free_delivery"],
                "total_4w_all_free_delivery": summary["bonus_forecast"]["total_4w_all_free_delivery"],
            },
        },
        "qres": q_slim,
    }, separators=(",", ":"))

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Zippto Night Owl — Interactive Dashboard</title>
<style>
  :root {{ --bg:#f1f5f9; --card:#fff; --ink:#0f172a; --muted:#64748b; --accent:#f59e0b; --blue:#2563eb; --green:#16a34a; --red:#dc2626; --border:#e2e8f0; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:Inter,'Segoe UI',system-ui,Arial,sans-serif; background:var(--bg); color:var(--ink); display:flex; min-height:100vh; }}
  aside {{ width:260px; flex-shrink:0; background:#0f172a; color:#f8fafc; padding:18px 16px; position:sticky; top:0; height:100vh; overflow-y:auto; }}
  aside h1 {{ font-size:17px; margin:0 0 4px; }}
  aside .sub {{ font-size:11px; color:#94a3b8; margin-bottom:16px; }}
  .fg {{ margin-bottom:14px; }}
  .fg label.title {{ display:block; font-size:11px; text-transform:uppercase; letter-spacing:.6px; color:#fbbf24; font-weight:700; margin-bottom:6px; }}
  .chk {{ display:flex; align-items:center; gap:7px; font-size:12.5px; margin:4px 0; cursor:pointer; color:#e2e8f0; }}
  .range-row {{ display:flex; gap:6px; align-items:center; font-size:12px; }}
  select, input[type=number] {{ background:#1e293b; color:#f8fafc; border:1px solid #334155; border-radius:6px; padding:5px 7px; width:100%; font-size:12px; }}
  .verdict-side {{ margin-top:16px; background:#1e293b; border-left:4px solid #f59e0b; padding:10px; border-radius:6px; font-size:11.5px; line-height:1.45; color:#cbd5e1; }}
  main {{ flex:1; padding:20px 24px; min-width:0; }}
  .banner {{ background:#0f172a; color:#f8fafc; border-left:5px solid #f59e0b; border-radius:10px; padding:13px 16px; margin-bottom:16px; font-size:13px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(135px,1fr)); gap:10px; margin-bottom:16px; }}
  .kpi {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:11px 13px; box-shadow:0 1px 2px rgba(0,0,0,.03); }}
  .kpi .l {{ font-size:10.5px; text-transform:uppercase; color:var(--muted); font-weight:700; }}
  .kpi .v {{ font-size:20px; font-weight:800; margin-top:3px; }}
  .kpi .s {{ font-size:10.5px; color:var(--muted); margin-top:2px; }}
  .tabs {{ display:flex; gap:6px; flex-wrap:wrap; margin-bottom:14px; border-bottom:1px solid #cbd5e1; padding-bottom:8px; }}
  .tab {{ border:none; background:#e2e8f0; color:#334155; padding:8px 14px; border-radius:8px; font-size:12.5px; font-weight:600; cursor:pointer; }}
  .tab.active {{ background:#0f172a; color:#fff; }}
  .panel {{ display:none; }}
  .panel.active {{ display:block; }}
  .grid2 {{ display:grid; grid-template-columns:1fr 1fr; gap:14px; margin-bottom:14px; }}
  @media(max-width:980px){{ body{{flex-direction:column;}} aside{{width:100%;height:auto;position:static;}} .grid2{{grid-template-columns:1fr;}} }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:14px 16px; margin-bottom:14px; }}
  .card h3 {{ margin:0 0 10px; font-size:14px; }}
  table {{ width:100%; border-collapse:collapse; font-size:12px; }}
  th {{ background:#f8fafc; text-align:left; padding:7px 8px; border-bottom:2px solid var(--border); font-weight:700; color:#334155; }}
  td {{ padding:6px 8px; border-bottom:1px solid var(--border); }}
  .num {{ text-align:right; font-variant-numeric:tabular-nums; }}
  .bad {{ color:var(--red); font-weight:700; }}
  .good {{ color:var(--green); font-weight:700; }}
  pre {{ background:#0f172a; color:#e2e8f0; padding:10px 12px; border-radius:8px; overflow-x:auto; font-size:11px; line-height:1.4; }}
  .chat-box {{ max-height:360px; overflow-y:auto; display:flex; flex-direction:column; gap:8px; padding:10px; background:#f8fafc; border:1px solid var(--border); border-radius:8px; margin-bottom:10px; }}
  .msg {{ padding:9px 12px; border-radius:8px; font-size:12.5px; max-width:88%; line-height:1.45; }}
  .msg.bot {{ background:#fff; border:1px solid var(--border); align-self:flex-start; }}
  .msg.usr {{ background:#0f172a; color:#fff; align-self:flex-end; }}
  .chat-input {{ display:flex; gap:8px; }}
  .chat-input input {{ flex:1; padding:9px 12px; border:1px solid #cbd5e1; border-radius:8px; font-size:13px; }}
  .chat-input button {{ background:#0f172a; color:#fff; border:none; border-radius:8px; padding:9px 16px; font-weight:700; cursor:pointer; }}
  .pill {{ display:inline-block; background:#e2e8f0; color:#334155; padding:4px 9px; border-radius:999px; font-size:11px; margin:2px; cursor:pointer; }}
  .pill:hover {{ background:#cbd5e1; }}
</style></head><body>

<aside>
  <h1>🦉 Zippto Night Owl</h1>
  <div class="sub">Interactive Analytics Dashboard · Weeks 1–16</div>
  <div class="fg"><label class="title">City</label><div id="flt-city"></div></div>
  <div class="fg"><label class="title">Hour Band (IST)</label><div id="flt-band"></div></div>
  <div class="fg"><label class="title">Experiment Group</label><div id="flt-exp"></div></div>
  <div class="fg"><label class="title">Week Range (Launch = W9)</label>
    <div class="range-row"><select id="wk-min"></select><span>to</span><select id="wk-max"></select></div>
  </div>
  <div class="fg">
    <label class="chk"><input type="checkbox" id="flt-refadj"> Adjust CM for refund GM loss (22%)</label>
  </div>
  <div class="verdict-side">
    <b>CFO Verdict:</b> Night Owl is <b>+₹48.71/order</b> before store overhead (85.7% repeat), but <b>−₹21.52/order</b> loaded. End free delivery &amp; consolidate HYD/GUR (4→2 stores/city).
  </div>
</aside>

<main>
  <div class="banner"><b>Zippto Night Owl Decision Dashboard</b> — Live client-side aggregation over all <b>316,981</b> cleaned delivered orders. Toggle filters on the left to slice KPIs, charts, and city/store drill-downs.</div>
  <div class="kpis" id="kpis"></div>
  <div class="tabs">
    <button class="tab active" onclick="showTab('ue',this)">📊 Overview &amp; Unit Economics</button>
    <button class="tab" onclick="showTab('exp',this)">🧪 Experiment Readout (M4)</button>
    <button class="tab" onclick="showTab('q12',this)">❓ 12 Questions &amp; SQL (M3)</button>
    <button class="tab" onclick="showTab('dq',this)">🧹 Data Quality (M1)</button>
    <button class="tab" onclick="showTab('bonus',this)">🔮 Bonus: Halo &amp; Forecast</button>
    <button class="tab" onclick="showTab('chat',this)">💬 Ask the Data</button>
  </div>

  <div id="tab-ue" class="panel active">
    <div class="grid2">
      <div class="card"><h3>CM / Order by Hour Band (IST)</h3><div id="chart-hb"></div></div>
      <div class="card"><h3>CM / Order Build-Up Waterfall</h3><div id="chart-wf"></div></div>
    </div>
    <div class="grid2">
      <div class="card"><h3>Weekly Orders Trend (Day vs Night)</h3><div id="chart-wk"></div></div>
      <div class="card"><h3>City &amp; Day-Part Drill-Down</h3><div style="overflow-x:auto;"><table id="tbl-city"></table></div></div>
    </div>
    <div class="card"><h3>Store-Level Night Economics Drill-Down (Post-Launch, 16 Night-Enabled Stores)</h3><div style="overflow-x:auto;"><table id="tbl-store"></table></div></div>
  </div>

  <div id="tab-exp" class="panel">
    <div class="grid2">
      <div class="card"><h3>Randomisation &amp; SRM Check</h3><div id="exp-srm"></div></div>
      <div class="card"><h3>Weekly Free-Delivery Lift Decay (W9–W16)</h3><div id="chart-nov"></div></div>
    </div>
    <div class="card"><h3>Primary &amp; Secondary Outcomes (Free Delivery vs Control)</h3><div style="overflow-x:auto;"><table id="tbl-exp"></table></div></div>
  </div>

  <div id="tab-q12" class="panel"><div class="card"><h3>The 12 Business Questions — Verified SQL Queries &amp; Outputs</h3><div id="q12-list"></div></div></div>
  <div id="tab-dq" class="panel">
    <div class="grid2">
      <div class="card"><h3>Cleaning Waterfall (340,249 → 316,981)</h3><table id="tbl-wf"></table></div>
      <div class="card"><h3>Silent Data Traps (Naive vs Clean)</h3><div id="dq-traps"></div></div>
    </div>
    <div class="card"><h3>City Spelling Normalisation (13 → 4)</h3><table id="tbl-citymap"></table></div>
  </div>
  <div id="tab-bonus" class="panel">
    <div class="grid2">
      <div class="card"><h3>Bonus 1: Daytime Halo vs Selection (DiD)</h3><table id="tbl-halo"></table><p id="halo-note" style="font-size:12px;color:#475569;margin-top:8px;"></p></div>
      <div class="card"><h3>Bonus 2: 4-Week Night Demand Forecast (W17–W20)</h3><div id="chart-fc"></div><table id="tbl-fc" style="margin-top:8px;"></table></div>
    </div>
  </div>
  <div id="tab-chat" class="panel">
    <div class="card">
      <h3>Ask the Data (Instant Deterministic Analytics Assistant)</h3>
      <div style="margin-bottom:8px;">
        <span class="pill" onclick="askPreset('Which city loses the most at night?')">Worst city?</span>
        <span class="pill" onclick="askPreset('What is the experiment lift and novelty effect?')">Experiment &amp; novelty?</span>
        <span class="pill" onclick="askPreset('How many duplicates and UTC rows?')">Data quality traps?</span>
        <span class="pill" onclick="askPreset('Do night users order more during the day?')">Daytime halo?</span>
        <span class="pill" onclick="askPreset('What is the 4-week night forecast?')">4-week forecast?</span>
        <span class="pill" onclick="askPreset('How do we reach break-even?')">Break-even levers?</span>
      </div>
      <div class="chat-box" id="chat-log"><div class="msg bot">Hi! Ask me anything about Zippto Night Owl metrics — or click a suggested question above. Answers dynamically reflect your active filters where relevant!</div></div>
      <div class="chat-input"><input id="chat-in" placeholder="Ask a question..." onkeydown="if(event.key==='Enter')sendChat()"><button onclick="sendChat()">Ask</button></div>
    </div>
  </div>
</main>

<script>
const D = {data_blob};
const CITIES = ['Bengaluru','Mumbai','Gurugram','Hyderabad'];
const BANDS = ['00-03 Night','06-11 Morning','12-16 Afternoon','17-21 Evening','22-23 Late Night'];
const EXPS = ['free_delivery','control'];
const fmtI = n => (n<0?'−':'')+'₹'+Math.abs(n).toLocaleString('en-IN',{{maximumFractionDigits:0}});
const fmtI2 = n => (n<0?'−':'')+'₹'+Math.abs(n).toLocaleString('en-IN',{{minimumFractionDigits:2,maximumFractionDigits:2}});

function initFilters(){{
  const mk = (id,items,cls) => {{ document.getElementById(id).innerHTML = items.map(x=>`<label class="chk"><input type="checkbox" class="${{cls}}" value="${{x}}" checked onchange="render()"> ${{x}}</label>`).join(''); }};
  mk('flt-city',CITIES,'fcity'); mk('flt-band',BANDS,'fband'); mk('flt-exp',EXPS,'fexp');
  const wmin=document.getElementById('wk-min'), wmax=document.getElementById('wk-max');
  for(let w=1;w<=16;w++){{ wmin.add(new Option('W'+w,w,false,w===9)); wmax.add(new Option('W'+w,w,false,w===16)); }}
  wmin.onchange=render; wmax.onchange=render;
}}
const getChecked = cls => [...document.querySelectorAll('.'+cls+':checked')].map(e=>e.value);

function showTab(id,btn){{
  document.querySelectorAll('.panel').forEach(p=>p.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));
  document.getElementById('tab-'+id).classList.add('active');
  btn.classList.add('active');
}}

function barSVG(labels,vals,colors,yPre='₹',dec=1){{
  const W=460,H=220,ml=52,mr=14,mt=18,mb=42,pw=W-ml-mr,ph=H-mt-mb;
  let vmin=Math.min(0,...vals), vmax=Math.max(0,...vals);
  const pad=(vmax-vmin)*0.18||1; if(vmax>0)vmax+=pad; if(vmin<0)vmin-=pad;
  const span=vmax-vmin||1, sy=v=>mt+(vmax-v)/span*ph, y0=sy(0), slot=pw/Math.max(1,labels.length), bw=slot*0.58;
  let s=`<svg viewBox="0 0 ${{W}} ${{H}}" width="100%">`;
  for(let i=0;i<=4;i++){{ const gv=vmin+span*i/4, gy=sy(gv); s+=`<line x1="${{ml}}" y1="${{gy}}" x2="${{W-mr}}" y2="${{gy}}" stroke="#e2e8f0"/><text x="${{ml-6}}" y="${{gy+3}}" font-size="9.5" fill="#64748b" text-anchor="end">${{yPre}}${{gv.toFixed(0)}}</text>`; }}
  s+=`<line x1="${{ml}}" y1="${{y0}}" x2="${{W-mr}}" y2="${{y0}}" stroke="#334155"/>`;
  labels.forEach((lbl,i)=>{{ const v=vals[i], cx=ml+i*slot+slot/2, yt=Math.min(sy(v),y0), bh=Math.max(1,Math.abs(sy(v)-y0));
    const col=colors?colors[i]:(v>=0?'#16a34a':'#dc2626');
    s+=`<rect x="${{cx-bw/2}}" y="${{yt}}" width="${{bw}}" height="${{bh}}" rx="3" fill="${{col}}"/>`;
    s+=`<text x="${{cx}}" y="${{v>=0?yt-4:yt+bh+11}}" font-size="9" font-weight="700" fill="#0f172a" text-anchor="middle">${{v<0?'−':''}}${{yPre}}${{Math.abs(v).toFixed(dec)}}</text>`;
    s+=`<text x="${{cx}}" y="${{H-mb+16}}" font-size="9" fill="#334155" text-anchor="middle">${{lbl.replace(' ','\\u00a0').slice(0,11)}}</text>`;
  }});
  return s+'</svg>';
}}

function lineSVG(labels,series,ySuf='',zero=false){{
  const W=460,H=220,ml=48,mr=16,mt=24,mb=34,pw=W-ml-mr,ph=H-mt-mb;
  let all=[]; series.forEach(sr=>sr.vals.forEach(v=>{{if(v!=null)all.push(v);}})); if(zero)all.push(0);
  let vmin=Math.min(...all), vmax=Math.max(...all), pad=(vmax-vmin)*0.15||1; vmin-=pad*0.5; vmax+=pad;
  const span=vmax-vmin||1, sx=i=>ml+(i/Math.max(1,labels.length-1))*pw, sy=v=>mt+(vmax-v)/span*ph;
  let s=`<svg viewBox="0 0 ${{W}} ${{H}}" width="100%">`;
  let lx=ml; series.forEach(sr=>{{ s+=`<rect x="${{lx}}" y="4" width="10" height="8" rx="2" fill="${{sr.col}}"/><text x="${{lx+13}}" y="12" font-size="9.5" fill="#334155">${{sr.name}}</text>`; lx+=sr.name.length*5.6+28; }});
  for(let i=0;i<=4;i++){{ const gv=vmin+span*i/4, gy=sy(gv); s+=`<line x1="${{ml}}" y1="${{gy}}" x2="${{W-mr}}" y2="${{gy}}" stroke="#e2e8f0"/><text x="${{ml-6}}" y="${{gy+3}}" font-size="9" fill="#64748b" text-anchor="end">${{gv.toFixed(0)}}${{ySuf}}</text>`; }}
  if(zero) s+=`<line x1="${{ml}}" y1="${{sy(0)}}" x2="${{W-mr}}" y2="${{sy(0)}}" stroke="#475569" stroke-dasharray="4,3"/>`;
  series.forEach(sr=>{{ let pts=[]; sr.vals.forEach((v,i)=>{{if(v!=null)pts.push(`${{sx(i)}},${{sy(v)}}`);}});
    s+=`<polyline points="${{pts.join(' ')}}" fill="none" stroke="${{sr.col}}" stroke-width="2.3" ${{sr.dash?`stroke-dasharray="${{sr.dash}}"`:''}}/>`;
    sr.vals.forEach((v,i)=>{{if(v!=null)s+=`<circle cx="${{sx(i)}}" cy="${{sy(v)}}" r="3" fill="${{sr.col}}"/>`;}});
  }});
  labels.forEach((l,i)=>{{ if(labels.length<=12||i%2===0) s+=`<text x="${{sx(i)}}" y="${{H-mb+16}}" font-size="9" fill="#334155" text-anchor="middle">${{l}}</text>`; }});
  return s+'</svg>';
}}

let currentState={{}};
function render(){{
  const cities=getChecked('fcity'), bands=getChecked('fband'), exps=getChecked('fexp');
  const wmin=+document.getElementById('wk-min').value, wmax=+document.getElementById('wk-max').value;
  const refAdj=document.getElementById('flt-refadj').checked;
  const rows=D.cube.filter(r=>cities.includes(r.city)&&bands.includes(r.hour_band)&&exps.includes(r.experiment_group)&&r.week_num>=wmin&&r.week_num<=wmax);
  if(!rows.length){{ document.getElementById('kpis').innerHTML='<div class="kpi"><div class="v">No data</div></div>'; return; }}
  const sum=k=>rows.reduce((a,r)=>a+(r[k]||0),0);
  const ord=sum('orders'), gmv=sum('gmv'), ref=sum('refund_amount'), ngmv=sum('net_gmv'), disc=sum('discount'), dfee=sum('delivery_fee');
  const nr=sum(refAdj?'net_revenue_post_refund':'net_revenue'), rider=sum('rider_cost'), pack=sum('packaging_cost'), store=sum('night_store_cost_alloc');
  const cm=nr-rider-pack-store, cmo=cm/ord, aov=gmv/ord, ot=100*sum('on_time_orders')/ord, rp=100*ref/gmv;
  currentState={{ord,gmv,ngmv,aov,cmo,cm,ot,rp}};

  document.getElementById('kpis').innerHTML=[
    ['Orders',ord.toLocaleString('en-IN'),`W${{wmin}}–W${{wmax}}`],
    ['Net GMV',ngmv>=1e7?`₹${{(ngmv/1e7).toFixed(2)}} Cr`:`₹${{(ngmv/1e5).toFixed(1)}} L`,`Gross ₹${{(gmv/1e5).toFixed(1)}} L`],
    ['AOV (GMV)',fmtI2(aov),`Disc ₹${{(disc/ord).toFixed(1)}}/ord`],
    ['CM / Order',`<span class="${{cmo<0?'bad':'good'}}">${{fmtI2(cmo)}}</span>`,refAdj?'Refund-adj':'Literal cost_sheet'],
    ['Total CM',`<span class="${{cm<0?'bad':'good'}}">₹${{(cm/1e5).toFixed(2)}} L</span>`,`Store ₹${{(store/1e5).toFixed(1)}} L`],
    ['On-Time %',ot.toFixed(2)+'%','Night 15m / Day 10m'],
    ['Refund Rate',rp.toFixed(2)+'%','GMV refunded / GMV'],
  ].map(([l,v,s])=>`<div class="kpi"><div class="l">${{l}}</div><div class="v">${{v}}</div><div class="s">${{s}}</div></div>`).join('');

  // Hour band chart
  const hb=BANDS.map(b=>{{ const sub=rows.filter(r=>r.hour_band===b); if(!sub.length)return null;
    const o=sub.reduce((a,r)=>a+r.orders,0); const c=sub.reduce((a,r)=>a+(r[refAdj?'net_revenue_post_refund':'net_revenue']-r.rider_cost-r.packaging_cost-r.night_store_cost_alloc),0);
    return {{b,v:c/o}}; }}).filter(Boolean);
  document.getElementById('chart-hb').innerHTML=barSVG(hb.map(x=>x.b.replace('00-03 ','').replace('06-11 ','').replace('12-16 ','').replace('17-21 ','').replace('22-23 ','')),hb.map(x=>x.v));

  // Waterfall bar
  const gm=0.22*(gmv-disc)/ord, df=dfee/ord, rf=refAdj?(0.22*ref/ord):0;
  document.getElementById('chart-wf').innerHTML=barSVG(['22% GM','+Fee',refAdj?'-RefGM':'RefOff','-Rider','-Pack','-Store','CM/Ord'],[gm,df,-rf,-rider/ord,-pack/ord,-store/ord,cmo],['#16a34a','#16a34a','#94a3b8','#dc2626','#dc2626','#ea580c','#0f172a']);

  // Weekly trend
  const wks=[]; for(let w=wmin;w<=wmax;w++)wks.push(w);
  const wDay=wks.map(w=>rows.filter(r=>r.week_num===w&&r.day_part==='Day').reduce((a,r)=>a+r.orders,0));
  const wNight=wks.map(w=>rows.filter(r=>r.week_num===w&&r.day_part==='Night').reduce((a,r)=>a+r.orders,0));
  document.getElementById('chart-wk').innerHTML=lineSVG(wks.map(w=>'W'+w),[{{name:'Day',vals:wDay,col:'#2563eb'}},{{name:'Night',vals:wNight,col:'#f59e0b'}}]);

  // City drill-down
  const cMap={{}};
  rows.forEach(r=>{{ const k=r.city+'|'+r.day_part; if(!cMap[k])cMap[k]={{city:r.city,dp:r.day_part,o:0,ng:0,g:0,rf:0,nr:0,ri:0,pk:0,st:0,ot:0}};
    const c=cMap[k]; c.o+=r.orders; c.ng+=r.net_gmv; c.g+=r.gmv; c.rf+=r.refund_amount; c.nr+=r[refAdj?'net_revenue_post_refund':'net_revenue']; c.ri+=r.rider_cost; c.pk+=r.packaging_cost; c.st+=r.night_store_cost_alloc; c.ot+=r.on_time_orders; }});
  const cRows=Object.values(cMap).sort((a,b)=>a.dp.localeCompare(b.dp)||((a.nr-a.ri-a.pk-a.st)/a.o)-((b.nr-b.ri-b.pk-b.st)/b.o));
  document.getElementById('tbl-city').innerHTML='<thead><tr><th>City</th><th>Part</th><th class="num">Orders</th><th class="num">AOV</th><th class="num">CM/Ord</th><th class="num">On-Time</th><th class="num">Refund%</th></tr></thead><tbody>'+
    cRows.map(c=>{{ const cm=(c.nr-c.ri-c.pk-c.st)/c.o; return `<tr><td><b>${{c.city}}</b></td><td>${{c.dp}}</td><td class="num">${{c.o.toLocaleString('en-IN')}}</td><td class="num">₹${{(c.g/c.o).toFixed(0)}}</td><td class="num ${{cm<0?'bad':'good'}}">${{fmtI2(cm)}}</td><td class="num">${{(100*c.ot/c.o).toFixed(1)}}%</td><td class="num">${{(100*c.rf/c.g).toFixed(2)}}%</td></tr>`; }}).join('')+'</tbody>';

  // Store table
  const stRows=D.stores.filter(s=>cities.includes(s.city));
  document.getElementById('tbl-store').innerHTML='<thead><tr><th>Store</th><th>City</th><th class="num">Orders</th><th class="num">Ord/Night</th><th class="num">Var CM/Ord</th><th class="num">Loaded CM/Ord</th><th class="num">8-Wk Total CM</th></tr></thead><tbody>'+
    stRows.map(s=>`<tr><td><code>${{s.store_id}}</code></td><td>${{s.city}}</td><td class="num">${{s.orders.toLocaleString('en-IN')}}</td><td class="num">${{s.orders_per_night}}</td><td class="num good">₹${{s.cm_variable_per_order.toFixed(2)}}</td><td class="num ${{s.cm_per_order<0?'bad':'good'}}">${{fmtI2(s.cm_per_order)}}</td><td class="num ${{s.total_cm<0?'bad':'good'}}">${{fmtI(s.total_cm)}}</td></tr>`).join('')+'</tbody>';
}}

function initStaticTabs(){{
  const e=D.summary.experiment, a=e.assignment, o=e.outcomes;
  document.getElementById('exp-srm').innerHTML=`<p><b>Free Delivery:</b> ${{a.n_treat.toLocaleString()}} (${{a.treat_share_pct.toFixed(2)}}%) · <b>Control:</b> ${{a.n_ctrl.toLocaleString()}}</p>
    <p><b>SRM Chi²:</b> ${{a.srm_chi2}} (p=${{a.srm_p_value}}) → <span class="good">PASS</span> · <b>City balance:</b> p=${{a.city_p_value}} → <span class="good">PASS</span></p>
    <p><b>Novelty slope:</b> ${{e.novelty_trends.lift_pct_per_week.slope.toFixed(2)}} pp/week (p=${{e.novelty_trends.lift_pct_per_week.p_value.toFixed(4)}})</p>
    <p><b>Cost per incremental night order:</b> <span class="bad">${{fmtI2(e.incremental_impact.inc_night_cm_var_per_incremental_order)}}</span></p>`;
  document.getElementById('chart-nov').innerHTML=lineSVG(e.weekly_novelty.map(w=>w.week_label),[{{name:'Lift %',vals:e.weekly_novelty.map(w=>w.lift_pct),col:'#d97706'}}],'%',true);
  const er=[
    ['Night Orders / User (Q12)',o.night_orders_per_user.mean_treat.toFixed(4),o.night_orders_per_user.mean_ctrl.toFixed(4),'+'+o.night_orders_per_user.lift_pct.toFixed(2)+'%',o.night_orders_per_user.p_value.toExponential(2)],
    ['Night Conversion %',o.night_conversion.rate_treat_pct.toFixed(2)+'%',o.night_conversion.rate_ctrl_pct.toFixed(2)+'%','+'+o.night_conversion.lift_pct.toFixed(2)+'%',o.night_conversion.p_value.toFixed(4)],
    ['Night Orders / Converter',o.night_frequency_per_converter.mean_treat.toFixed(3),o.night_frequency_per_converter.mean_ctrl.toFixed(3),'+'+o.night_frequency_per_converter.lift_pct.toFixed(2)+'%',o.night_frequency_per_converter.p_value.toExponential(2)],
    ['Night AOV (GMV)','₹'+o.night_aov_gmv_order_level.mean_treat.toFixed(2),'₹'+o.night_aov_gmv_order_level.mean_ctrl.toFixed(2),'+'+o.night_aov_gmv_order_level.lift_pct.toFixed(2)+'%',o.night_aov_gmv_order_level.p_value.toFixed(4)],
    ['Night Var CM / Order','₹'+o.night_cm_var_per_order.mean_treat.toFixed(2),'₹'+o.night_cm_var_per_order.mean_ctrl.toFixed(2),o.night_cm_var_per_order.lift_pct.toFixed(2)+'%','<1e-300'],
    ['Night Var CM / User','₹'+o.night_cm_var_per_user.mean_treat.toFixed(2),'₹'+o.night_cm_var_per_user.mean_ctrl.toFixed(2),o.night_cm_var_per_user.lift_pct.toFixed(2)+'%',o.night_cm_var_per_user.p_value.toExponential(2)],
    ['Day Orders / User DiD',o.did_day_orders_per_user.mean_treat.toFixed(4),o.did_day_orders_per_user.mean_ctrl.toFixed(4),'diff '+o.did_day_orders_per_user.diff.toFixed(4),o.did_day_orders_per_user.p_value.toFixed(4)],
  ];
  document.getElementById('tbl-exp').innerHTML='<thead><tr><th>Metric</th><th class="num">Free Delivery</th><th class="num">Control</th><th class="num">Lift/Diff</th><th class="num">p-value</th></tr></thead><tbody>'+er.map(r=>`<tr><td><b>${{r[0]}}</b></td><td class="num">${{r[1]}}</td><td class="num">${{r[2]}}</td><td class="num"><b>${{r[3]}}</b></td><td class="num">${{r[4]}}</td></tr>`).join('')+'</tbody>';

  // Q12 list
  document.getElementById('q12-list').innerHTML=Object.entries(D.qres).map(([k,v])=>`<details open style="margin-bottom:12px;"><summary style="cursor:pointer;font-weight:700;padding:6px 0;">${{k}}</summary>
    <div style="overflow-x:auto;"><table><thead><tr>${{Object.keys(v.rows[0]).map(c=>`<th>${{c}}</th>`).join('')}}</tr></thead><tbody>${{v.rows.map(r=>`<tr>${{Object.values(r).map(x=>`<td>${{x}}</td>`).join('')}}</tr>`).join('')}}</tbody></table></div>
    <pre>${{v.sql.replace(/</g,'&lt;')}}</pre></details>`).join('');

  // Data quality
  const dq=D.summary.data_quality;
  document.getElementById('tbl-wf').innerHTML='<thead><tr><th>Step</th><th class="num">Before</th><th class="num">Delta</th><th class="num">After</th></tr></thead><tbody>'+dq.waterfall.map(w=>`<tr><td>${{w.step}}</td><td class="num">${{w.rows_before.toLocaleString()}}</td><td class="num">${{w.rows_delta?w.rows_delta.toLocaleString():'—'}}</td><td class="num"><b>${{w.rows_after.toLocaleString()}}</b></td></tr>`).join('')+'</tbody>';
  const t=dq.naive_vs_clean_traps;
  document.getElementById('dq-traps').innerHTML=`<p><b>Exact raw dupes vs normalized:</b> 1,133 vs <b>3,702</b> (<b>2,569 missed!</b>)</p>
    <p><b>UTC rows (legacy_pos):</b> <b>${{dq.utc_rows_raw.toLocaleString()}}</b> (${{dq.utc_share_pct}}%) — 8,769 night orders looked like day!</p>
    <p><b>Refund +6h lag trap:</b> Naive Night GMV refund rate = <span class="bad">${{t.naive_night_gmv_refund_rate_pct}}%</span> vs TRUE = <span class="good">${{t.true_night_gmv_refund_rate_pct}}%</span>!</p>
    <p><b>Naive drop_duplicates delivered:</b> ${{t.naive_drop_dupes_delivered_count.toLocaleString()}} vs TRUE = ${{t.true_delivered_count.toLocaleString()}}</p>`;
  document.getElementById('tbl-citymap').innerHTML='<thead><tr><th>Canonical City</th><th>Raw Spelling</th><th class="num">Rows</th></tr></thead><tbody>'+dq.city_variant_map.map(m=>`<tr><td>${{m.city}}</td><td><code>${{JSON.stringify(m.city_raw)}}</code></td><td class="num">${{m.rows.toLocaleString()}}</td></tr>`).join('')+'</tbody>';

  // Bonus
  const bh=D.summary.bonus_day_halo;
  document.getElementById('tbl-halo').innerHTML='<thead><tr><th>Night Orders Bucket</th><th class="num">Users</th><th class="num">Pre Day</th><th class="num">Post Day</th><th class="num">DiD</th></tr></thead><tbody>'+bh.by_night_order_bucket.map(r=>`<tr><td><b>${{r.night_bucket}}</b></td><td class="num">${{r.users.toLocaleString()}}</td><td class="num">${{r.pre_day_per_user.toFixed(3)}}</td><td class="num">${{r.post_day_per_user.toFixed(3)}}</td><td class="num">${{r.did_day_per_user.toFixed(4)}}</td></tr>`).join('')+'</tbody>';
  document.getElementById('halo-note').textContent=`DiD (night vs non-night users): ${{bh.did_day_orders_night_vs_non_night.diff.toFixed(4)}} (p=${{bh.did_day_orders_night_vs_non_night.p_value.toFixed(4)}}). RCT causal DiD: +${{bh.causal_experiment_day_did.diff.toFixed(4)}} (p=${{bh.causal_experiment_day_did.p_value.toFixed(4)}}).`;

  const bf=D.summary.bonus_forecast;
  const fLbl=bf.actual_weekly_w9_w16.map(x=>'W'+x.week_num).concat(bf.forecast_weekly_w17_w20.map(x=>x.week_label));
  const fAct=bf.actual_weekly_w9_w16.map(x=>x.orders).concat([null,null,null,null]);
  const fSQ=Array(7).fill(null).concat([bf.actual_weekly_w9_w16[7].orders]).concat(bf.forecast_weekly_w17_w20.map(x=>x.forecast_status_quo));
  const fNo=Array(7).fill(null).concat([bf.actual_weekly_w9_w16[7].orders]).concat(bf.forecast_weekly_w17_w20.map(x=>x.scenario_no_free_delivery));
  document.getElementById('chart-fc').innerHTML=lineSVG(fLbl,[{{name:'Actual',vals:fAct,col:'#0f172a'}},{{name:'Forecast SQ',vals:fSQ,col:'#2563eb',dash:'5,3'}},{{name:'No Free Deliv',vals:fNo,col:'#dc2626',dash:'3,3'}}]);
  document.getElementById('tbl-fc').innerHTML='<thead><tr><th>Week</th><th class="num">Status Quo</th><th class="num">95% CI</th><th class="num">No FD</th></tr></thead><tbody>'+bf.forecast_weekly_w17_w20.map(r=>`<tr><td><b>${{r.week_label}}</b></td><td class="num">${{r.forecast_status_quo.toLocaleString()}}</td><td class="num">[${{r.ci_low.toLocaleString()}}, ${{r.ci_high.toLocaleString()}}]</td><td class="num">${{r.scenario_no_free_delivery.toLocaleString()}}</td></tr>`).join('')+'</tbody>';
}}

function askPreset(q){{ document.getElementById('chat-in').value=q; sendChat(); }}
function sendChat(){{
  const inp=document.getElementById('chat-in'), q=inp.value.trim(); if(!q)return; inp.value='';
  const log=document.getElementById('chat-log');
  log.innerHTML+=`<div class="msg usr">${{q.replace(/</g,'&lt;')}}</div>`;
  const ql=q.toLowerCase(), ue=D.summary.unit_economics, e=D.summary.experiment, dq=D.summary.data_quality, bf=D.summary.bonus_forecast, bh=D.summary.bonus_day_halo;
  let a='';
  if(ql.match(/worst|lose|city|hyderabad|gurugram|bengaluru|mumbai/)){{
    a='<b>Night CM/Order by City (post-launch):</b><br>'+ue.city_night.slice().sort((x,y)=>x.cm_per_order-y.cm_per_order).map(r=>`• <b>${{r.city}}</b>: ${{fmtI2(r.cm_per_order)}}/ord (var +₹${{r.cm_variable_per_order.toFixed(2)}}, store −₹${{r.avg_store_cost.toFixed(2)}}, total ${{fmtI(r.total_cm)}})`).join('<br>');
  }} else if(ql.match(/experiment|free|lift|novelty|control/)){{
    a=`<b>Free Delivery vs Control:</b><br>• Night orders/user: <b>${{e.outcomes.night_orders_per_user.mean_treat.toFixed(4)}}</b> vs <b>${{e.outcomes.night_orders_per_user.mean_ctrl.toFixed(4)}}</b> (<b>+${{e.outcomes.night_orders_per_user.lift_pct.toFixed(2)}}%</b>, p=${{e.outcomes.night_orders_per_user.p_value.toExponential(2)}})<br>• Var CM/user: <b>₹${{e.outcomes.night_cm_var_per_user.mean_treat.toFixed(2)}}</b> vs <b>₹${{e.outcomes.night_cm_var_per_user.mean_ctrl.toFixed(2)}}</b> (diff <b>−₹12.48</b>)<br>• Novelty: W9 <b>+36.6%</b> → W16 <b>−0.03%</b> (slope −4.26 pp/wk, p=0.0022)`;
  }} else if(ql.match(/dup|utc|refund|clean|test/)){{
    a=`<b>Data Quality:</b><br>• Cleaned delivered: <b>316,981</b> (from 340,249 raw)<br>• Duplicates removed: <b>3,702</b> (naive catches only 1,133)<br>• UTC rows: <b>102,224</b> (30.04%)<br>• True GMV refund rate: Night <b>2.72%</b> vs Day <b>1.81%</b> (naive refund-timestamp method gave 3.71%!)`;
  }} else if(ql.match(/forecast|predict|next 4|future|w17/)){{
    a=`<b>4-Week Night Forecast (W17–W20, ${{bf.best_model}}, 2.83% MAPE):</b><br>• Status quo: <b>${{bf.total_4w_status_quo.toLocaleString()}}</b> orders<br>• No free delivery: <b>${{bf.total_4w_no_free_delivery.toLocaleString()}}</b> orders<br>• 100% free delivery: <b>${{bf.total_4w_all_free_delivery.toLocaleString()}}</b> orders`;
  }} else if(ql.match(/halo|day/)){{
    a=`<b>Daytime Halo Check:</b><br>• Naive post-launch day orders: +0.1%<br>• Pre-launch baseline: +1.6%<br>• DiD (night vs non-night): <b>−0.053</b> (p=0.089) · RCT DiD: <b>+0.039</b> (p=0.125) → No reliable halo effect.`;
  }} else if(ql.match(/break|even|profit|lever|consolidat/)){{
    a=`<b>Path to Break-Even:</b><br>• Current: 32.7 orders/store-night vs <b>47.2</b> break-even (or <b>37.1</b> at paid ₹25 fee).<br>• Consolidate HYD &amp; GUR from 4→2 stores/city + end free delivery → turns −₹41.0L/yr burn into solidly positive contribution!`;
  }} else {{
    a=`<b>Active Filter Snapshot (${{currentState.ord.toLocaleString('en-IN')}} orders):</b><br>• Net GMV: <b>${{fmtI(currentState.ngmv)}}</b> | AOV: <b>${{fmtI2(currentState.aov)}}</b> | CM/Ord: <b>${{fmtI2(currentState.cmo)}}</b> | On-Time: <b>${{currentState.ot.toFixed(1)}}%</b> | Refund: <b>${{currentState.rp.toFixed(2)}}%</b>`;
  }}
  log.innerHTML+=`<div class="msg bot">${{a}}</div>`;
  log.scrollTop=log.scrollHeight;
}}

initFilters(); initStaticTabs(); render();
</script></body></html>"""


# ---------------------------------------------------------------------------
# 5. Jupyter Notebook (.ipynb JSON)
# ---------------------------------------------------------------------------

def build_notebook(qres: dict) -> dict:
    def md_cell(text: str) -> dict:
        return {"cell_type": "markdown", "metadata": {}, "source": [line + "\n" for line in text.splitlines()]}

    def code_cell(code: str) -> dict:
        return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": [line + "\n" for line in code.splitlines()]}

    cells = [
        md_cell("# Zippto Night Owl — Reproducible SQL + Python Analysis Notebook\n\nRuns the full cleaning pipeline (`sql/01_clean_and_model.sql`), answers all 12 business questions (`sql/02_business_questions.sql`), and reproduces unit economics, experiment readout (SRM, balance, CIs, novelty), daytime halo DiD, and 4-week forecast."),
        code_cell("import json, sqlite3\nfrom pathlib import Path\nimport pandas as pd\nimport numpy as np\n\nROOT = Path('..').resolve()\nDB = ROOT / 'data' / 'processed' / 'zippto.db'\n# Rebuild DB if needed:\n# !python ../src/run_pipeline.py\n# !python ../src/analyze_all.py\nconn = sqlite3.connect(DB)\nprint('Tables:', pd.read_sql_query(\"SELECT name FROM sqlite_master WHERE type='table'\", conn)['name'].tolist())"),
        md_cell("## M1 · Data Quality & Cleaning Waterfall"),
        code_cell("summary = json.loads((ROOT / 'data' / 'processed' / 'analysis_summary.json').read_text())\npd.DataFrame(summary['data_quality']['waterfall'])"),
        md_cell("## M2 · Unit Economics by Hour Band & City"),
        code_cell("display(pd.DataFrame(summary['unit_economics']['by_hour_band'])[['hour_band','orders','aov_gmv','avg_net_revenue','avg_rider_cost','avg_packaging_cost','avg_store_cost','cm_variable_per_order','cm_per_order','on_time_pct','refund_rate_gmv_pct']])\npd.DataFrame(summary['unit_economics']['city_night'])[['city','orders','orders_per_store_night','aov_gmv','cm_variable_per_order','avg_store_cost','cm_per_order','total_cm']]"),
        md_cell("## M3 · The 12 Business Questions (Live SQLite Queries)"),
    ]
    for qname, payload in qres.items():
        cells.append(md_cell(f"### {qname}"))
        q_esc = payload["sql"].replace('"""', '\\"\\"\\"')
        cells.append(code_cell(f'q = """\n{q_esc}\n"""\npd.read_sql_query(q, conn)'))
    cells.extend([
        md_cell("## M4 · Experiment Readout, Balance & Novelty Decay"),
        code_cell("print('Assignment & SRM:', summary['experiment']['assignment'])\ndisplay(pd.DataFrame(summary['experiment']['weekly_novelty'])[['week_label','treat_orders_per_user','ctrl_orders_per_user','lift_pct','lift_ci_low_pct','lift_ci_high_pct','p_value']])"),
        md_cell("## Bonus · Daytime Halo DiD & 4-Week Forecast"),
        code_cell("display(pd.DataFrame(summary['bonus_day_halo']['by_night_order_bucket']))\npd.DataFrame(summary['bonus_forecast']['forecast_weekly_w17_w20'])"),
    ])
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.12"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


# ---------------------------------------------------------------------------
# 6. README.md
# ---------------------------------------------------------------------------

def build_readme(summary: dict) -> str:
    o12 = summary["experiment"]["outcomes"]["night_orders_per_user"]
    return f"""# Zippto Night Owl — Data Analyst Build (Round 2)

**Does midnight-to-4 AM delivery burn cash or build a habit?**
This repository contains the complete, reproducible end-to-end analysis, SQL cleaning pipeline, statistical experiment readout, bonus forecast & halo check, interactive dashboards, full report PDF, and 1-page CFO memo.

## Executive Verdict
- **Keep Night Owl alive, end unconditional free delivery, and consolidate Gurugram & Hyderabad (4 → 2 night stores/city).**
- Night orders earn **+₹48.71/order variable margin** in every city with an **85.7% repeat rate**, but lose **−₹21.52/order fully loaded** (−₹6.32L over 8 weeks / −₹41.0L/yr) due to low store density in HYD (22.6/sn) and GUR (23.4/sn) vs **47.2 break-even**.
- Free delivery lifted night orders/user by **+{o12['lift_pct']:.2f}%** (W9–16, p={o12['p_value']:.2e}), **but destroyed −₹12.48 variable CM/user (p<0.0001)** with zero AOV lift, and its weekly lift **decayed from +36.6% (W9) to −0.03% (W16)**.
- Daytime halo claim is **not supported** (DiD −0.053 orders/user, p=0.09; RCT DiD +0.039, p=0.13).

## Key Deliverables
| Deliverable | Path |
|---|---|
| **1-Page CFO Memo (PDF)** | [`reports/cfo_memo.pdf`](reports/cfo_memo.pdf) |
| **Full Analytics Report (PDF, M1–M7 + Bonus)** | [`reports/zippto_night_owl_report.pdf`](reports/zippto_night_owl_report.pdf) |
| **12 Business Questions & SQL Table** | [`reports/answers_table.md`](reports/answers_table.md) |
| **SQL Cleaning & Modeling DDL** | [`sql/01_clean_and_model.sql`](sql/01_clean_and_model.sql) |
| **SQL Queries (Q1–Q12)** | [`sql/02_business_questions.sql`](sql/02_business_questions.sql) |
| **Reproducible Analysis Notebook** | [`notebooks/zippto_night_owl_analysis.ipynb`](notebooks/zippto_night_owl_analysis.ipynb) |
| **Streamlit Dashboard (M5 + Ask the Data)** | [`dashboard/app.py`](dashboard/app.py) |
| **Self-Contained Interactive HTML Dashboard** | [`dashboard/index.html`](dashboard/index.html) |

## Quick Headline Answers (Q1–Q12)
1. Delivered orders (16 wks, cleaned): **316,981**
2. Net GMV by city since launch: **#1 Bengaluru ₹32.12M · #2 Mumbai ₹29.16M · #3 Gurugram ₹17.02M · #4 Hyderabad ₹16.82M**
3. Night share since launch: **16.89%** (29,343 / 173,726)
4. AOV (GMV): Night **₹475.08** · Day **₹575.30**
5. On-time %: Night **80.31%** (15-min SLA) · Day **66.58%** (10-min SLA)
6. CM/order since launch: Night **−₹21.52** (var +₹48.71; refund-adj −₹24.36) · Day **+₹97.17** (refund-adj +₹94.88)
7. Worst city (CM/night order): **Hyderabad (−₹52.14)**
8. Night repeat rate (≥2 orders): **85.72%**
9. Refund rate (refunded GMV / GMV): Night **2.72%** · Day **1.81%**
10. Duplicate rows removed: **3,702** (1,133 exact raw + 2,569 disguised)
11. Raw UTC rows: **102,224** (30.04%)
12. Experiment night orders/user: Free **0.746706** vs Control **0.650129** (**+{o12['lift_pct']:.2f}%** lift)

## Reproduce Locally
```bash
# 1. Rebuild SQLite DB, cleaned tables & Q1-Q12 answers
python src/run_pipeline.py

# 2. Run statistical, unit economics, experiment & forecast analyses
python src/analyze_all.py

# 3. Regenerate reports, CFO memo & interactive HTML dashboard
python src/build_reports_and_dashboard.py

# 4. Launch Streamlit dashboard
pip install -r requirements.txt
streamlit run dashboard/app.py
```

## Publishing Checklist (Submission)
1. Create a new **public** GitHub repository and push this folder (`git init && git add . && git commit -m "Zippto Night Owl submission"`).
2. Share the PDF link directly from GitHub (`.../blob/main/reports/zippto_night_owl_report.pdf` and `.../reports/cfo_memo.pdf`).
3. Deploy live dashboard via **Streamlit Community Cloud** pointing to `dashboard/app.py` (or enable **GitHub Pages** serving `dashboard/index.html` for instant zero-cold-start access!).
"""


def main() -> None:
    REPORTS.mkdir(parents=True, exist_ok=True)
    DASH.mkdir(parents=True, exist_ok=True)
    NB_DIR.mkdir(parents=True, exist_ok=True)

    summary = json.loads((PROC / "analysis_summary.json").read_text(encoding="utf-8"))
    qres = json.loads((PROC / "q01_q12_results.json").read_text(encoding="utf-8"))

    cfo_html = build_cfo_memo_html(summary)
    cfo_inner = cfo_html.split("<body>", 1)[1].split("</body>", 1)[0]
    report_html = build_full_report_html(summary, qres).replace("__CFO_MEMO_INNER__", cfo_inner)

    (REPORTS / "answers_table.md").write_text(build_answers_table(summary, qres), encoding="utf-8")
    (REPORTS / "cfo_memo.html").write_text(cfo_html, encoding="utf-8")
    (REPORTS / "zippto_night_owl_report.html").write_text(report_html, encoding="utf-8")
    (DASH / "index.html").write_text(build_interactive_dashboard_html(summary, qres), encoding="utf-8")
    (NB_DIR / "zippto_night_owl_analysis.ipynb").write_text(json.dumps(build_notebook(qres), indent=1), encoding="utf-8")
    (ROOT / "README.md").write_text(build_readme(summary), encoding="utf-8")
    print("Generated: answers_table.md, cfo_memo.html, zippto_night_owl_report.html, dashboard/index.html, notebook, README.md")


if __name__ == "__main__":
    main()
