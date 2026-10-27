"""Numerical checks for mean contrast and missing-data handling."""
import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from summarize_suhii_scene import summarize

class ContrastTests(unittest.TestCase):
    def test_means_not_medians_and_qa_coverage(self):
        result = summarize(np.array([10., 12., 40., 20., 22., 80.]),
                           np.array([1, 1, 1, 1, 1, 0], dtype=bool),
                           np.array([1., 1., 1., 0., 0., 0.]),
                           np.array([0., 0., 0., 1., 1., 1.]), .95, 2)
        self.assertAlmostEqual(result['suhii'], 62/3 - 21)
        self.assertEqual(result['urban']['median'], 12)
        self.assertEqual(result['rural']['valid_fraction'], 2/3)

    def test_missing_or_overlapping_groups_fail(self):
        with self.assertRaises(ValueError):
            summarize(np.ones(2), np.ones(2, bool), np.ones(2), np.ones(2), .95, 1)
        with self.assertRaises(ValueError):
            summarize(np.ones(2), np.zeros(2, bool), np.array([1., 0.]),
                      np.array([0., 1.]), .95, 1)

if __name__ == '__main__':
    unittest.main()
