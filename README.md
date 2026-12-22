# Zippto Night Owl Analysis

**Decision question:** Are midnight–4 AM grocery orders making or losing money?

This repository contains a reproducible audit of the 16-week Zippto order dataset, including cleaning decisions, unit economics, the 12 business answers, experiment analysis and a Streamlit dashboard.

## Deliverables

- **Report and CFO memo:** `Zippto_Night_Owl_Report.pdf`
- **Dashboard:** run `streamlit run app.py`
- **Python analysis:** `analysis.py`
- **SQL answers:** `sql/zippto_12_answers.sql`
- **Cleaning SQL:** `sql/data_cleaning.sql`
- **Output tables:** `output/`

## Run locally

```powershell
python -m pip install pandas numpy scipy statsmodels streamlit plotly matplotlib reportlab
python analysis.py
python generate_report.py
streamlit run app.py
```

## Key findings

- Night margin: **-₹24.36 per delivered order**
- Day margin: **₹94.89 per delivered order**
- Night repeat rate: **85.72%**
- Free delivery: **0.7467 night orders per assigned user**
- Control: **0.6501 night orders per assigned user**
- Frequency lift: **14.85%**

## Cleaning summary

1. Keep one row per `order_id`; remove 3,702 duplicate rows.
2. Remove 917 test rows.
3. Normalize Bengaluru/Bangalore/BLR, Mumbai/Bombay, Gurugram/Gurgaon and Hyderabad/Hyd.
4. Convert `Z`/`legacy_pos` timestamps to IST; treat app timestamps as IST.
5. Exclude cancelled rows and analyse delivered orders.
6. Match refund rows by base `order_id` and subtract refunded GMV from net GMV.

## Margin method

Net revenue = 22% × (net GMV − discount) + delivery fee.  
Contribution margin = net revenue − rider cost by placement hour − ₹7 packaging − allocated night-store cost.

Night-store cost = ₹2,300 × each night-enabled store-night since 28 September 2026. The pool is spread across night delivered orders. Store-nights with no orders remain in the fixed-cost pool.

## Experiment caution

The 14.85% frequency lift is statistically significant, but conversion evidence is not significant. A causal result can still be wrong if assignment, spillovers, seasonality or novelty are unaccounted for.
