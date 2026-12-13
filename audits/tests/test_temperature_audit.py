"""Tests for audit counting semantics; no database or source dataset needed."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analyze_temperatures import availability, cadence, timestamp, verify_source


class TemperatureAuditTests(unittest.TestCase):
    def test_exact_matching_does_not_fill_gaps_or_use_future_values(self):
        rows = availability([[0, 900, 3600], [60, 3660]], [0, 3600], 0)
        self.assertEqual([r['stations'] for r in rows], [1, 1])

    def test_tolerance_includes_boundary_but_never_future(self):
        rows = availability([[0], [100], [901]], [900], 900)
        self.assertEqual(rows[0]['stations'], 2)
        self.assertEqual(rows[0]['exact'], 0)
        self.assertEqual(rows[0]['max_age_seconds'], 900)

    def test_coverage_accounts_for_window_edges(self):
        r = cadence([900, 1800, 2700], 0, 4500)
        self.assertEqual(r['expected_slots'], 5)
        self.assertEqual(r['missing_slots'], 2)
        self.assertEqual(r['grid_coverage_pct'], 60)

    def test_phase_and_off_grid(self):
        r = cadence([300, 1200, 2100, 2400, 3000], 0, 3600)
        self.assertEqual(r['cadence_seconds'], 900)
        self.assertEqual(r['phase_seconds'], 300)
        self.assertEqual(r['off_grid'], 1)
        self.assertEqual(r['matched_slots'], 4)

    def test_modal_ties_are_flagged_not_hidden(self):
        r = cadence([0, 900, 2700], 0, 3600)
        self.assertTrue(r['mode_tied'])
        self.assertEqual(r['cadence_seconds'], 900)

    def test_singleton_does_not_invent_frequency(self):
        self.assertIsNone(cadence([0], 0, 3600)['cadence_seconds'])

    def test_timezone_normalization_and_naive_rejection(self):
        self.assertEqual(
            timestamp('2026-08-01T02:00:00+02:00'), timestamp('2026-08-01T00:00:00Z')
        )
        with self.assertRaises(ValueError):
            timestamp('2026-08-01T00:00:00')

    def test_raw_comparison_respects_nulls_and_end_exclusion(self):
        row = lambda date, value, network='sir-toscana': dict(
            date=date,
            network=network,
            data=[
                dict(
                    level=[103, 2000, None, None],
                    timerange=[254, 0, 0],
                    vars={'B12101': {'v': value}},
                )
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sample.jsonl'
            path.write_text(
                '\n'.join(
                    json.dumps(r)
                    for r in [
                        row('2026-08-01T00:00:00Z', 300),
                        row('2026-08-01T00:15:00Z', None),
                        row('2026-08-02T00:00:00Z', 301),
                        row('2026-08-01T00:00:00Z', 302, 'other-network'),
                    ]
                )
            )
            result = verify_source(
                path,
                dict(
                    window_start='2026-08-01T00:00:00Z',
                    window_end_exclusive='2026-08-02T00:00:00Z',
                    time_counts=[dict(at='2026-08-01T00:00:00Z', stations=1)],
                ),
            )
            self.assertEqual(result['nonnull_temperatures'], 1)
            self.assertEqual(result['null_temperatures'], 1)
            self.assertEqual(result['temporal_count_mismatches'], [])


if __name__ == '__main__':
    unittest.main()
