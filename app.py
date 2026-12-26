import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from analysis import forecast_four_weeks, mean_difference_test


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"
DATA = OUTPUT / "since_launch_delivered_orders.csv"

st.set_page_config(page_title="Zippto Night Owl", page_icon="🦉", layout="wide")


@st.cache_data
def load_data():
    df = pd.read_csv(DATA)
    assignment = pd.read_csv(ROOT / "experiment_assignment.csv")
    customers = pd.read_csv(ROOT / "customers.csv", usecols=["customer_id", "city"])
    assignment = assignment.merge(customers, on="customer_id", how="left", validate="one_to_one")
    df = df.merge(assignment[["customer_id", "experiment_group"]], on="customer_id", how="left", validate="many_to_one")
    df["city"] = df["city_store"].fillna(df["city"])
    df["week_start"] = pd.to_datetime(df["week_start"])
    return df, assignment


df, assignment = load_data()
st.title("🦉 Zippto Night Owl")
st.caption("Are late-night orders building a habit—or burning contribution margin?")

with st.sidebar:
    st.subheader("Explore the post-launch cohort")
    cities = st.multiselect("City (order/store)", sorted(df["city"].dropna().unique()), default=sorted(df["city"].dropna().unique()))
    bands = st.multiselect("Hour band", ["Night", "Day"], default=["Night", "Day"])
    weeks = sorted(df["week_start"].dt.strftime("%Y-%m-%d").unique())
    selected_weeks = st.multiselect("Week", weeks, default=weeks)
    groups = sorted(df["experiment_group"].dropna().unique())
    selected_groups = st.multiselect("Experiment group", groups, default=groups)

filtered = df[
    df["city"].isin(cities)
    & df["hour_band"].isin(bands)
    & df["week_start"].dt.strftime("%Y-%m-%d").isin(selected_weeks)
    & df["experiment_group"].isin(selected_groups)
].copy()

orders = len(filtered)
gmv = filtered["gmv_abs"].sum()
net_gmv = filtered["net_gmv"].sum()
aov = gmv / orders if orders else 0
margin_per_order = filtered["contribution_margin"].mean() if orders else 0
on_time = 100 * filtered["delivered_minutes"].le(filtered["promised_minutes"]).mean() if orders else 0
night_orders = filtered[filtered["hour_band"].eq("Night")]
night_counts = night_orders.groupby("customer_id").size()
repeat_rate = 100 * night_counts.ge(2).sum() / len(night_counts) if len(night_counts) else 0

st.info(
    "Portfolio baseline: night delivery is contribution-negative after rider, packaging, and store-night costs. "
    "The selected filters below let you examine where the loss is concentrated."
)
cards = st.columns(6)
for card, label, value in zip(
    cards,
    ["Orders", "Net GMV", "AOV", "Margin / order", "Night repeat", "On-time"],
    [f"{orders:,}", f"₹{net_gmv:,.0f}", f"₹{aov:,.2f}", f"₹{margin_per_order:,.2f}", f"{repeat_rate:.1f}%", f"{on_time:.1f}%"],
):
    card.metric(label, value)

overview, experiment_tab, bonus_tab, details_tab = st.tabs(
    ["Economics", "Experiment", "Bonus analysis", "Order & quality detail"]
)

with overview:
    city_band = filtered.groupby(["city", "hour_band"], as_index=False).agg(
        orders=("order_id", "count"),
        net_gmv=("net_gmv", "sum"),
        margin=("contribution_margin", "sum"),
        net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost_per_order", "sum"),
        packaging_cost=("packaging_cost", "sum"),
        store_cost=("store_cost", "sum"),
    )
    city_band["cm_per_order"] = city_band["margin"] / city_band["orders"]
    left, right = st.columns(2)
    left.plotly_chart(
        px.bar(city_band, x="city", y="net_gmv", color="hour_band", barmode="group", title="Net GMV by city and hour band"),
        use_container_width=True,
    )
    right.plotly_chart(
        px.bar(city_band, x="city", y="cm_per_order", color="hour_band", barmode="group", title="Contribution margin / order by city"),
        use_container_width=True,
    )
    st.subheader("City × hour-band unit economics")
    st.dataframe(
        city_band[
            ["city", "hour_band", "orders", "net_revenue", "rider_cost", "packaging_cost", "store_cost", "margin", "cm_per_order"]
        ].rename(columns={
            "city": "City",
            "hour_band": "Hour band",
            "orders": "Orders",
            "net_revenue": "Net revenue (₹)",
            "rider_cost": "Rider (₹)",
            "packaging_cost": "Packaging (₹)",
            "store_cost": "Night store (₹)",
            "margin": "Contribution margin (₹)",
            "cm_per_order": "CM / order (₹)",
        }).style.format({
            "Net revenue (₹)": "{:,.0f}",
            "Rider (₹)": "{:,.0f}",
            "Packaging (₹)": "{:,.0f}",
            "Night store (₹)": "{:,.0f}",
            "Contribution margin (₹)": "{:,.0f}",
            "CM / order (₹)": "{:,.2f}",
        }),
        use_container_width=True,
        hide_index=True,
    )
    band_totals = filtered.groupby("hour_band", as_index=False).agg(
        orders=("order_id", "count"),
        net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost_per_order", "sum"),
        packaging_cost=("packaging_cost", "sum"),
        store_cost=("store_cost", "sum"),
        margin=("contribution_margin", "sum"),
    )
    components = ["net_revenue", "rider_cost", "packaging_cost", "store_cost", "margin"]
    available_components = [column for column in components if column in band_totals]
    bridge = band_totals.melt(id_vars="hour_band", value_vars=available_components, var_name="component", value_name="inr")
    bridge.loc[bridge["component"].isin(["rider_cost", "packaging_cost", "store_cost"]), "inr"] *= -1
    st.plotly_chart(
        px.bar(bridge, x="hour_band", y="inr", color="component", barmode="group", title="Margin build-up (₹, selected orders)"),
        use_container_width=True,
    )
    st.caption("Net revenue − rider − packaging − allocated night-store cost = contribution margin. Day store cost is zero.")
    trend = filtered.groupby(["week_start", "hour_band"], as_index=False).agg(orders=("order_id", "count"))
    st.plotly_chart(
        px.line(trend, x="week_start", y="orders", color="hour_band", markers=True, title="Weekly delivered orders"),
        use_container_width=True,
    )

with experiment_tab:
    st.subheader("Free delivery vs control")
    st.caption(
        "Frequency and margin use every assigned customer in the selected home-city and experiment-group cohorts, "
        "including zero-order users. AOV is conditional on a delivered night order."
    )
    selected_assignees = assignment[
        assignment["city"].isin(cities) & assignment["experiment_group"].isin(selected_groups)
    ].copy()
    exp_orders = filtered[filtered["hour_band"].eq("Night")]
    user_orders = exp_orders.groupby(["experiment_group", "customer_id"]).agg(
        night_orders=("order_id", "count"),
        night_margin=("contribution_margin", "sum"),
    ).reset_index()
    exp_users = selected_assignees.merge(
        user_orders, on=["experiment_group", "customer_id"], how="left", validate="one_to_one"
    )
    exp_users[["night_orders", "night_margin"]] = exp_users[["night_orders", "night_margin"]].fillna(0)
    exp_summary = exp_users.groupby("experiment_group").agg(
        assigned_users=("customer_id", "nunique"),
        night_orders=("night_orders", "sum"),
        orders_per_assigned_user=("night_orders", "mean"),
        conversion_pct=("night_orders", lambda values: 100 * values.gt(0).mean()),
        margin_per_assigned_user=("night_margin", "mean"),
    )
    if not exp_orders.empty:
        exp_summary["aov_per_night_order"] = exp_orders.groupby("experiment_group")["gmv_abs"].mean()
    st.dataframe(exp_summary.reset_index(), use_container_width=True, hide_index=True)

    if {"free_delivery", "control"}.issubset(exp_users["experiment_group"].unique()):
        by_group = {
            group: exp_users.loc[exp_users["experiment_group"].eq(group)]
            for group in ["free_delivery", "control"]
        }
        frequency = mean_difference_test(by_group["free_delivery"]["night_orders"], by_group["control"]["night_orders"])
        margin_effect = mean_difference_test(by_group["free_delivery"]["night_margin"], by_group["control"]["night_margin"])
        conversion_effect = mean_difference_test(
            by_group["free_delivery"]["night_orders"].gt(0).astype(float),
            by_group["control"]["night_orders"].gt(0).astype(float),
        )
        st.markdown(
            f"**Frequency difference (free − control):** {frequency['difference']:.3f} night orders/user "
            f"(95% CI {frequency['ci_low']:.3f} to {frequency['ci_high']:.3f}; p={frequency['p_value']:.3g}).  \n"
            f"**Margin difference/user:** ₹{margin_effect['difference']:.2f} "
            f"(95% CI ₹{margin_effect['ci_low']:.2f} to ₹{margin_effect['ci_high']:.2f}; p={margin_effect['p_value']:.3g}).  \n"
            f"**Conversion difference:** {100 * conversion_effect['difference']:.2f} percentage points "
            f"(95% CI {100 * conversion_effect['ci_low']:.2f} to {100 * conversion_effect['ci_high']:.2f}; p={conversion_effect['p_value']:.3g})."
        )
        aov_by_user_group = exp_orders.groupby("experiment_group")["gmv_abs"].apply(list)
        if all(group in aov_by_user_group.index for group in ["free_delivery", "control"]):
            aov_effect = mean_difference_test(
                pd.Series(aov_by_user_group["free_delivery"]),
                pd.Series(aov_by_user_group["control"]),
            )
            st.markdown(
                f"**AOV difference/order (free − control):** ₹{aov_effect['difference']:.2f} "
                f"(95% CI ₹{aov_effect['ci_low']:.2f} to ₹{aov_effect['ci_high']:.2f}; p={aov_effect['p_value']:.3g})."
            )

    city_users = assignment[
        assignment["city"].isin(cities) & assignment["experiment_group"].isin(selected_groups)
    ].groupby("experiment_group")["customer_id"].nunique()
    city_night_orders = df[
        df["city"].isin(cities)
        & df["experiment_group"].isin(selected_groups)
        & df["hour_band"].eq("Night")
    ].groupby(["week_start", "experiment_group"]).size().rename("night_orders").reset_index()
    novelty = city_night_orders.merge(city_users.rename("assigned_users"), on="experiment_group", how="left")
    novelty["orders_per_assigned_user"] = novelty["night_orders"] / novelty["assigned_users"]
    st.plotly_chart(
        px.line(novelty, x="week_start", y="orders_per_assigned_user", color="experiment_group", markers=True,
                title="Weekly night orders per assigned user (novelty check)"),
        use_container_width=True,
    )
    st.caption("Weekly trend is descriptive; it does not by itself establish that treatment effects are causal or persistent.")
    if (OUTPUT / "experiment_randomization_balance.csv").exists():
        st.markdown("**Assignment balance checks (full randomized cohort)**")
        st.dataframe(pd.read_csv(OUTPUT / "experiment_randomization_balance.csv"), use_container_width=True, hide_index=True)
        with (OUTPUT / "experiment_stats.json").open(encoding="utf-8") as file:
            stats_json = json.load(file)
        st.caption(
            f"City composition chi-square p={stats_json['city_balance_chi2_p']:.3g}; "
            f"signup-age difference (free − control) p={stats_json['signup_age_effect']['p_value']:.3g}. "
            "Balance tests are diagnostics, not proof of randomization."
        )

with bonus_tab:
    st.subheader("Do night buyers also order during the day?")
    cohort_users = assignment[
        assignment["city"].isin(cities) & assignment["experiment_group"].isin(selected_groups)
    ].copy()
    cohort_orders = df[
        df["city"].isin(cities) & df["experiment_group"].isin(selected_groups)
    ].groupby(["customer_id", "hour_band"]).size().unstack(fill_value=0)
    cohort_orders = cohort_orders.reindex(columns=["Night", "Day"], fill_value=0)
    cohort_users = cohort_users.merge(cohort_orders, on="customer_id", how="left")
    cohort_users[["Night", "Day"]] = cohort_users[["Night", "Day"]].fillna(0)
    cohort_users["cohort"] = cohort_users["Night"].gt(0).map({True: "Night buyers", False: "No night purchase"})
    cross_sell = cohort_users.groupby("cohort").agg(
        assigned_users=("customer_id", "nunique"),
        daytime_active_pct=("Day", lambda values: 100 * values.gt(0).mean()),
        day_orders_per_assigned_user=("Day", "mean"),
        night_orders_per_assigned_user=("Night", "mean"),
    ).reset_index()
    st.dataframe(cross_sell, use_container_width=True, hide_index=True)
    st.caption("Descriptive cohort comparison only: being a night buyer is a post-treatment behavior, so this is not a causal estimate.")

    st.subheader("Four-week night-demand forecast")
    st.caption("Exploratory linear trend from observed complete post-launch weeks; shaded interval is a 95% prediction interval.")
    forecast_source = df[
        df["city"].isin(cities)
        & df["experiment_group"].isin(selected_groups)
        & df["hour_band"].eq("Night")
    ]
    historical = forecast_source.groupby("week_start").size().sort_index()
    if len(historical) >= 3:
        forecast = forecast_four_weeks(historical)
        history_frame = historical.rename("orders").reset_index()
        history_frame["series"] = "Observed"
        forecast_frame = forecast.rename(columns={"forecast_orders": "orders"})
        forecast_frame["series"] = "Forecast"
        chart_data = pd.concat(
            [history_frame[["week_start", "orders", "series"]],
             forecast_frame[["week_start", "orders", "series"]]],
            ignore_index=True,
        )
        fig = px.line(chart_data, x="week_start", y="orders", color="series", markers=True, title="Night delivered orders: actual and forecast")
        fig.add_scatter(
            x=forecast["week_start"].tolist() + forecast["week_start"].iloc[::-1].tolist(),
            y=forecast["upper_95"].tolist() + forecast["lower_95"].iloc[::-1].tolist(),
            fill="toself",
            fillcolor="rgba(99, 110, 250, 0.15)",
            line={"color": "rgba(255,255,255,0)"},
            hoverinfo="skip",
            name="95% prediction interval",
        )
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(forecast, use_container_width=True, hide_index=True)
    else:
        st.info("Select at least three weeks with night orders to calculate the trend forecast.")

with details_tab:
    st.subheader("Order-level drill-down")
    detail_columns = [
        "order_id", "customer_id", "city", "created_at_ist", "hour_band", "gmv_abs",
        "refund_gmv", "net_revenue", "rider_cost_per_order", "packaging_cost",
        "store_cost", "contribution_margin", "experiment_group",
    ]
    st.dataframe(
        filtered[detail_columns].sort_values("created_at_ist", ascending=False).head(500),
        use_container_width=True,
        hide_index=True,
    )
    st.subheader("Cleaning audit")
    quality_file = OUTPUT / "data_quality_details.csv"
    if quality_file.exists():
        st.dataframe(pd.read_csv(quality_file), use_container_width=True, hide_index=True)
    else:
        st.info("Run analysis.py to generate the cleaning-audit table.")
