import unittest

import pandas as pd

from analysis import add_store_cost, classify_hour_band, forecast_four_weeks, mean_difference_test


class AnalysisTests(unittest.TestCase):
    def test_night_band_is_midnight_through_0359_ist(self):
        hours = pd.Series([0, 3, 4, 23])
        self.assertEqual(
            classify_hour_band(hours).tolist(),
            ["Night", "Night", "Day", "Day"],
        )

    def test_forecast_returns_four_weeks_with_nonnegative_intervals(self):
        weeks = pd.date_range("2026-09-28", periods=8, freq="7D")
        forecast = forecast_four_weeks(pd.Series([100, 104, 102, 110, 108, 114, 116, 120], index=weeks))
        self.assertEqual(len(forecast), 4)
        self.assertEqual(forecast["week_start"].iloc[0], pd.Timestamp("2026-11-23"))
        self.assertTrue((forecast["lower_95"] >= 0).all())
        self.assertTrue((forecast["lower_95"] <= forecast["forecast_orders"]).all())
        self.assertTrue((forecast["forecast_orders"] <= forecast["upper_95"]).all())

    def test_welch_effect_is_treatment_minus_control(self):
        result = mean_difference_test(pd.Series([5, 6, 7, 8]), pd.Series([1, 2, 3, 4]))
        self.assertEqual(result["difference"], 4.0)
        self.assertLess(result["ci_low"], result["difference"])
        self.assertGreater(result["ci_high"], result["difference"])

    def test_night_store_cost_is_allocated_within_city_and_keeps_empty_nights(self):
        orders = pd.DataFrame([
            {
                "order_id": f"O{index}",
                "store_id": "A1" if index < 2 else "B1",
                "city": "A" if index < 2 else "B",
                "created_at_ist": pd.Timestamp("2026-09-29"),
                "is_since_launch": True,
                "hour_band": "Night",
                "order_margin_before_store": 100.0,
            }
            for index in range(6)
        ])
        stores = pd.DataFrame([
            {"store_id": "A1", "city": "A", "night_enabled": True},
            {"store_id": "A2", "city": "A", "night_enabled": True},
            {"store_id": "B1", "city": "B", "night_enabled": True},
        ])

        result = add_store_cost(
            orders,
            stores,
            {"night_store_cost_per_store_per_night_inr": 10.0},
        )

        self.assertEqual(result["store_cost"].tolist(), [20.0, 20.0, 5.0, 5.0, 5.0, 5.0])
        self.assertEqual(result["store_cost"].sum(), 60.0)
        self.assertEqual(result.attrs["night_store_nights"], 6)


if __name__ == "__main__":
    unittest.main()
