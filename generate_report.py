from __future__ import annotations

import json
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, LongTable, TableStyle, PageBreak


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"


def money(value):
    return f"INR {value:,.2f}"


def pct(value):
    return f"{value:.2f}%"


def build_report():
    answers = pd.read_csv(OUTPUT / "answer_table.csv")
    qa = pd.read_csv(OUTPUT / "data_quality_details.csv")
    cm_band = pd.read_csv(OUTPUT / "contribution_margin_by_band.csv")
    cm_city = pd.read_csv(OUTPUT / "night_margin_by_city.csv")
    cm_city_band = pd.read_csv(OUTPUT / "contribution_margin_by_city_band.csv")
    store_cost_city = pd.read_csv(OUTPUT / "night_store_cost_by_city.csv")
    exp = pd.read_csv(OUTPUT / "experiment_summary.csv")
    cross_sell = pd.read_csv(OUTPUT / "night_day_cross_sell.csv")
    forecast = pd.read_csv(OUTPUT / "night_demand_forecast.csv")
    balance = pd.read_csv(OUTPUT / "experiment_randomization_balance.csv")
    exp_stats = json.loads((OUTPUT / "experiment_stats.json").read_text(encoding="utf-8"))

    doc = SimpleDocTemplate(str(ROOT / "Zippto_Night_Owl_Report.pdf"), pagesize=A4,
                            rightMargin=42, leftMargin=42, topMargin=42, bottomMargin=42)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Small", parent=styles["BodyText"], fontSize=8, leading=10))
    styles.add(ParagraphStyle(name="Memo", parent=styles["BodyText"], fontSize=9.2, leading=12))
    styles.add(ParagraphStyle(name="SQL", parent=styles["Code"], fontSize=6, leading=7, wordWrap="CJK"))
    story = []

    story += [
        Paragraph("Zippto Night Owl", styles["Title"]),
        Paragraph("Are late-night orders making or losing money?", styles["Heading2"]),
        Spacer(1, 10),
        Paragraph("<b>Prepared for:</b> Zippto CFO<br/><b>Reporting window:</b> 28 September–22 November 2026<br/><b>Scope:</b> cleaned, delivered orders; night is 00:00–03:59 IST", styles["BodyText"]),
        Spacer(1, 16),
    ]

    story += [Paragraph("CFO Memo", styles["Heading1"])]
    night_cm = cm_band.loc[cm_band["hour_band"] == "Night", "cm_per_order"].iloc[0]
    day_cm = cm_band.loc[cm_band["hour_band"] == "Day", "cm_per_order"].iloc[0]
    night_share = 100 * pd.read_csv(OUTPUT / "since_launch_delivered_orders.csv").query("hour_band == 'Night'").shape[0] / len(pd.read_csv(OUTPUT / "since_launch_delivered_orders.csv"))
    night_repeat_rate = float(answers.loc[answers["question"].eq(8), "answer"].iloc[0])
    story += [
        Paragraph(
            "<b>Decision:</b> Do not scale the current 00:00–04:00 promise in its present form. "
            "Treat night delivery as a controlled, city-level pilot until fixed store costs and night order economics improve.",
            styles["Memo"],
        ),
        Paragraph(
            f"<b>1.</b> Night orders lose {money(-night_cm)} per order, after rider, packaging and allocated night-store costs; "
            f"day orders contribute {money(day_cm)} per order.",
            styles["Memo"],
        ),
        Paragraph(
            f"<b>2.</b> Free delivery changes night frequency by {exp_stats['frequency_lift_pct']:.2f}% "
            f"(95% CI for difference {exp_stats['frequency_ci_low']:.3f} to {exp_stats['frequency_ci_high']:.3f} orders/user; "
            f"p={exp_stats['frequency_ttest_p']:.3g}), but reduces margin by {money(-exp_stats['margin_effect']['difference'])} "
            f"per assigned user (95% CI {money(exp_stats['margin_effect']['ci_low'])} to {money(exp_stats['margin_effect']['ci_high'])}; "
            f"p={exp_stats['margin_effect']['p_value']:.3g}). Conversion difference is {exp_stats['conversion_diff_pct_points']:.2f} pp "
            f"(p={exp_stats['conversion_p']:.3f}).",
            styles["Memo"],
        ),
        Paragraph(
            f"<b>3.</b> Night is {night_share:.2f}% of post-launch orders and repeat rate is "
            f"{night_repeat_rate:.2f}%; however, the free-delivery frequency gap "
            "shrinks to near zero in the last observed week.",
            styles["Memo"],
        ),
        Paragraph(
            f"<b>Risks:</b> assigned groups differ in mean signup age by {abs(exp_stats['signup_age_effect']['difference']):.2f} days "
            f"(p={exp_stats['signup_age_effect']['p_value']:.3g}); city composition is balanced on the measured check, but "
            "unmeasured imbalance and experiment spillovers remain possible. Store-cost allocation depends on night coverage; "
            "UTC conversion changes midnight classification; and observed novelty decay may not persist.",
            styles["Memo"],
        ),
        Spacer(1, 8),
        Paragraph(f"<b>Recommended next step:</b> Do not scale blanket free delivery. Pilot targeted night coverage and pricing first "
                  f"({cm_city.iloc[0]['city']} has the worst city-allocated night margin), then run a longer randomized holdout with pre-specified margin and retention guardrails.", styles["Memo"]),
        PageBreak(),
    ]

    story.append(Paragraph("Data Quality and Cleaning", styles["Heading1"]))
    qa_data = [["Issue", "Before", "Rows affected", "After", "Fix"]]
    for _, row in qa.iterrows():
        qa_data.append([
            Paragraph(escape(str(row["issue"])), styles["Small"]),
            str(row["before"]),
            str(row["rows_affected"]),
            str(row["after"]),
            Paragraph(escape(str(row["fix"])), styles["Small"]),
        ])
    t = LongTable(qa_data, colWidths=[1.05*inch, 0.62*inch, 0.8*inch, 0.62*inch, 2.85*inch], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17324d")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story += [
        t,
        Spacer(1, 10),
        Paragraph(
            f"Raw rows: {int(pd.read_csv(OUTPUT / 'data_quality_counts.csv').set_index('metric').loc['Raw rows', 'count']):,}. "
            "City spellings are normalized; timestamp conversions happen before applying the 00:00–03:59 IST night boundary. "
            "Refund rows are linked to their original delivered order and are not counted as separate delivered orders.",
            styles["Small"],
        ),
        Spacer(1, 12),
    ]

    story.append(Paragraph("The 12 Questions", styles["Heading1"]))
    answer_table = [["#", "Answer", "Query used"]]
    for _, r in answers.iterrows():
        answer = Paragraph(
            f"<b>{escape(str(r['metric']))}</b><br/>{escape(str(r['answer']))}",
            styles["Small"],
        )
        query = Paragraph(escape(str(r["query"])), styles["SQL"])
        answer_table.append([str(r["question"]), answer, query])
    at = LongTable(answer_table, colWidths=[0.35*inch, 1.75*inch, 4.3*inch], repeatRows=1)
    at.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17324d")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(at)
    story.append(PageBreak())

    story.append(Paragraph("Unit Economics", styles["Heading1"]))
    cm_data = [["Band", "Orders", "CM / order"]]
    for _, r in cm_band.iterrows():
        cm_data.append([r["hour_band"], f"{int(r['orders']):,}", money(r["cm_per_order"])])
    cm_table = Table(cm_data, colWidths=[1.5*inch, 1.5*inch, 2*inch])
    cm_table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17324d")),
                                  ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                  ("GRID", (0, 0), (-1, -1), 0.5, colors.grey)]))
    story += [cm_table, Spacer(1, 12)]

    story.append(Paragraph(
        "<b>Margin formula:</b> 22% × (net GMV − discount) + delivery fee − rider cost by placement hour "
        "− INR 7 packaging. Each city's night-store pool is INR 2,300 × that city's night-enabled store-nights "
        "since launch, allocated across that city's post-launch night delivered orders. Empty store-nights remain "
        "in the city's fixed-cost pool.",
        styles["Small"],
    ))

    city_data = [["City", "Night orders", "Night CM / order"]]
    for _, row in cm_city.iterrows():
        city_data.append([row["city"], f"{int(row['night_orders']):,}", money(row["cm_per_night_order"])])
    story += [Spacer(1, 12), Paragraph("Night contribution margin by city", styles["Heading2"]),
              Table(city_data, colWidths=[2*inch, 1.5*inch, 2*inch],
                    style=TableStyle([("GRID", (0,0), (-1,-1), 0.5, colors.grey),
                                      ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#17324d")),
                                      ("TEXTCOLOR", (0,0), (-1,0), colors.white)]))]
    city_band_data = [["City", "Band", "Orders", "CM / order"]]
    for _, row in cm_city_band.iterrows():
        city_band_data.append([row["city"], row["hour_band"], f"{int(row['orders']):,}", money(row["cm_per_order"])])
    story += [
        Spacer(1, 10),
        Paragraph("Contribution margin by city and hour band", styles["Heading2"]),
        Table(city_band_data, colWidths=[1.5*inch, 1.3*inch, 1.3*inch, 1.5*inch],
              style=TableStyle([("GRID", (0,0), (-1,-1), 0.5, colors.grey),
                                ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#17324d")),
                                ("TEXTCOLOR", (0,0), (-1,0), colors.white)])),
    ]
    store_cost_data = [["City", "Night-enabled stores", "Store-nights", "Fixed cost", "Cost / night order"]]
    for _, row in store_cost_city.iterrows():
        store_cost_data.append([
            row["city"],
            str(int(row["night_enabled_stores"])),
            f"{int(row['store_nights']):,}",
            money(row["night_store_cost"]),
            money(row["store_cost_per_night_order"]),
        ])
    story += [
        Spacer(1, 10),
        Paragraph("Night store-cost allocation by city", styles["Heading2"]),
        Table(store_cost_data, colWidths=[1.15*inch, 1.25*inch, 1.0*inch, 1.25*inch, 1.45*inch],
              style=TableStyle([("GRID", (0,0), (-1,-1), 0.5, colors.grey),
                                ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#17324d")),
                                ("TEXTCOLOR", (0,0), (-1,0), colors.white)])),
    ]

    story.append(PageBreak())
    story.append(Paragraph("Experiment Readout", styles["Heading1"]))
    story += [
        Paragraph(
            f"Night orders per assigned user: <b>free delivery {exp.set_index('experiment_group').loc['free_delivery', 'orders_per_assigned_user']:.3f}</b>, "
            f"<b>control {exp.set_index('experiment_group').loc['control', 'orders_per_assigned_user']:.3f}</b>; "
            f"lift <b>{exp_stats['frequency_lift_pct']:.2f}%</b>. Welch two-sample p-value "
            f"<b>{exp_stats['frequency_ttest_p']:.3g}</b>.",
            styles["BodyText"],
        ),
        Spacer(1, 8),
        Paragraph(
            f"Conversion difference: {exp_stats['conversion_diff_pct_points']:.2f} percentage points "
            f"(95% CI {exp_stats['conversion_ci_low_pct_points']:.2f} to {exp_stats['conversion_ci_high_pct_points']:.2f}; "
            f"p={exp_stats['conversion_p']:.3f}).",
            styles["BodyText"],
        ),
        Paragraph(
            f"AOV: free delivery {money(exp_stats['aov']['free_delivery'])}; control {money(exp_stats['aov']['control'])}.",
            styles["BodyText"],
        ),
        Paragraph(
            f"Margin per assigned user: free delivery {money(exp_stats['margin_per_assigned_user']['free_delivery'])}; "
            f"control {money(exp_stats['margin_per_assigned_user']['control'])}.",
            styles["BodyText"],
        ),
        Paragraph(
            f"Frequency difference (free − control): {exp_stats['frequency_diff']:.3f} orders/user "
            f"(95% CI {exp_stats['frequency_ci_low']:.3f} to {exp_stats['frequency_ci_high']:.3f}; "
            f"p={exp_stats['frequency_ttest_p']:.3g}). AOV difference: INR {exp_stats['aov_effect']['difference']:.2f} "
            f"(95% CI INR {exp_stats['aov_effect']['ci_low']:.2f} to INR {exp_stats['aov_effect']['ci_high']:.2f}; "
            f"p={exp_stats['aov_effect']['p_value']:.3g}).",
            styles["Small"],
        ),
        Paragraph(
            f"Margin per assigned user difference: INR {exp_stats['margin_effect']['difference']:.2f} "
            f"(95% CI INR {exp_stats['margin_effect']['ci_low']:.2f} to INR {exp_stats['margin_effect']['ci_high']:.2f}; "
            f"p={exp_stats['margin_effect']['p_value']:.3g}).",
            styles["Small"],
        ),
        Paragraph(
            f"<b>Randomisation checks:</b> city composition chi-square p={exp_stats['city_balance_chi2_p']:.3g}; "
            f"signup-age difference p={exp_stats['signup_age_effect']['p_value']:.3g}. "
            "These checks cannot prove random assignment or exclude unmeasured imbalance.",
            styles["Small"],
        ),
        Table(
            [["Group", "Assigned users", "Share", "Mean signup age (days)"]] + [
                [row["experiment_group"], f"{int(row['assigned_users']):,}", pct(row["share_pct"]), f"{row['mean_signup_age_days']:.1f}"]
                for _, row in balance.iterrows()
            ],
            colWidths=[1.8*inch, 1.4*inch, 1.1*inch, 2.0*inch],
            style=TableStyle([("GRID", (0,0), (-1,-1), 0.5, colors.grey),
                              ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#17324d")),
                              ("TEXTCOLOR", (0,0), (-1,0), colors.white)]),
        ),
        Paragraph(
            "<b>Novelty trend:</b> weekly orders per assigned user use every assigned customer as the denominator, including zero-order users. "
            f"Treatment changes from {exp_stats['novelty_first_week_orders_per_assigned_user']['free_delivery']:.3f} vs "
            f"{exp_stats['novelty_first_week_orders_per_assigned_user']['control']:.3f} in week one to "
            f"{exp_stats['novelty_last_week_orders_per_assigned_user']['free_delivery']:.3f} vs "
            f"{exp_stats['novelty_last_week_orders_per_assigned_user']['control']:.3f} in the last week.",
            styles["Small"],
        ),
        Paragraph(
            "<b>Caution:</b> free delivery may shift existing demand rather than create incremental demand, and the post-treatment buyer split is descriptive.",
            styles["Small"],
        ),
        Spacer(1, 12),
        Paragraph("Bonus: daytime cross-sell and demand forecast", styles["Heading1"]),
        Paragraph(
            "The table below compares daytime purchasing between customers with and without a post-launch night order. "
            "It is descriptive, not causal. The forecast is a four-week linear trend baseline from eight post-launch weekly observations; "
            "its 95% prediction intervals reflect historical residual variation and do not account for promotions, holidays, or operational changes.",
            styles["Small"],
        ),
        Table(
            [["Cohort", "Users", "Day-active", "Day orders / user"]] + [
                [row["cohort"], f"{int(row['assigned_users']):,}", pct(row["daytime_active_pct"]), f"{row['day_orders_per_assigned_user']:.3f}"]
                for _, row in cross_sell.iterrows()
            ],
            colWidths=[2.1*inch, 1.1*inch, 1.4*inch, 1.7*inch],
            style=TableStyle([("GRID", (0,0), (-1,-1), 0.5, colors.grey),
                              ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#17324d")),
                              ("TEXTCOLOR", (0,0), (-1,0), colors.white)]),
        ),
        Table(
            [["Week", "Forecast orders", "95% PI low", "95% PI high"]] + [
                [str(row["week_start"]), f"{row['forecast_orders']:.0f}", f"{row['lower_95']:.0f}", f"{row['upper_95']:.0f}"]
                for _, row in forecast.iterrows()
            ],
            colWidths=[1.5*inch, 1.5*inch, 1.4*inch, 1.4*inch],
            style=TableStyle([("GRID", (0,0), (-1,-1), 0.5, colors.grey),
                              ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#17324d")),
                              ("TEXTCOLOR", (0,0), (-1,0), colors.white)]),
        ),
        Paragraph("AI Judgment", styles["Heading1"]),
        Paragraph(
            "<b>Where AI helped:</b> accelerated data profiling, drafted cleaning and SQL logic, and suggested a Streamlit "
            "dashboard structure. <b>How checked:</b> every answer was reproduced by SQL/Python, totals were reconciled to raw counts, "
            "and filter slices were spot-checked against CSV exports.",
            styles["BodyText"],
        ),
        Paragraph(
            "<b>One place AI was wrong:</b> an initial margin draft treated night-store cost as zero unless a night order existed "
            "at the store. It overlooked store-nights with no orders and was corrected to retain the full fixed-cost pool.",
            styles["BodyText"],
        ),
    ]

    doc.build(story)


if __name__ == "__main__":
    build_report()
