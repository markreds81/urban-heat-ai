"""Unit tests for the Hypothesis 2 external test (run with models/.venv/bin/python)."""

import sys
import unittest
from pathlib import Path

import numpy as np

from models.lst_fusion.fusion_external_dataset import (
    EMBARGO,
    MIN_ROWS,
    distance_to_invalid,
)
from models.lst_fusion import fusion_external_test as fet


class DistanceToInvalid(unittest.TestCase):
    def test_metres_to_nearest_invalid_municipal_cell(self):
        municipal = np.ones((1, 5), bool)
        valid = np.array([[False, True, True, True, True]])
        self.assertEqual(
            distance_to_invalid(municipal, valid)[0].tolist(),
            [0.0, 100.0, 200.0, 300.0, 400.0],
        )

    def test_cells_outside_municipality_are_not_invalid(self):
        municipal = np.array([[False, True, True]])
        valid = np.array([[False, True, True]])
        self.assertTrue(np.isinf(distance_to_invalid(municipal, valid)).all())


class Rules(unittest.TestCase):
    def test_section_13_constants(self):
        self.assertEqual(EMBARGO.total_seconds(), 86400)
        self.assertEqual(MIN_ROWS, 1000)
        self.assertEqual(fet.NEAR_INVALID_M, 300.0)
        self.assertEqual(fet.BLOCK_DAYS, 8)


if __name__ == "__main__":
    unittest.main()
