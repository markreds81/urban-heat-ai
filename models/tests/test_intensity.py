"""Unit tests for component B (run with models/.venv/bin/python)."""

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from models.ab import intensity_train as it
from models.ab import reference_sensitivity as rs


def frame(days):
    t = pd.to_datetime(
        [
            pd.Timestamp("2026-04-01 10:00", tz="UTC") + pd.Timedelta(days=d)
            for d in days
        ]
    )
    f = pd.DataFrame(
        {"observed_at": t, "ndvi_contrast": np.linspace(-0.3, 0.1, len(days))}
    )
    f["target_b"] = 10 * f.ndvi_contrast + 1
    f["block"] = [d // it.BLOCK_DAYS for d in days]
    for c in it.S2_FEATURES + it.WEATHER_FEATURES:
        f[c] = np.random.default_rng(0).random(len(f))
    return f


class LeaveOneBlockOut(unittest.TestCase):
    def test_every_scene_predicted_and_linear_signal_recovered(self):
        f = frame([0, 1, 9, 17, 18, 25, 33, 41, 49, 57])
        p = it.lobo_predictions(f, "ndvi_contrast")
        self.assertTrue(np.isfinite(p).all())
        np.testing.assert_allclose(p, f.target_b, atol=1e-9)

    def test_block_and_embargo_are_excluded_from_training(self):
        # Scenes on days 7 and 8 fall in different blocks but are 24 h apart:
        # the mean model for day 8 must ignore day 7 (embargo) and day 8 itself.
        f = frame([0, 7, 8, 30])
        f["target_b"] = [1.0, 100.0, 5.0, 3.0]
        p = it.lobo_predictions(f, "mean")
        self.assertAlmostEqual(p[2], 2.0)  # mean of days 0 and 30 only
        # Day 7 shares block 0 with day 0 and day 8 is embargoed: only day 30 remains.
        self.assertAlmostEqual(p[1], 3.0)

    def test_weather_is_not_in_primary_pool(self):
        for key in it.PRIMARY_POOL:
            self.assertFalse(set(it.CANDIDATES[key]) & set(it.WEATHER_FEATURES))
        self.assertFalse(
            any(
                "lst" in c or "rural_temperature" in c or "median" in c
                for cols in it.CANDIDATES.values()
                for c in cols
            )
        )


class ReferenceSensitivity(unittest.TestCase):
    def test_variant_masks_are_nested_and_inside(self):
        land = np.array([[40, 40, 40, 50], [40, 10, 80, 0]])
        dtm = np.array([[250.0, 300.0, 240.0, 250.0], [250.0, 250.0, 250.0, np.nan]])
        dist = np.array([[600.0, 700.0, 100.0, 0.0], [800.0, 900.0, 900.0, np.nan]])
        inside = np.ones_like(land, bool)
        inside[1, 0] = False
        m = rs.variant_masks(land, dtm, dist, inside)
        np.testing.assert_array_equal(m["cropland"], [[1, 1, 1, 0], [0, 0, 0, 0]])
        np.testing.assert_array_equal(m["cropland_500m"], [[1, 1, 0, 0], [0, 0, 0, 0]])
        np.testing.assert_array_equal(m["adopted"], [[1, 0, 0, 0], [0, 0, 0, 0]])
        np.testing.assert_array_equal(
            m["nonurban_nonwater"], [[1, 1, 1, 0], [0, 1, 0, 0]]
        )
        np.testing.assert_array_equal(
            m["nonurban_500m_230_270"], [[1, 0, 0, 0], [0, 1, 0, 0]]
        )
        self.assertFalse((m["nonurban_500m_230_270"] & ~m["nonurban_nonwater"]).any())
        self.assertFalse((m["adopted"] & ~m["cropland_500m"]).any())

    def test_reference_rule_purity_coverage_and_statistics(self):
        temperature = np.array([10.0, 20.0, 30.0, 99.0])
        fraction = np.array([1.0, 1.0, 0.5, 0.79])  # last two are not pure enough
        valid = np.array([True, True, True, True])
        mean, median, coverage = rs.reference_temperature(
            temperature, valid, fraction, mask_area=2.0, pixel_area=1.0
        )
        self.assertEqual((mean, coverage), (15.0, 1.0))
        self.assertIn(median, (10.0, 20.0))
        mean, _, coverage = rs.reference_temperature(
            temperature,
            np.array([True, False, True, True]),
            fraction,
            mask_area=2.0,
            pixel_area=1.0,
        )
        self.assertIsNone(mean)
        self.assertEqual(coverage, 0.5)

    def test_weighted_median(self):
        self.assertEqual(
            rs.weighted_median(np.array([1.0, 2.0, 3.0]), np.array([1.0, 1.0, 5.0])),
            3.0,
        )


if __name__ == "__main__":
    unittest.main()
