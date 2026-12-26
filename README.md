# Zippto Night Owl Analysis

**Decision question:** Are midnight–4 AM grocery orders making or losing money?

This repository contains a reproducible audit of the 16-week Zippto order dataset, including a cleaning audit, unit economics by hour band and city, the 12 business answers with SQL, experiment diagnostics, a four-week forecast, a day cross-sell analysis, and a Streamlit dashboard.

## Deliverables

- **Report and CFO memo:** `Zippto_Night_Owl_Report.pdf`
- **Public dashboard:** https://zipptonightowlanalysis-bymadhu.streamlit.app/
- **Public report:** https://github.com/PachaMadhu/zippto_night_owl_analysis/blob/main/Zippto_Night_Owl_Report.pdf
- **Dashboard source:** run `streamlit run app.py`
- **Python analysis:** `analysis.py`
- **12 answers and SQL:** `output/answer_table.csv`, `sql/zippto_12_answers.sql`
- **Cleaning SQL:** `sql/data_cleaning.sql`
- **Output tables:** `output/`
- **Four-week forecast:** `output/night_demand_forecast.csv`
- **Day cross-sell:** `output/night_day_cross_sell.csv`
- **City night-store cost allocation:** `output/night_store_cost_by_city.csv`

## Run locally

```powershell
python -m pip install -r requirements.txt
python analysis.py
python generate_report.py
streamlit run app.py
```

Run the focused checks with `python -m unittest discover -s tests`.

## Definitions and methods

- **Night:** orders placed from 00:00:00 through 03:59:59 IST; 04:00 orders are day orders.
- **Post-launch:** orders placed on or after 28 September 2026, 00:00 IST.
- **Contribution margin:** 22% of (net GMV less discount), plus delivery fee, less rider cost by order hour, packaging, and each city's post-launch night-store fixed-cost pool. City pools include every night-enabled store-night, including nights with no orders, and are allocated over that city's post-launch night orders.
- **Experiment:** analyze all assigned users, including zero-night-order users, for conversion, night frequency, and margin per assigned user. AOV is conditional on a delivered night order. Welch intervals/tests are reported for continuous outcomes; conversion is compared as a risk difference.
- **Randomization diagnostics:** compare assigned-city composition and signup age between groups. Balance checks cannot prove randomization or exclude unmeasured imbalance.
- **Forecast:** a transparent linear trend over weekly post-launch night delivered-order counts, projected four weeks ahead with a 95% prediction interval. Treat it as a baseline, not a causal or operational forecast.
- **Cross-sell:** compare daytime activity for assigned users with versus without a post-launch night order. This is descriptive because night-buyer status is not randomized.

## Cleaning summary

1. Keep one row per `order_id`; remove 3,702 duplicate rows.
2. The raw file contains 917 test-flagged rows; after deduplication, 900 test rows remain to exclude.
3. Normalize Bengaluru/Bangalore/BLR, Mumbai/Bombay, Gurugram/Gurgaon and Hyderabad/Hyd.
4. Convert `Z`/`legacy_pos` timestamps to IST; treat app timestamps as IST.
5. Exclude cancelled rows and analyse delivered orders.
6. Match refund rows by base `order_id` and subtract refunded GMV from net GMV.

The exact counts before/after each cleaning step are regenerated in `output/data_quality_details.csv`. Run `analysis.py` after changing inputs to regenerate all result tables and the dashboard's derived outputs.
