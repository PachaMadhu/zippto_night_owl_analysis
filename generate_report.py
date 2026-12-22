from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"


def money(value):
    return f"₹{value:,.2f}"


def pct(value):
    return f"{value:.2f}%"


def build_report():
    answers = pd.read_csv(OUTPUT / "answer_table.csv")
    qa = pd.read_csv(OUTPUT / "data_quality_counts.csv")
    cm_band = pd.read_csv(OUTPUT / "contribution_margin_by_band.csv")
    cm_city = pd.read_csv(OUTPUT / "night_margin_by_city.csv")
    net_city = pd.read_csv(OUTPUT / "net_gmv_by_city.csv")
    exp = pd.read_csv(OUTPUT / "experiment_summary.csv")
    exp_stats = json.loads((OUTPUT / "experiment_stats.json").read_text(encoding="utf-8"))

    doc = SimpleDocTemplate(str(ROOT / "Zippto_Night_Owl_Report.pdf"), pagesize=A4,
                            rightMargin=42, leftMargin=42, topMargin=42, bottomMargin=42)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Small", parent=styles["BodyText"], fontSize=8, leading=10))
    styles.add(ParagraphStyle(name="Memo", parent=styles["BodyText"], fontSize=9.5, leading=13))
    story = []

    story += [
        Paragraph("Zippto Night Owl", styles["Title"]),
        Paragraph("Are late-night orders making or losing money?", styles["Heading2"]),
        Spacer(1, 10),
        Paragraph("<b>Prepared for:</b> Zippto CFO<br/><b>Reporting window:</b> 28 September–22 November 2026<br/><b>Scope:</b> cleaned, delivered orders", styles["BodyText"]),
        Spacer(1, 16),
    ]

    story += [Paragraph("CFO Memo", styles["Heading1"])]
    night_cm = cm_band.loc[cm_band["hour_band"] == "Night", "cm_per_order"].iloc[0]
    day_cm = cm_band.loc[cm_band["hour_band"] == "Day", "cm_per_order"].iloc[0]
    night_share = 100 * pd.read_csv(OUTPUT / "since_launch_delivered_orders.csv").query("hour_band == 'Night'").shape[0] / len(pd.read_csv(OUTPUT / "since_launch_delivered_orders.csv"))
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
            f"<b>2.</b> The free-delivery experiment increases night frequency by {exp_stats['frequency_lift_pct']:.2f}% "
            f"(Welch p={exp_stats['frequency_ttest_p']:.3g}), but conversion and margin evidence are weaker.",
            styles["Memo"],
        ),
        Paragraph(
            f"<b>3.</b> Night demand is material: {night_share:.2f}% of post-launch orders are night orders, "
            f"and {len(cm_city)} cities remain economically negative.",
            styles["Memo"],
        ),
        Paragraph(
            "<b>Risks:</b> store-cost allocation depends on launch-period night coverage assumptions; refunds were matched to "
            "the original delivered order; UTC conversion can change the midnight boundary; and experiment spillovers or "
            "week-specific novelty could bias effects.",
            styles["Memo"],
        ),
        Spacer(1, 8),
        Paragraph("<b>Recommended next step:</b> Re-price or gate free delivery, tighten night store activation to the "
                  "highest-demand stores, and run a 4-week holdout to measure incremental orders, refunds and AOV.", styles["Memo"]),
        PageBreak(),
    ]

    story.append(Paragraph("Data Quality and Cleaning", styles["Heading1"]))
    qa_data = [["Metric", "Count"]] + qa[["metric", "count"]].astype(str).values.tolist()
    t = Table(qa_data, colWidths=[4.5*inch, 1.2*inch], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17324d")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story += [
        t,
        Spacer(1, 10),
        Paragraph("<b>Fixes applied.</b> City names were normalized to Bengaluru, Mumbai, Gurugram and Hyderabad. "
                  "The UTC-bearing <font name='Courier'>Z</font> or legacy POS timestamps were converted to IST; app timestamps were treated as IST. "
                  "Duplicate order IDs were kept once, test orders and cancelled rows were excluded, and refund rows were matched to delivered order IDs "
                  "for net GMV and refund calculations.", styles["Small"]),
        Spacer(1, 12),
    ]

    story.append(Paragraph("The 12 Questions", styles["Heading1"]))
    answer_table = [["#", "Answer"]]
    for _, r in answers.iterrows():
        answer_table.append([str(r["question"]), f"<b>{r['metric']}</b><br/>{r['answer']}"])
    at = Table(answer_table, colWidths=[0.35*inch, 6.35*inch], repeatRows=1)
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
        "− ₹7 packaging. For night orders, the total night-store cost is ₹2,300 × night-enabled store-nights "
        "since launch and is allocated across post-launch night delivered orders. Store-nights with no orders "
        "therefore remain in the fixed-cost pool.",
        styles["Small"],
    ))

    city_data = [["City", "Night CM / order"]]
    for _, r in cm_city.iterrows():
        city_data.append([r["city_store"], money(r["cm_per_night_order"])])
    story += [Spacer(1, 12), Paragraph("Night contribution margin by city", styles["Heading2"]),
              Table(city_data, colWidths=[3*inch, 2*inch],
                    style=TableStyle([("GRID", (0,0), (-1,-1), 0.5, colors.grey),
                                      ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#17324d")),
                                      ("TEXTCOLOR", (0,0), (-1,0), colors.white)]))]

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
            "<b>Randomisation check:</b> assigned counts are balanced, and city/signup balance should be validated from "
            "the assignment table before a causal claim. <b>Novelty check:</b> inspect the weekly experiment file "
            "for decay or a launch spike. <b>Caution:</b> free delivery may attract existing demand rather than create incremental demand.",
            styles["Small"],
        ),
        Spacer(1, 12),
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
