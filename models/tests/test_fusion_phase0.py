"""Unit tests for Hypothesis 2 phase 0 (run with models/.venv/bin/python)."""

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from models.lst_fusion.fusion_phase0 import (
    MAX_DISTANCE_M,
    S3_SQL,
    assign_nearest,
    candidate_granules,
    select_granule,
)


class NearestAssignment(unittest.TestCase):
    def test_nearest_within_distance(self):
        cells = np.array([[0.0, 0.0], [1000.0, 0.0], [5000.0, 0.0]])
        centres = np.array([[100.0, 0.0], [1100.0, 0.0]])
        index, distance = assign_nearest(cells, centres, MAX_DISTANCE_M)
        self.assertEqual(index.tolist(), [0, 1, -1])
        self.assertEqual(distance[:2].tolist(), [100.0, 100.0])
        self.assertTrue(np.isinf(distance[2]))

    def test_no_centres(self):
        index, distance = assign_nearest(
            np.zeros((2, 2)), np.empty((0, 2)), MAX_DISTANCE_M
        )
        self.assertEqual(index.tolist(), [-1, -1])
        self.assertTrue(np.isinf(distance).all())


class GranuleSelection(unittest.TestCase):
    def setUp(self):
        self.when = pd.Timestamp("2026-08-15T10:00:00Z")
        self.cells = np.array([[0.0, 0.0], [200.0, 0.0]])

    def rows(self, extraction_id, minutes, x):
        return pd.DataFrame(
            dict(
                extraction_id=extraction_id,
                x=x,
                y=0.0,
                row_reference_at=[self.when + pd.Timedelta(minutes=minutes)],
            )
        )

    def test_closest_in_time_wins_even_with_less_coverage(self):
        rows = pd.concat(
            [self.rows(1, -50, 0.0), self.rows(2, 10, 1600.0)], ignore_index=True
        )
        candidates = candidate_granules(rows, self.when, self.cells)
        chosen = select_granule(candidates)
        self.assertEqual(chosen["extraction_id"], 2)
        self.assertEqual(chosen["median_offset_s"], 600.0)

    def test_granule_far_from_cells_is_not_a_candidate(self):
        rows = self.rows(3, 0, 10000.0)
        self.assertEqual(candidate_granules(rows, self.when, self.cells), [])
        self.assertIsNone(select_granule([]))

    def test_ties_broken_by_extraction_id(self):
        rows = pd.concat(
            [self.rows(5, -20, 0.0), self.rows(4, 20, 0.0)], ignore_index=True
        )
        self.assertEqual(
            select_granule(candidate_granules(rows, self.when, self.cells))[
                "extraction_id"
            ],
            4,
        )


class QueryContract(unittest.TestCase):
    def test_quality_rule_matches_audit(self):
        for clause in [
            "flag_day",
            "flag_land",
            "NOT o.flag_ocean",
            "NOT o.flag_inland_water",
            "NOT o.flag_unfilled",
            "NOT o.flag_cosmetic",
            "NOT o.flag_duplicate",
            "NOT o.flag_twilight",
            "NOT o.flag_snow",
            "NOT o.flag_summary_cloud",
            "NOT o.flag_summary_pointing",
            "o.uncertainty <= 3",
            "ST_Transform(o.geom, 32632)",
            "validation_status <> 'rejected'",
        ]:
            self.assertIn(clause, S3_SQL)


if __name__ == "__main__":
    unittest.main()
