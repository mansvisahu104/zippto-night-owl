# Zippto Night Owl — Data Analyst Build (Round 2)

**Does midnight-to-4 AM delivery burn cash or build a habit?**
This repository contains the complete, reproducible end-to-end analysis, SQL cleaning pipeline, statistical experiment readout, bonus forecast & halo check, interactive dashboards, full report PDF, and 1-page CFO memo.

## Executive Verdict
- **Keep Night Owl alive, end unconditional free delivery, and consolidate Gurugram & Hyderabad (4 → 2 night stores/city).**
- Night orders earn **+₹48.71/order variable margin** in every city with an **85.7% repeat rate**, but lose **−₹21.52/order fully loaded** (−₹6.32L over 8 weeks / −₹41.0L/yr) due to low store density in HYD (22.6/sn) and GUR (23.4/sn) vs **47.2 break-even**.
- Free delivery lifted night orders/user by **+14.86%** (W9–16, p=1.66e-10), **but destroyed −₹12.48 variable CM/user (p<0.0001)** with zero AOV lift, and its weekly lift **decayed from +36.6% (W9) to −0.03% (W16)**.
- Daytime halo claim is **not supported** (DiD −0.053 orders/user, p=0.09; RCT DiD +0.039, p=0.13).

## Live Links
- **Repository:** https://github.com/mansvisahu104/zippto-night-owl
- **Live Interactive Dashboard (no login):** https://mansvisahu104.github.io/zippto-night-owl/dashboard/index.html
- **Full Analytics Report PDF (incl. 1-page CFO Memo on Page 2):** https://github.com/mansvisahu104/zippto-night-owl/blob/main/reports/zippto_night_owl_report.pdf

## Key Deliverables
| Deliverable | Path |
|---|---|
| **1-Page CFO Memo (PDF)** | [`reports/cfo_memo.pdf`](reports/cfo_memo.pdf) |
| **Full Analytics Report (PDF, M1–M7 + Bonus)** | [`reports/zippto_night_owl_report.pdf`](reports/zippto_night_owl_report.pdf) |
| **12 Business Questions & SQL Table** | [`reports/answers_table.md`](reports/answers_table.md) |
| **Walkthrough Prep Notes** | [`docs/walkthrough_notes.md`](docs/walkthrough_notes.md) |
| **SQL Cleaning & Modeling DDL** | [`sql/01_clean_and_model.sql`](sql/01_clean_and_model.sql) |
| **SQL Queries (Q1–Q12)** | [`sql/02_business_questions.sql`](sql/02_business_questions.sql) |
| **Reproducible Analysis Notebook** | [`notebooks/zippto_night_owl_analysis.ipynb`](notebooks/zippto_night_owl_analysis.ipynb) |
| **Streamlit Dashboard (M5 + Ask the Data)** | [`dashboard/app.py`](dashboard/app.py) |
| **Self-Contained Interactive HTML Dashboard** | [`dashboard/index.html`](dashboard/index.html) |

## Quick Headline Answers (Q1–Q12)
1. Delivered orders (16 wks, cleaned): **316,981**
2. Net GMV by city since launch: **#1 Bengaluru ₹32,123,771.74 · #2 Mumbai ₹29,164,027.49 · #3 Gurugram ₹17,017,372.66 · #4 Hyderabad ₹16,815,852.52**
3. Night share since launch: **16.8904%** (29,343 / 173,726)
4. AOV (GMV): Night **₹475.08** · Day **₹575.30**
5. On-time %: Night **80.3122%** (15-min SLA) · Day **66.5840%** (10-min SLA)
6. CM/order since launch: Night **−₹21.52** (var +₹48.71; refund-adj −₹24.36) · Day **+₹97.17** (refund-adj +₹94.88)
7. Worst city (CM/night order): **Hyderabad (−₹52.14)**
8. Night repeat rate (≥2 orders): **85.7159%**
9. Refund rate (refunded GMV / GMV): Night **2.7188%** · Day **1.8104%**
10. Duplicate rows removed: **3,702** (1,133 exact raw + 2,569 disguised)
11. Raw UTC rows: **102,224** (30.04%)
12. Experiment night orders/user: Free **0.746706** vs Control **0.650129** (**+14.8550%** lift)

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
1. Push `main` to `https://github.com/mansvisahu104/zippto-night-owl` (`git push -u origin main`).
2. Enable **GitHub Pages**: Settings → Pages → Source: **Deploy from a branch** → `main` / `/ (root)` → Save.
3. Verify all 3 links in an **Incognito** window before submitting.
