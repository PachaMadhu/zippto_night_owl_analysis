from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats


ROOT = Path(__file__).resolve().parent
LAUNCH = pd.Timestamp("2026-09-28 00:00:00")


def clean_data() -> tuple[pandas.DataFrame, pandas.DataFrame, dict]:
    raw = pd.read_csv(ROOT / "orders.csv")
    stores = pd.read_csv(ROOT / "stores.csv")
    customers = pd.read_csv(ROOT / "customers.csv")
    assignment = pd.read_csv(ROOT / "experiment_assignment.csv")
    rider_cost = pd.read_csv(ROOT / "cost_rider_by_hour.csv")
    with open(ROOT / "cost_sheet.json", "r", encoding="utf-8") as f:
        cost = json.load(f)

    raw_rows = len(raw)
    utc_rows = raw["created_at"].astype(str).str.endswith("Z").sum() + (
        (raw["source_system"].eq("legacy_pos") & ~raw["created_at"].astype(str).str.endswith("Z")).sum()
    )

    city_map = {
        "mumbai": "Mumbai",
        "bombay": "Mumbai",
        "bengaluru": "Bengaluru",
        "bengaluru ": "Bengaluru",
        "bangalore": "Bengaluru",
        "blr": "Bengaluru",
        "gurugram": "Gurugram",
        "gurgaon": "Gurugram",
        "hyderabad": "Hyderabad",
        "hyderabad ": "Hyderabad",
        "hyd": "Hyderabad",
    }
    raw["city_clean"] = raw["city"].astype(str).str.strip().str.lower().map(city_map).fillna(raw["city"].astype(str).str.strip())
    raw["base_order_id"] = raw["order_id"].str.replace(r"-R$", "", regex=True)

    duplicate_rows = int(raw.duplicated("order_id").sum())
    test_rows = int(raw["is_test"].sum())
    raw_delivered = int(raw["status"].eq("DELIVERED").sum())

    cleaned = raw.drop_duplicates("order_id", keep="first").copy()
    cleaned = cleaned[~cleaned["is_test"]].copy()
    cleaned = cleaned[cleaned["status"] != "CANCELLED"].copy()

    utc_mask = cleaned["created_at"].astype(str).str.endswith("Z") | cleaned["source_system"].eq("legacy_pos")
    created = pd.Series(pd.NaT, index=cleaned.index, dtype="datetime64[ns]")
    created.loc[utc_mask] = pd.to_datetime(
        cleaned.loc[utc_mask, "created_at"], utc=True, errors="coerce"
    ).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    created.loc[~utc_mask] = pd.to_datetime(
        cleaned.loc[~utc_mask, "created_at"], errors="coerce"
    )
    cleaned["created_at_ist"] = created
    cleaned["week"] = ((cleaned["created_at_ist"] - pd.Timestamp("2026-08-03")).dt.days // 7 + 1).clip(lower=1, upper=16)
    cleaned["week_start"] = pd.to_datetime("2026-08-03") + pd.to_timedelta((cleaned["week"] - 1) * 7, unit="D")
    cleaned["hour"] = cleaned["created_at_ist"].dt.hour
    cleaned["hour_band"] = np.where(cleaned["hour"].between(0, 4), "Night", "Day")
    cleaned["is_since_launch"] = cleaned["created_at_ist"].ge(LAUNCH)
    cleaned["gmv_abs"] = cleaned["gmv"].abs()

    delivered = cleaned[cleaned["status"].eq("DELIVERED")].copy()
    refunds = cleaned[cleaned["status"].eq("REFUNDED")].copy()
    refund_by_order = refunds.groupby("base_order_id", as_index=False)["gmv_abs"].sum().rename(columns={"gmv_abs": "refund_gmv"})
    delivered = delivered.merge(refund_by_order, left_on="base_order_id", right_on="base_order_id", how="left")
    delivered["refund_gmv"] = delivered["refund_gmv"].fillna(0.0)
    delivered["net_gmv"] = (delivered["gmv_abs"] - delivered["refund_gmv"]).clip(lower=0)
    delivered["discount"] = delivered["discount"].fillna(0.0)
    delivered["delivery_fee"] = delivered["delivery_fee"].fillna(0.0)
    delivered = delivered.merge(rider_cost, left_on="hour", right_on="hour", how="left")
    delivered["net_revenue"] = 0.22 * (delivered["net_gmv"] - delivered["discount"]).clip(lower=0) + delivered["delivery_fee"]
    delivered["packaging_cost"] = cost["packaging_cost_per_order"]
    delivered["order_margin_before_store"] = delivered["net_revenue"] - delivered["rider_cost_per_order"] - delivered["packaging_cost"]

    data_quality = {
        "raw_rows": raw_rows,
        "utc_rows": int(utc_rows),
        "duplicate_order_rows_removed": duplicate_rows,
        "test_rows_removed": test_rows,
        "raw_delivered_rows": raw_delivered,
        "city_variants_removed": int(raw["city"].nunique()),
        "cleaned_delivered_rows": int(len(delivered)),
    }

    return delivered, stores, {
        **data_quality,
        "stores": stores,
        "customers": customers,
        "assignment": assignment,
        "cost": cost,
    }


def add_store_cost(delivered: pd.DataFrame, stores: pd.DataFrame, cost: dict) -> pd.DataFrame:
    delivered = delivered.copy()
    delivered = delivered.merge(stores[["store_id", "city", "night_enabled"]], on="store_id", how="left", suffixes=("", "_store"))
    delivered["city"] = delivered["city_store"].fillna(delivered["city"])

    night_store = stores[stores["night_enabled"]].copy()
    since_launch_nights = pd.date_range(LAUNCH, delivered["created_at_ist"].max().normalize(), freq="D")
    total_store_nights = len(night_store) * len(since_launch_nights)
    total_store_cost = total_store_nights * cost["night_store_cost_per_store_per_night_inr"]

    night_orders = delivered[(delivered["is_since_launch"]) & delivered["hour_band"].eq("Night")].copy()
    global_store_cost_per_order = total_store_cost / len(night_orders) if len(night_orders) else 0.0

    night_orders = night_orders.copy()
    night_orders["store_cost"] = global_store_cost_per_order

    delivered["store_cost"] = 0.0
    delivered["store_cost"] = delivered["store_cost"].where(~(delivered["is_since_launch"] & delivered["hour_band"].eq("Night")), global_store_cost_per_order)

    delivered["contribution_margin"] = delivered["order_margin_before_store"] - delivered["store_cost"]
    night_orders["contribution_margin"] = night_orders["order_margin_before_store"] - night_orders["store_cost"]

    delivered.attrs["night_store_total"] = total_store_cost
    delivered.attrs["night_store_nights"] = total_store_nights
    delivered.attrs["store_cost_per_night_order"] = global_store_cost_per_order
    return delivered


def wilson_ci(successes: int, n: int, confidence: float = 0.95):
    if n == 0:
        return (0.0, 0.0)
    z = stats.norm.ppf(1 - (1 - confidence) / 2)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (centre - half, centre + half)


def mean_ci(values: pd.Series, confidence: float = 0.95):
    values = values.dropna()
    n = len(values)
    if n < 2:
        return (float(values.mean()) if n else 0.0, float(values.mean()) if n else 0.0)
    mean = float(values.mean())
    se = float(stats.sem(values))
    low, high = stats.t.interval(confidence, n - 1, loc=mean, scale=se)
    return (low, high)


def main() -> None:
    delivered, stores, context = clean_data()
    delivered = add_store_cost(delivered, stores, context["cost"])
    since = delivered[delivered["is_since_launch"]].copy()

    night = since[since["hour_band"].eq("Night")]
    day = since[since["hour_band"].eq("Day")]

    refund_rows = night.merge(delivered[["base_order_id", "refund_gmv", "hour_band"]], on=["base_order_id", "hour_band"], how="left")

    net_gmv_city = since.groupby("city_store", as_index=False).agg(
        gross_gmv=("gmv_abs", "sum"),
        refunds=("refund_gmv", "sum"),
    )
    net_gmv_city["net_gmv"] = net_gmv_city["gross_gmv"] - net_gmv_city["refunds"]
    net_gmv_city = net_gmv_city.sort_values("net_gmv", ascending=False)

    on_time = since.groupby("hour_band").agg(
        delivered_orders=("order_id", "count"),
        on_time_orders=("delivered_minutes", lambda s: int((s <= since.loc[s.index, "promised_minutes"]).sum())),
    )
    on_time["on_time_pct"] = 100 * on_time["on_time_orders"] / on_time["delivered_orders"]

    cm_band = since.groupby("hour_band").agg(
        orders=("order_id", "count"),
        net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost_per_order", "sum"),
        packaging_cost=("packaging_cost", "sum"),
        store_cost=("store_cost", "sum"),
        margin=("contribution_margin", "sum"),
    )
    cm_band["cm_per_order"] = cm_band["margin"] / cm_band["orders"]

    cm_city = night.groupby("city_store").agg(
        night_orders=("order_id", "count"),
        margin=("contribution_margin", "sum"),
    )
    cm_city["cm_per_night_order"] = cm_city["margin"] / cm_city["night_orders"]
    cm_city = cm_city.sort_values("cm_per_night_order")

    repeat = night.groupby("customer_id").size()
    night_repeat_pct = 100 * repeat.ge(2).sum() / len(repeat) if len(repeat) else 0.0

    refund_rate = {}
    for band, frame in since.groupby("hour_band"):
        refund_rate[band] = 100 * frame["refund_gmv"].sum() / frame["gmv_abs"].sum() if frame["gmv_abs"].sum() else 0.0

    assignment = context["assignment"]
    experiment = since.merge(assignment, on="customer_id", how="left")
    exp_night = experiment[(experiment["hour_band"].eq("Night")) & experiment["experiment_group"].notna()]
    exp_users = assignment.copy()

    exp_group = exp_users.groupby("experiment_group").agg(
        assigned_users=("customer_id", "nunique")
    )
    exp_orders = exp_night.groupby("experiment_group").agg(
        night_orders=("order_id", "count"),
    )
    exp_user_orders = exp_night.groupby(["experiment_group", "customer_id"]).size().rename("night_orders").reset_index()
    exp_full = exp_users.merge(exp_user_orders, on=["experiment_group", "customer_id"], how="left")
    exp_full["night_orders"] = exp_full["night_orders"].fillna(0)
    exp_full["converted"] = exp_full["night_orders"].gt(0)
    exp_metrics = exp_full.groupby("experiment_group").agg(
        assigned_users=("customer_id", "nunique"),
        night_orders=("night_orders", "sum"),
        orders_per_assigned_user=("night_orders", "mean"),
        conversion_pct=("converted", lambda s: 100 * s.mean()),
    )
    exp_metrics["orders_ci_low"], exp_metrics["orders_ci_high"] = zip(
        *(mean_ci(exp_full.loc[exp_full["experiment_group"].eq(g), "night_orders"]) for g in exp_metrics.index)
    )

    control_orders = exp_full.loc[exp_full["experiment_group"].eq("control"), "night_orders"]
    free_orders = exp_full.loc[exp_full["experiment_group"].eq("free_delivery"), "night_orders"]
    lift_pct = 100 * (exp_metrics.loc["free_delivery", "orders_per_assigned_user"] / exp_metrics.loc["control", "orders_per_assigned_user"] - 1)
    ttest = stats.ttest_ind(free_orders, control_orders, equal_var=False)

    converted = exp_full[exp_full["converted"]]
    aov_by_group = exp_night.groupby("experiment_group").agg(aov=("gmv_abs", "mean"))
    margin_by_user = exp_night.groupby(["experiment_group", "customer_id"])["contribution_margin"].sum().rename("night_margin").reset_index()
    margin_full = exp_users.merge(margin_by_user, on=["experiment_group", "customer_id"], how="left")
    margin_full["night_margin"] = margin_full["night_margin"].fillna(0)
    margin_by_group = margin_full.groupby("experiment_group")["night_margin"].agg(["mean", "count", "std"]).rename(columns={"mean": "margin_per_assigned_user"})

    # Conversion test
    conv = exp_full.groupby("experiment_group")["converted"].agg(["sum", "count"])
    z = stats.norm.ppf(0.975)
    conv_p1 = conv.loc["free_delivery", "sum"] / conv.loc["free_delivery", "count"]
    conv_p0 = conv.loc["control", "sum"] / conv.loc["control", "count"]
    se_conv = np.sqrt(conv_p1 * (1 - conv_p1) / conv.loc["free_delivery", "count"] + conv_p0 * (1 - conv_p0) / conv.loc["control", "count"])
    conv_diff = conv_p1 - conv_p0
    conv_z = conv_diff / se_conv
    conv_p = 2 * stats.norm.sf(abs(conv_z))

    weekly_novelty = exp_night.groupby(["week_start", "experiment_group"]).agg(
        night_orders=("order_id", "count"),
        users=("customer_id", "nunique"),
    )
    weekly_novelty["orders_per_user"] = weekly_novelty["night_orders"] / weekly_novelty["users"]

    output = ROOT / "output"
    output.mkdir(exist_ok=True)
    delivered.to_csv(output / "cleaned_delivered_orders.csv", index=False)
    since.to_csv(output / "since_launch_delivered_orders.csv", index=False)
    net_gmv_city.to_csv(output / "net_gmv_by_city.csv", index=False)
    cm_band.to_csv(output / "contribution_margin_by_band.csv")
    cm_city.to_csv(output / "night_margin_by_city.csv")
    exp_metrics.to_csv(output / "experiment_summary.csv")
    weekly_novelty.to_csv(output / "weekly_experiment_novelty.csv")

    answers = [
        ("1", "Delivered orders after cleaning (all 16 weeks)", len(delivered), "COUNT(*) from cleaned delivered orders"),
        ("2", "Net GMV by city since launch", net_gmv_city.to_dict("records"), "SUM(gmv_abs) - SUM(refund_gmv), since launch, by city"),
        ("3", "Night orders share since launch (%)", 100 * len(night) / len(since), "100 * COUNTIF(hour_band='Night') / COUNT(*)"),
        ("4", "Average GMV: night vs day since launch", {"night": night["gmv_abs"].mean(), "day": day["gmv_abs"].mean()}, "AVG(gmv_abs) by hour_band"),
        ("5", "On-time %: night vs day", on_time["on_time_pct"].to_dict(), "(delivered_minutes <= promised_minutes), AVG"),
        ("6", "Contribution margin per order: night vs day", cm_band["cm_per_order"].to_dict(), "(net revenue - rider - packaging - allocated store cost) / orders"),
        ("7", "City with most negative night CM/order", cm_city.index[0], cm_city["cm_per_night_order"].iloc[0]),
        ("8", "Night repeat rate (%)", night_repeat_pct, "night customers with COUNT(orders)>=2 / all night customers"),
        ("9", "Refund rate: night vs day (%)", refund_rate, "SUM(refund_gmv) / SUM(gmv_abs)"),
        ("10", "Duplicate order rows removed", context["duplicate_order_rows_removed"], "COUNT(*) - COUNT(DISTINCT order_id)"),
        ("11", "Raw rows with UTC timestamps", context["utc_rows"], "COUNT rows where created_at ends Z or source_system='legacy_pos'"),
        ("12", "Experiment: night orders per assigned user", exp_metrics["orders_per_assigned_user"].to_dict(), "night delivered order count / assigned users; % lift"),
    ]
    pd.DataFrame([{"question": a, "metric": b, "answer": c, "query": d} for a, b, c, d in answers]).to_json(output / "answer_table.json", orient="records", indent=2)
    pd.DataFrame([{"question": a, "metric": b, "answer": c, "query": d} for a, b, c, d in answers]).to_csv(output / "answer_table.csv", index=False)

    qa = pd.DataFrame([
        {"metric": "Raw rows", "count": context["raw_rows"]},
        {"metric": "UTC timestamp rows", "count": context["utc_rows"]},
        {"metric": "Duplicate order rows removed", "count": context["duplicate_order_rows_removed"]},
        {"metric": "Test rows removed", "count": context["test_rows_removed"]},
        {"metric": "Cancelled rows removed", "count": int(pd.read_csv(ROOT / "orders.csv")["status"].eq("CANCELLED").sum())},
        {"metric": "Cleaned delivered rows", "count": len(delivered)},
        {"metric": "Rows by cleaned city variants", "count": int(delivered["city_store"].nunique())},
    ])
    qa.to_csv(output / "data_quality_counts.csv", index=False)

    experiment_stats = {
        "frequency_ttest_p": float(ttest.pvalue),
        "frequency_diff": float(exp_metrics.loc["free_delivery", "orders_per_assigned_user"] - exp_metrics.loc["control", "orders_per_assigned_user"]),
        "frequency_lift_pct": float(lift_pct),
        "conversion_diff_pct_points": float(100 * conv_diff),
        "conversion_p": float(conv_p),
        "conversion_ci_low_pct_points": float(100 * (conv_diff - z * se_conv)),
        "conversion_ci_high_pct_points": float(100 * (conv_diff + z * se_conv)),
        "aov": aov_by_group["aov"].to_dict(),
        "margin_per_assigned_user": margin_by_group["margin_per_assigned_user"].to_dict(),
    }
    with open(output / "experiment_stats.json", "w", encoding="utf-8") as f:
        json.dump(experiment_stats, f, indent=2)

    print(json.dumps({
        "cleaned_delivered": len(delivered),
        "night_share_pct": answers[2][2],
        "cm_per_order": cm_band["cm_per_order"].to_dict(),
        "night_repeat_pct": night_repeat_pct,
        "refund_rate_pct": refund_rate,
        "experiment": exp_metrics["orders_per_assigned_user"].to_dict(),
        "lift_pct": lift_pct,
    }, indent=2))


if __name__ == "__main__":
    main()
