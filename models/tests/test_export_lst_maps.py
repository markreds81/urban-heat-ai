"""Unit tests for the Hypothesis 2 map export (run with models/.venv/bin/python)."""

import sys
import unittest
from datetime import time
from pathlib import Path

import numpy as np
import pandas as pd

from models.lst_fusion import export_lst_maps as ex


class Encoding(unittest.TestCase):
    def test_hundredths_and_missing(self):
        self.assertEqual(
            ex.encode(np.array([21.234, np.nan, -3.005])), [2123, None, -300]
        )


class RuralReference(unittest.TestCase):
    def setUp(self):
        self.weights = pd.DataFrame(
            dict(
                cell_row=[1, 2, 3],
                cell_col=[0, 0, 0],
                rural_area=[5000.0, 3000.0, 2000.0],
            )
        )

    def test_weighted_mean_when_coverage_is_enough(self):
        cells = pd.DataFrame(dict(cell_row=[1, 2, 9], cell_col=[0, 0, 0]))
        value, coverage = ex.rural_estimate(
            cells, np.array([30.0, 40.0, 99.0]), self.weights
        )
        self.assertAlmostEqual(coverage, 0.8)
        self.assertAlmostEqual(value, (5000 * 30 + 3000 * 40) / 8000)

    def test_no_reference_below_80_percent(self):
        cells = pd.DataFrame(dict(cell_row=[1, 3], cell_col=[0, 0]))
        value, coverage = ex.rural_estimate(cells, np.array([30.0, 40.0]), self.weights)
        self.assertIsNone(value)
        self.assertAlmostEqual(coverage, 0.7)

    def test_missing_estimates_do_not_count(self):
        cells = pd.DataFrame(dict(cell_row=[1, 2, 3], cell_col=[0, 0, 0]))
        value, coverage = ex.rural_estimate(
            cells, np.array([30.0, np.nan, 40.0]), self.weights
        )
        self.assertIsNone(value)
        self.assertAlmostEqual(coverage, 0.7)


class Contract(unittest.TestCase):
    def test_nominal_time_and_layers(self):
        self.assertEqual(ex.NOMINAL_UTC, time(9, 53, 18))
        self.assertEqual(ex.MIN_RURAL_COVERAGE, 0.8)
        kinds = {layer["id"]: layer["kind"] for layer in ex.LAYERS}
        self.assertEqual(
            kinds,
            dict(
                lst_model="model",
                suhi_model="model",
                s3_lst="observed",
                lst_observed="observed",
                suhi_observed="derived",
            ),
        )


if __name__ == "__main__":
    unittest.main()
