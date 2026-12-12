import sys, unittest
from pathlib import Path
import pandas as pd, numpy as np
from models.direct.contract import CORE, SIR, complete, predict_bundle, source_array
from models.direct.train import assignment, weights, weighted_median


class Dummy:
    def predict(self, x):
        return np.ones(len(x))


class Contracts(unittest.TestCase):
    def test_no_target_leakage(self):
        self.assertFalse(
            set(CORE + SIR)
            & {
                'target_suhi',
                'landsat_temperature',
                'rural_temperature',
                'rural_coverage',
                'target_coverage',
            }
        )

    def test_missing_input_cannot_predict(self):
        f = pd.DataFrame({'a': [1.0, np.nan]})
        b = {'features': ['a'], 'estimator': Dummy()}
        with self.assertRaises(ValueError):
            predict_bundle(b, f)
        with self.assertRaises(ValueError):
            predict_bundle(b, pd.DataFrame({'other': [1.0]}))
        np.testing.assert_equal(predict_bundle(b, f.iloc[:1]), [1.0])

    def test_sir_is_separate_complete_contract(self):
        f = pd.DataFrame({k: [1.0] for k in CORE})
        f['sir_air_temperature'] = np.nan
        self.assertTrue(complete(f, CORE)[0])
        for k in SIR:
            if k not in f:
                f[k] = 1.0
        self.assertFalse(complete(f, CORE + SIR)[0])

    def test_full_source_coverage_and_real_zero(self):
        rows = [(r, c) for r in range(10) for c in range(10)]
        mean, cov = source_array(
            rows, [0.0] * 100, 10, (0, 100), 32632, [0, 0, 100, 100], [1, 1]
        )
        self.assertAlmostEqual(float(mean[0, 0]), 0.0)
        self.assertAlmostEqual(float(cov[0, 0]), 1.0)
        vals = [np.nan] * 50 + [10.0] * 50
        mean, cov = source_array(
            rows, vals, 10, (0, 100), 32632, [0, 0, 100, 100], [1, 1]
        )
        self.assertAlmostEqual(float(mean[0, 0]), 10.0)
        self.assertAlmostEqual(float(cov[0, 0]), 0.5)

    def test_date_weighting(self):
        f = pd.DataFrame({'date': ['a', 'a', 'a', 'b']})
        w = weights(f)
        self.assertAlmostEqual(w[:3].sum(), w[3])
        self.assertEqual(weighted_median(np.array([1.0, 2.0, 3.0, 100.0]), w), 3.0)

    def test_whole_acquisition_blocks(self):
        from datetime import date, timedelta

        anchor = date(2025, 10, 7)
        dates = [anchor + timedelta(days=8 * i + j) for i in range(12) for j in [0, 1]]
        plan = assignment(dates, anchor)
        self.assertEqual(set(plan.values()), {'train', 'validation', 'test'})
        for a, b in zip(dates[::2], dates[1::2]):
            self.assertEqual(plan[(a - anchor).days // 8], plan[(b - anchor).days // 8])


if __name__ == '__main__':
    unittest.main()
