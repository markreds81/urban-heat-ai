"""Unit tests for the Hypothesis 2 experiment (run with models/.venv/bin/python)."""

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from models.lst_fusion import fusion_train as ft


class Contract(unittest.TestCase):
    def test_no_temperature_target_or_reference_among_inputs(self):
        self.assertFalse(set(ft.INPUTS) & ft.FORBIDDEN)
        self.assertEqual(ft.INPUTS[:3], ["s3_lst", "s3_distance", "s3_offset_s"])
        self.assertEqual(len(ft.INPUTS), 3 + 28)
        self.assertEqual(ft.PRIMARY, [("M1", "M0"), ("M2", "M1"), ("M3", "M1")])
        self.assertEqual(ft.BOOTSTRAP, 10_000)


class CalibrationBaseline(unittest.TestCase):
    def test_recovers_linear_relation_on_support_means(self):
        rows = []
        for date, n_supports in [("2026-06-01", 3), ("2026-07-01", 6)]:
            for s in range(n_supports):
                s3 = 20.0 + 3 * s + (5 if date.endswith("07-01") else 0)
                for cell in range(4):  # cells of one support: mean equals 2 + 0.9 * s3
                    rows.append(
                        dict(
                            date=date,
                            s3_observation_id=f"{date}-{s}",
                            s3_lst=s3,
                            landsat_temperature=2 + 0.9 * s3 + (cell - 1.5),
                        )
                    )
        m0 = ft.fit_m0(pd.DataFrame(rows))
        self.assertAlmostEqual(m0["alpha"], 2.0, places=9)
        self.assertAlmostEqual(m0["beta"], 0.9, places=9)
        self.assertEqual(m0["supports"], 9)
        self.assertTrue(
            np.allclose(ft.predict_m0(m0, pd.DataFrame(dict(s3_lst=[10.0]))), [11.0])
        )


class Statistics(unittest.TestCase):
    def test_bootstrap_p_two_sided_with_floor(self):
        self.assertEqual(ft.bootstrap_p(np.ones(100)), 0.01)
        self.assertAlmostEqual(ft.bootstrap_p(np.r_[np.ones(90), -np.ones(10)]), 0.2)

    def test_holm_step_down(self):
        out = ft.holm({"a": 0.001, "b": 0.03, "c": 0.04})
        self.assertEqual([out[k]["step"] for k in "abc"], [1, 2, 3])
        self.assertAlmostEqual(out["a"]["level"], 0.05 / 3)
        self.assertTrue(out["a"]["significant"])
        self.assertFalse(out["b"]["significant"])  # 0.03 > 0.025
        self.assertFalse(out["c"]["significant"])  # stops after the first failure

    def test_verdicts(self):
        self.assertEqual(ft.verdict(0.2, True), "conferma")
        self.assertEqual(ft.verdict(-0.2, True), "smentita")
        self.assertEqual(ft.verdict(0.2, False), "non conclusivo")

    def test_block_bootstrap_resamples_blocks(self):
        dates = [f"2026-06-{d:02d}" for d in range(1, 7)]
        simple = pd.Series([2.0] * 6, index=dates)
        complex_ = pd.Series([1.0] * 6, index=dates)
        blocks = pd.Series([0, 0, 1, 1, 2, 2], index=dates)
        delta, sample = ft.block_bootstrap(
            simple, complex_, blocks, np.random.default_rng(0), draws=50
        )
        self.assertEqual(delta, 1.0)
        self.assertTrue(np.allclose(sample, 1.0))


class RuralReference(unittest.TestCase):
    def test_area_weighted_mean_per_date(self):
        frame = pd.DataFrame(
            dict(
                date=["d1", "d1", "d1", "d2"],
                cell_row=[1, 2, 3, 1],
                cell_col=[1, 1, 1, 1],
            )
        )
        weights = pd.DataFrame(
            dict(cell_row=[1, 2], cell_col=[1, 1], rural_area=[3000.0, 1000.0])
        )
        out = ft.rural_estimate(frame, [10.0, 20.0, 99.0, 5.0], weights)
        self.assertAlmostEqual(out["d1"], 12.5)
        self.assertAlmostEqual(out["d2"], 5.0)


if __name__ == "__main__":
    unittest.main()
