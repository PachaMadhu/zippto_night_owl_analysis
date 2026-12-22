from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "output" / "since_launch_delivered_orders.csv"

st.set_page_config(page_title="Zippto Night Owl", layout="wide")

@st.cache_data
def load_data():
    df = pd.read_csv(DATA)
    assignment = pd.read_csv(ROOT / "experiment_assignment.csv")
    df = df.merge(assignment, on="customer_id", how="left")
    df["city"] = df["city_store"].fillna(df["city"])
    df["week_start"] = pd.to_datetime(df["week_start"])
    return df


df = load_data()

st.title("Zippto Night Owl")
st.caption("Night delivery profitability, repeat behavior, and experiment readout")

city = st.sidebar.multiselect("City", sorted(df["city"].dropna().unique()), default=sorted(df["city"].dropna().unique()))
band = st.sidebar.multiselect("Hour band", ["Night", "Day"], default=["Night", "Day"])
week = st.sidebar.multiselect("Week", sorted(df["week_start"].dt.strftime("%Y-%m-%d").unique()), default=sorted(df["week_start"].dt.strftime("%Y-%m-%d").unique()))
group = st.sidebar.multiselect("Experiment group", sorted(df["experiment_group"].dropna().unique()), default=sorted(df["experiment_group"].dropna().unique()))

filtered = df[
    df["city"].isin(city)
    & df["hour_band"].isin(band)
    & df["week_start"].dt.strftime("%Y-%m-%d").isin(week)
    & df["experiment_group"].isin(group)
].copy()

orders = len(filtered)
gmv = filtered["gmv_abs"].sum()
refund_gmv = filtered["refund_gmv"].sum()
net_gmv = gmv - refund_gmv
aov = gmv / orders if orders else 0
margin_per_order = filtered["contribution_margin"].sum() / orders if orders else 0
on_time = 100 * filtered["delivered_minutes"].le(filtered["promised_minutes"]).mean() if orders else 0
night_customers = filtered.loc[filtered["hour_band"].eq("Night"), "customer_id"].nunique()
repeat_customers = filtered.loc[filtered["hour_band"].eq("Night")].groupby("customer_id").size().ge(2).sum()
repeat_rate = 100 * repeat_customers / night_customers if night_customers else 0

c1, c2, c3, c4, c5, c6 = st.columns(6)
c1.metric("Orders", f"{orders:,}")
c2.metric("Net GMV", f"₹{net_gmv:,.0f}")
c3.metric("AOV", f"₹{aov:,.2f}")
c4.metric("Margin / order", f"₹{margin_per_order:,.2f}")
c5.metric("Repeat rate", f"{repeat_rate:.1f}%")
c6.metric("On-time", f"{on_time:.1f}%")

left, right = st.columns(2)
city_summary = filtered.groupby(["city", "hour_band"], as_index=False).agg(
    orders=("order_id", "count"),
    net_gmv=("net_gmv", "sum"),
    margin=("contribution_margin", "sum"),
)
city_summary["margin_per_order"] = city_summary["margin"] / city_summary["orders"]
left.plotly_chart(px.bar(city_summary, x="city", y="net_gmv", color="hour_band", barmode="group", title="Net GMV by city and hour band"), use_container_width=True)
right.plotly_chart(px.bar(city_summary, x="city", y="margin_per_order", color="hour_band", barmode="group", title="Contribution margin per order"), use_container_width=True)

trend = filtered.groupby(["week_start", "hour_band"], as_index=False).agg(
    orders=("order_id", "count"),
    margin=("contribution_margin", "sum"),
)
st.plotly_chart(px.line(trend, x="week_start", y="orders", color="hour_band", markers=True, title="Weekly order trend"), use_container_width=True)

st.subheader("Experiment readout")
exp = filtered[filtered["hour_band"].eq("Night")].copy()
if exp.empty:
    st.info("No night orders match the selected filters.")
else:
    exp_summary = exp.groupby("experiment_group").agg(
        night_orders=("order_id", "count"),
        assigned_users=("customer_id", "nunique"),
        aov=("gmv_abs", "mean"),
        margin=("contribution_margin", "mean"),
    ).reset_index()
    exp_summary["night_orders_per_customer"] = exp_summary["night_orders"] / exp_summary["assigned_users"]
    st.dataframe(exp_summary, use_container_width=True)

st.subheader("Drill-down")
st.dataframe(
    filtered[
        ["order_id", "customer_id", "city", "created_at_ist", "hour_band", "gmv_abs", "refund_gmv",
         "net_revenue", "contribution_margin", "experiment_group"]
    ].sort_values("created_at_ist", ascending=False).head(500),
    use_container_width=True,
)
