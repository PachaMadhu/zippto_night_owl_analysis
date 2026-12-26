from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats


ROOT = Path(__file__).resolve().parent
LAUNCH = pd.Timestamp("2026-09-28 00:00:00")


def classify_hour_band(hours: pd.Series) -> pd.Series:
    return pd.Series(np.where(hours.between(0, 3), "Night", "Day"), index=hours.index)


def mean_difference_test(treatment: pd.Series, control: pd.Series) -> dict:
    treatment = treatment.dropna()
    control = control.dropna()
    if len(treatment) < 2 or len(control) < 2:
        raise ValueError("Both experiment groups need at least two observations.")
    difference = float(treatment.mean() - control.mean())
    test = stats.ttest_ind(treatment, control, equal_var=False)
    se = float(np.sqrt(treatment.var(ddof=1) / len(treatment) + control.var(ddof=1) / len(control)))
    degrees = (treatment.var(ddof=1) / len(treatment) + control.var(ddof=1) / len(control)) ** 2 / (
        (treatment.var(ddof=1) / len(treatment)) ** 2 / (len(treatment) - 1)
        + (control.var(ddof=1) / len(control)) ** 2 / (len(control) - 1)
    )
    critical = stats.t.ppf(0.975, degrees)
    return {
        "difference": difference,
        "ci_low": difference - critical * se,
        "ci_high": difference + critical * se,
        "p_value": float(test.pvalue),
    }


def forecast_four_weeks(weekly_orders: pd.Series) -> pd.DataFrame:
    weekly_orders = weekly_orders.sort_index().astype(float)
    if len(weekly_orders) < 3:
        raise ValueError("At least three complete weeks are required for the trend forecast.")

    x = np.arange(1, len(weekly_orders) + 1, dtype=float)
    fit = stats.linregress(x, weekly_orders.to_numpy())
    fitted = fit.intercept + fit.slope * x
    residual_se = np.sqrt(np.sum((weekly_orders.to_numpy() - fitted) ** 2) / (len(x) - 2))
    x_bar = x.mean()
    sxx = np.sum((x - x_bar) ** 2)
    next_x = np.arange(len(x) + 1, len(x) + 5, dtype=float)
    critical = stats.t.ppf(0.975, len(x) - 2)
    predictions = fit.intercept + fit.slope * next_x
    prediction_se = residual_se * np.sqrt(1 + 1 / len(x) + (next_x - x_bar) ** 2 / sxx)

    return pd.DataFrame({
        "week_start": pd.date_range(weekly_orders.index[-1] + pd.Timedelta(days=7), periods=4, freq="7D"),
        "forecast_orders": np.maximum(0, predictions),
        "lower_95": np.maximum(0, predictions - critical * prediction_se),
        "upper_95": np.maximum(0, predictions + critical * prediction_se),
    })


def clean_data() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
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
        "bangalore": "Bengaluru",
        "blr": "Bengaluru",
        "gurugram": "Gurugram",
        "gurgaon": "Gurugram",
        "hyderabad": "Hyderabad",
        "hyd": "Hyderabad",
    }
    raw_city = raw["city"].astype(str).str.strip()
    raw["city_clean"] = raw_city.str.lower().map(city_map).fillna(raw_city)
    raw["base_order_id"] = raw["order_id"].str.replace(r"-R$", "", regex=True)

    duplicate_rows = int(raw.duplicated("order_id").sum())
    deduplicated = raw.drop_duplicates("order_id", keep="first").copy()
    test_rows = int(deduplicated["is_test"].sum())
    raw_delivered = int(raw["status"].eq("DELIVERED").sum())

    cleaned = deduplicated[~deduplicated["is_test"]].copy()
    test_filtered_rows = len(cleaned)
    cancelled_rows = int(cleaned["status"].eq("CANCELLED").sum())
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
    cleaned["hour_band"] = classify_hour_band(cleaned["hour"])
    cleaned["is_since_launch"] = cleaned["created_at_ist"].ge(LAUNCH)
    cleaned["gmv_abs"] = cleaned["gmv"].abs()

    delivered = cleaned[cleaned["status"].eq("DELIVERED")].copy()
    refunds = cleaned[cleaned["status"].eq("REFUNDED")].copy()
    delivered_base_ids = set(delivered["base_order_id"])
    matched_refund_rows = int(refunds["base_order_id"].isin(delivered_base_ids).sum())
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
        "rows_after_deduplication": len(deduplicated),
        "raw_test_flagged_rows": int(raw["is_test"].sum()),
        "test_rows_removed": test_rows,
        "rows_after_test_filter": test_filtered_rows,
        "raw_cancelled_rows": int(raw["status"].eq("CANCELLED").sum()),
        "cancelled_rows_removed": cancelled_rows,
        "rows_after_cancelled_filter": len(cleaned),
        "raw_refund_rows": int(raw["status"].eq("REFUNDED").sum()),
        "negative_refund_rows": int((raw["status"].eq("REFUNDED") & raw["gmv"].lt(0)).sum()),
        "refund_rows": len(refunds),
        "matched_refund_rows": matched_refund_rows,
        "unmatched_refund_rows": len(refunds) - matched_refund_rows,
        "city_rows_normalized": int(raw["city_clean"].ne(raw["city"]).sum()),
        "raw_city_variants": int(raw["city"].nunique()),
        "clean_city_variants": int(raw["city_clean"].nunique()),
        "raw_delivered_rows": raw_delivered,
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
    store_nights_by_city = night_store.groupby("city")["store_id"].nunique() * len(since_launch_nights)
    store_cost_by_city = store_nights_by_city * cost["night_store_cost_per_store_per_night_inr"]
    night_order_mask = delivered["is_since_launch"] & delivered["hour_band"].eq("Night")
    night_orders_by_city = delivered.loc[night_order_mask].groupby("city")["order_id"].count()
    cities_without_orders = store_cost_by_city.index.difference(night_orders_by_city.index)
    if len(cities_without_orders):
        raise ValueError(
            "Cannot allocate night store costs to cities without night orders: "
            + ", ".join(sorted(cities_without_orders))
        )
    store_cost_per_order_by_city = store_cost_by_city / night_orders_by_city.reindex(store_cost_by_city.index)
    total_store_nights = int(store_nights_by_city.sum())
    total_store_cost = float(store_cost_by_city.sum())
    night_order_count = int(night_orders_by_city.sum())

    delivered["store_cost"] = 0.0
    delivered.loc[night_order_mask, "store_cost"] = (
        delivered.loc[night_order_mask, "city"].map(store_cost_per_order_by_city)
    )
    if delivered.loc[night_order_mask, "store_cost"].isna().any():
        raise ValueError("A night order has no city-level night-store cost allocation.")

    delivered["contribution_margin"] = delivered["order_margin_before_store"] - delivered["store_cost"]

    delivered.attrs["night_store_total"] = total_store_cost
    delivered.attrs["night_store_nights"] = total_store_nights
    delivered.attrs["store_cost_per_night_order"] = total_store_cost / night_order_count if night_order_count else 0.0
    delivered.attrs["night_store_cost_by_city"] = pd.DataFrame({
        "city": store_cost_by_city.index,
        "night_enabled_stores": night_store.groupby("city")["store_id"].nunique().reindex(store_cost_by_city.index).values,
        "store_nights": store_nights_by_city.reindex(store_cost_by_city.index).values,
        "night_store_cost": store_cost_by_city.values,
        "night_orders": night_orders_by_city.reindex(store_cost_by_city.index).values,
        "store_cost_per_night_order": store_cost_per_order_by_city.values,
    })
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

    net_gmv_city = since.groupby("city", as_index=False).agg(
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

    cm_city = night.groupby("city").agg(
        night_orders=("order_id", "count"),
        margin=("contribution_margin", "sum"),
    )
    cm_city["cm_per_night_order"] = cm_city["margin"] / cm_city["night_orders"]
    cm_city = cm_city.sort_values("cm_per_night_order")

    cm_city_band = since.groupby(["city", "hour_band"], as_index=False).agg(
        orders=("order_id", "count"),
        net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost_per_order", "sum"),
        packaging_cost=("packaging_cost", "sum"),
        store_cost=("store_cost", "sum"),
        margin=("contribution_margin", "sum"),
    )
    cm_city_band["cm_per_order"] = cm_city_band["margin"] / cm_city_band["orders"]

    repeat = night.groupby("customer_id").size()
    night_repeat_pct = 100 * repeat.ge(2).sum() / len(repeat) if len(repeat) else 0.0

    refund_rate = {}
    for band, frame in since.groupby("hour_band"):
        refund_rate[band] = 100 * frame["refund_gmv"].sum() / frame["gmv_abs"].sum() if frame["gmv_abs"].sum() else 0.0

    assignment = context["assignment"]
    customers = context["customers"].copy()
    city_map = {
        "mumbai": "Mumbai",
        "bombay": "Mumbai",
        "bengaluru": "Bengaluru",
        "bangalore": "Bengaluru",
        "blr": "Bengaluru",
        "gurugram": "Gurugram",
        "gurgaon": "Gurugram",
        "hyderabad": "Hyderabad",
        "hyd": "Hyderabad",
    }
    customers["city"] = (
        customers["city"].astype(str).str.strip().str.lower().map(city_map)
        .fillna(customers["city"].astype(str).str.strip())
    )
    assigned_customers = assignment.merge(customers, on="customer_id", how="left", validate="one_to_one")
    experiment = since.merge(assignment, on="customer_id", how="left")
    exp_night = experiment[(experiment["hour_band"].eq("Night")) & experiment["experiment_group"].notna()]
    exp_user_orders = exp_night.groupby(["experiment_group", "customer_id"]).size().rename("night_orders").reset_index()
    exp_full = assignment.merge(exp_user_orders, on=["experiment_group", "customer_id"], how="left")
    exp_full["night_orders"] = exp_full["night_orders"].fillna(0)
    exp_full["converted"] = exp_full["night_orders"].gt(0)
    exp_metrics = exp_full.groupby("experiment_group").agg(
        assigned_users=("customer_id", "nunique"),
        night_orders=("night_orders", "sum"),
        orders_per_assigned_user=("night_orders", "mean"),
        conversion_pct=("converted", lambda s: 100 * s.mean()),
    )
    control_orders = exp_full.loc[exp_full["experiment_group"].eq("control"), "night_orders"]
    free_orders = exp_full.loc[exp_full["experiment_group"].eq("free_delivery"), "night_orders"]
    frequency_effect = mean_difference_test(free_orders, control_orders)
    control_frequency = float(exp_metrics.loc["control", "orders_per_assigned_user"])
    free_frequency = float(exp_metrics.loc["free_delivery", "orders_per_assigned_user"])
    lift_pct = 100 * (free_frequency / control_frequency - 1)

    aov_by_group = exp_night.groupby("experiment_group").agg(aov=("gmv_abs", "mean"))
    aov_effect = mean_difference_test(
        exp_night.loc[exp_night["experiment_group"].eq("free_delivery"), "gmv_abs"],
        exp_night.loc[exp_night["experiment_group"].eq("control"), "gmv_abs"],
    )
    margin_by_user = exp_night.groupby(["experiment_group", "customer_id"])["contribution_margin"].sum().rename("night_margin").reset_index()
    margin_full = assignment.merge(margin_by_user, on=["experiment_group", "customer_id"], how="left")
    margin_full["night_margin"] = margin_full["night_margin"].fillna(0)
    margin_by_group = margin_full.groupby("experiment_group")["night_margin"].mean().rename("margin_per_assigned_user")
    margin_effect = mean_difference_test(
        margin_full.loc[margin_full["experiment_group"].eq("free_delivery"), "night_margin"],
        margin_full.loc[margin_full["experiment_group"].eq("control"), "night_margin"],
    )

    # Conversion test
    conv = exp_full.groupby("experiment_group")["converted"].agg(["sum", "count"])
    z = stats.norm.ppf(0.975)
    conv_p1 = conv.loc["free_delivery", "sum"] / conv.loc["free_delivery", "count"]
    conv_p0 = conv.loc["control", "sum"] / conv.loc["control", "count"]
    se_conv = np.sqrt(conv_p1 * (1 - conv_p1) / conv.loc["free_delivery", "count"] + conv_p0 * (1 - conv_p0) / conv.loc["control", "count"])
    conv_diff = conv_p1 - conv_p0
    conv_z = conv_diff / se_conv
    conv_p = 2 * stats.norm.sf(abs(conv_z))

    weekly_index = pd.date_range(since["week_start"].min(), since["week_start"].max(), freq="7D")
    weekly_night = exp_night.groupby(["week_start", "experiment_group"]).size().unstack(fill_value=0)
    weekly_night = weekly_night.reindex(weekly_index, fill_value=0)
    assigned_users_by_group = assignment.groupby("experiment_group")["customer_id"].nunique()
    weekly_novelty = weekly_night.rename_axis("week_start").stack().rename("night_orders").reset_index()
    weekly_novelty.columns = ["week_start", "experiment_group", "night_orders"]
    weekly_novelty["assigned_users"] = weekly_novelty["experiment_group"].map(assigned_users_by_group)
    weekly_novelty["orders_per_assigned_user"] = weekly_novelty["night_orders"] / weekly_novelty["assigned_users"]

    night_user_orders = since.groupby(["customer_id", "hour_band"]).size().unstack(fill_value=0)
    night_user_orders = night_user_orders.reindex(columns=["Night", "Day"], fill_value=0)
    cross_sell_users = assignment.merge(night_user_orders, on="customer_id", how="left")
    cross_sell_users[["Night", "Day"]] = cross_sell_users[["Night", "Day"]].fillna(0)
    cross_sell_users["cohort"] = np.where(cross_sell_users["Night"].gt(0), "Night buyers", "No night purchase")
    cross_sell = cross_sell_users.groupby("cohort").agg(
        assigned_users=("customer_id", "nunique"),
        daytime_active_pct=("Day", lambda values: 100 * values.gt(0).mean()),
        day_orders_per_assigned_user=("Day", "mean"),
        night_orders_per_assigned_user=("Night", "mean"),
    ).reset_index()

    weekly_night_counts = weekly_night.sum(axis=1).astype(float)
    night_forecast = forecast_four_weeks(weekly_night_counts)

    city_balance = pd.crosstab(assigned_customers["experiment_group"], assigned_customers["city"])
    city_balance_test = stats.chi2_contingency(city_balance)
    assigned_customers["signup_age_days"] = (
        pd.to_datetime(assigned_customers["assigned_at"]) - pd.to_datetime(assigned_customers["signup_date"])
    ).dt.days
    signup_age_effect = mean_difference_test(
        assigned_customers.loc[assigned_customers["experiment_group"].eq("free_delivery"), "signup_age_days"],
        assigned_customers.loc[assigned_customers["experiment_group"].eq("control"), "signup_age_days"],
    )
    randomization_balance = pd.DataFrame([
        {
            "experiment_group": group,
            "assigned_users": int((assignment["experiment_group"] == group).sum()),
            "share_pct": 100 * (assignment["experiment_group"] == group).mean(),
            "mean_signup_age_days": float(assigned_customers.loc[assigned_customers["experiment_group"].eq(group), "signup_age_days"].mean()),
        }
        for group in sorted(assignment["experiment_group"].unique())
    ])

    output = ROOT / "output"
    output.mkdir(exist_ok=True)
    delivered.to_csv(output / "cleaned_delivered_orders.csv", index=False)
    since.to_csv(output / "since_launch_delivered_orders.csv", index=False)
    net_gmv_city.to_csv(output / "net_gmv_by_city.csv", index=False)
    cm_band.to_csv(output / "contribution_margin_by_band.csv")
    cm_city.to_csv(output / "night_margin_by_city.csv")
    cm_city_band.to_csv(output / "contribution_margin_by_city_band.csv", index=False)
    delivered.attrs["night_store_cost_by_city"].to_csv(output / "night_store_cost_by_city.csv", index=False)
    exp_metrics.to_csv(output / "experiment_summary.csv")
    weekly_novelty.to_csv(output / "weekly_experiment_novelty.csv")
    cross_sell.to_csv(output / "night_day_cross_sell.csv", index=False)
    night_forecast.to_csv(output / "night_demand_forecast.csv", index=False)
    randomization_balance.to_csv(output / "experiment_randomization_balance.csv", index=False)
    city_balance.to_csv(output / "experiment_city_balance.csv")

    query_by_question = {
        "1": "SELECT COUNT(*) FROM cleaned_delivered_orders;",
        "2": "SELECT city, SUM(net_gmv) AS net_gmv FROM cleaned_delivered_orders WHERE is_since_launch = TRUE GROUP BY city ORDER BY net_gmv DESC;",
        "3": "SELECT 100.0 * COUNT(*) FILTER (WHERE hour_band = 'Night') / COUNT(*) FROM cleaned_delivered_orders WHERE is_since_launch = TRUE;",
        "4": "SELECT hour_band, AVG(gmv_abs) AS average_gmv FROM cleaned_delivered_orders WHERE is_since_launch = TRUE GROUP BY hour_band;",
        "5": "SELECT hour_band, 100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END) AS on_time_pct FROM cleaned_delivered_orders WHERE is_since_launch = TRUE GROUP BY hour_band;",
        "6": "SELECT hour_band, SUM(contribution_margin) / COUNT(*) AS cm_per_order FROM cleaned_delivered_orders WHERE is_since_launch = TRUE GROUP BY hour_band;",
        "7": "SELECT city, SUM(contribution_margin) / COUNT(*) AS cm_per_night_order FROM cleaned_delivered_orders WHERE is_since_launch = TRUE AND hour_band = 'Night' GROUP BY city ORDER BY cm_per_night_order LIMIT 1;",
        "8": "WITH n AS (SELECT customer_id, COUNT(*) AS night_orders FROM cleaned_delivered_orders WHERE is_since_launch = TRUE AND hour_band = 'Night' GROUP BY customer_id) SELECT 100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*) FROM n;",
        "9": "SELECT hour_band, 100.0 * SUM(refund_gmv) / SUM(gmv_abs) AS refund_rate_pct FROM cleaned_delivered_orders WHERE is_since_launch = TRUE GROUP BY hour_band;",
        "10": "SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed FROM raw_orders;",
        "11": "SELECT COUNT(*) FROM raw_orders WHERE created_at LIKE '%Z' OR source_system = 'legacy_pos';",
        "12": "WITH n AS (SELECT customer_id, COUNT(*) AS night_orders FROM cleaned_delivered_orders WHERE is_since_launch = TRUE AND hour_band = 'Night' GROUP BY customer_id), u AS (SELECT a.customer_id, a.experiment_group, COALESCE(n.night_orders, 0) AS night_orders FROM experiment_assignment a LEFT JOIN n USING (customer_id)), s AS (SELECT experiment_group, AVG(night_orders) AS orders_per_assigned_user FROM u GROUP BY experiment_group) SELECT s.*, 100.0 * (MAX(CASE WHEN experiment_group = 'free_delivery' THEN orders_per_assigned_user END) OVER () / MAX(CASE WHEN experiment_group = 'control' THEN orders_per_assigned_user END) OVER () - 1) AS lift_pct FROM s;",
    }
    answers = [
        ("1", "Delivered orders after cleaning (all 16 weeks)", len(delivered)),
        ("2", "Net GMV by city since launch", net_gmv_city.to_dict("records")),
        ("3", "Night orders share since launch (%)", 100 * len(night) / len(since)),
        ("4", "Average GMV: night vs day since launch", {"night": night["gmv_abs"].mean(), "day": day["gmv_abs"].mean()}),
        ("5", "On-time %: night vs day", on_time["on_time_pct"].to_dict()),
        ("6", "Contribution margin per order: night vs day", cm_band["cm_per_order"].to_dict()),
        ("7", "City with most negative night CM/order", cm_city.index[0]),
        ("8", "Night repeat rate (%)", night_repeat_pct),
        ("9", "Refund rate: night vs day (%)", refund_rate),
        ("10", "Duplicate order rows removed", context["duplicate_order_rows_removed"]),
        ("11", "Raw rows with UTC timestamps", context["utc_rows"]),
        ("12", "Experiment: night orders per assigned user and lift", {
            **exp_metrics["orders_per_assigned_user"].to_dict(),
            "lift_pct": float(lift_pct),
        }),
    ]
    answer_table = pd.DataFrame(
        [{"question": question, "metric": metric, "answer": answer, "query": query_by_question[question]}
         for question, metric, answer in answers]
    )
    answer_table.to_json(output / "answer_table.json", orient="records", indent=2)
    answer_table.to_csv(output / "answer_table.csv", index=False)

    raw = pd.read_csv(ROOT / "orders.csv")
    qa = pd.DataFrame([
        {"metric": "Raw rows", "count": context["raw_rows"]},
        {"metric": "UTC timestamp rows", "count": context["utc_rows"]},
        {"metric": "Duplicate order rows removed", "count": context["duplicate_order_rows_removed"]},
        {"metric": "Test rows removed", "count": context["test_rows_removed"]},
        {"metric": "Raw test-flagged rows", "count": context["raw_test_flagged_rows"]},
        {"metric": "Cancelled rows removed", "count": context["cancelled_rows_removed"]},
        {"metric": "Raw cancelled rows", "count": context["raw_cancelled_rows"]},
        {"metric": "Raw refund rows", "count": context["raw_refund_rows"]},
        {"metric": "Negative-GMV refund rows", "count": context["negative_refund_rows"]},
        {"metric": "Refund rows", "count": context["refund_rows"]},
        {"metric": "Matched refund rows", "count": context["matched_refund_rows"]},
        {"metric": "Unmatched refund rows", "count": context["unmatched_refund_rows"]},
        {"metric": "Cleaned delivered rows", "count": len(delivered)},
        {"metric": "Raw city spellings", "count": context["raw_city_variants"]},
        {"metric": "Canonical city names", "count": context["clean_city_variants"]},
        {"metric": "Rows with city spelling normalized", "count": context["city_rows_normalized"]},
    ])
    qa.to_csv(output / "data_quality_counts.csv", index=False)
    data_quality_details = pd.DataFrame([
        {"issue": "Duplicate order IDs", "before": context["raw_rows"], "rows_affected": context["duplicate_order_rows_removed"], "after": context["rows_after_deduplication"], "fix": "Keep the first row for each order_id."},
        {"issue": "Test orders", "before": context["rows_after_deduplication"], "rows_affected": context["test_rows_removed"], "after": context["rows_after_test_filter"], "fix": "Exclude rows flagged is_test."},
        {"issue": "Cancelled orders", "before": context["rows_after_test_filter"], "rows_affected": context["cancelled_rows_removed"], "after": context["rows_after_cancelled_filter"], "fix": "Exclude CANCELLED status."},
        {"issue": "Mixed UTC and IST timestamps", "before": context["raw_rows"], "rows_affected": context["utc_rows"], "after": context["raw_rows"], "fix": "Convert Z/legacy_pos timestamps to Asia/Kolkata before deriving date and hour."},
        {"issue": "Noncanonical city spellings", "before": context["raw_rows"], "rows_affected": context["city_rows_normalized"], "after": context["raw_rows"], "fix": f"{context['raw_city_variants']} raw spellings are trimmed and mapped to {context['clean_city_variants']} canonical city names; no rows are dropped."},
        {"issue": "Refund transactions", "before": context["raw_refund_rows"], "rows_affected": context["raw_refund_rows"], "after": 0, "fix": f"{context['refund_rows']:,} eligible refund rows remain after deduplication/test/cancel filtering; all match delivered orders and are subtracted from net GMV. Refund transactions are excluded from the delivered-order denominator."},
        {"issue": "Negative refund GMV", "before": context["negative_refund_rows"], "rows_affected": context["negative_refund_rows"], "after": 0, "fix": "Convert negative refund GMV to its positive magnitude, then subtract it from the matched delivered order."},
    ])
    data_quality_details.to_csv(output / "data_quality_details.csv", index=False)

    experiment_stats = {
        "frequency_ttest_p": frequency_effect["p_value"],
        "frequency_diff": frequency_effect["difference"],
        "frequency_ci_low": frequency_effect["ci_low"],
        "frequency_ci_high": frequency_effect["ci_high"],
        "frequency_lift_pct": float(lift_pct),
        "conversion_diff_pct_points": float(100 * conv_diff),
        "conversion_p": float(conv_p),
        "conversion_ci_low_pct_points": float(100 * (conv_diff - z * se_conv)),
        "conversion_ci_high_pct_points": float(100 * (conv_diff + z * se_conv)),
        "aov": aov_by_group["aov"].to_dict(),
        "aov_effect": aov_effect,
        "margin_per_assigned_user": margin_by_group.to_dict(),
        "margin_effect": margin_effect,
        "city_balance_chi2_p": float(city_balance_test.pvalue),
        "signup_age_effect": signup_age_effect,
        "novelty_first_week_orders_per_assigned_user": weekly_novelty[weekly_novelty["week_start"].eq(weekly_index[0])].set_index("experiment_group")["orders_per_assigned_user"].to_dict(),
        "novelty_last_week_orders_per_assigned_user": weekly_novelty[weekly_novelty["week_start"].eq(weekly_index[-1])].set_index("experiment_group")["orders_per_assigned_user"].to_dict(),
        "night_store_cost_per_order": float(delivered.attrs["store_cost_per_night_order"]),
        "night_store_nights": int(delivered.attrs["night_store_nights"]),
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
