"""Unit tests for the spatial component A (run with models/.venv/bin/python)."""

import math
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from models.ab.spatial_common import (
    FEATURES,
    FORBIDDEN_PREDICTORS,
    GROUPS,
    Grid,
    average_to_grid,
    balanced_folds,
    best_per_cell,
    cos_incidence,
    dilate,
    focal_mean,
    rotate_to_true_north,
    solar_position,
    terrain_normals,
    true_north_grid_azimuth,
)
from models.ab.spatial_dataset import (
    S2_SQL,
    cells_from_rows,
    composite,
    s2_footprint_check,
)
from models.ab import spatial_train

AREZZO = (11.88068, 43.46276)


class SolarGeometry(unittest.TestCase):
    def max_elevation(self, day):
        start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        samples = [
            solar_position(start + timedelta(minutes=m), *AREZZO)
            for m in range(0, 1440)
        ]
        return max(samples)

    def test_solstice_noon_elevation_and_azimuth(self):
        elevation, azimuth = self.max_elevation(date(2026, 6, 21))
        self.assertAlmostEqual(elevation, 90 - AREZZO[1] + 23.44, delta=0.15)
        self.assertAlmostEqual(azimuth, 180, delta=1.0)
        elevation, _ = self.max_elevation(date(2025, 12, 21))
        self.assertAlmostEqual(elevation, 90 - AREZZO[1] - 23.44, delta=0.15)

    def test_morning_sun_is_in_the_east(self):
        _, azimuth = solar_position(
            datetime(2026, 8, 7, 7, 0, tzinfo=timezone.utc), *AREZZO
        )
        self.assertTrue(60 < azimuth < 150)

    def test_flat_surface_incidence_is_sine_of_elevation(self):
        value = cos_incidence(np.array(0.0), np.array(0.0), np.array(1.0), 55.0, 140.0)
        self.assertAlmostEqual(float(value), math.sin(math.radians(55.0)), places=12)


class Terrain(unittest.TestCase):
    def test_plane_rising_east_faces_west(self):
        x = np.arange(20) * 10.0
        dem = np.tile(0.1 * x, (20, 1))
        east, north, up = terrain_normals(dem, 10.0)
        slope = math.atan(0.1)
        self.assertAlmostEqual(float(east[10, 10]), -math.sin(slope), places=9)
        self.assertAlmostEqual(float(north[10, 10]), 0.0, places=9)
        self.assertAlmostEqual(float(up[10, 10]), math.cos(slope), places=9)
        self.assertTrue(np.isnan(east[0, 0]))

    def test_plane_rising_north_faces_south(self):
        rows = np.arange(20)[:, None] * 10.0
        dem = np.tile(
            -0.2 * rows, (1, 20)
        )  # row 0 is north, so elevation increases northward
        _, north, _ = terrain_normals(dem, 10.0)
        self.assertLess(float(north[10, 10]), 0)

    def test_rotation_to_true_north(self):
        # True north lies at grid azimuth -2 deg, so grid north is 2 deg east of true north.
        e, n = rotate_to_true_north(np.array(0.0), np.array(1.0), -2.0)
        self.assertAlmostEqual(float(e), math.sin(math.radians(2.0)), places=12)
        self.assertAlmostEqual(float(n), math.cos(math.radians(2.0)), places=12)

    def test_grid_convergence_sign(self):
        self.assertAlmostEqual(
            true_north_grid_azimuth(32632, 9.0, 43.5), 0.0, delta=1e-3
        )
        self.assertLess(true_north_grid_azimuth(32632, 11.88, 43.46), -1.5)


class GridOperations(unittest.TestCase):
    def test_average_to_grid_coverage_and_real_zero(self):
        from rasterio.transform import from_origin

        grid = Grid(0.0, 0.0, 100.0, 100.0, 1, 1)
        source = np.zeros((10, 10))
        mean, coverage = average_to_grid(
            source, from_origin(0, 100, 10, 10), 32632, grid
        )
        self.assertEqual(float(mean[0, 0]), 0.0)
        self.assertAlmostEqual(float(coverage[0, 0]), 1.0)
        source[:5] = np.nan
        source[5:] = 10.0
        mean, coverage = average_to_grid(
            source, from_origin(0, 100, 10, 10), 32632, grid
        )
        self.assertAlmostEqual(float(mean[0, 0]), 10.0)
        self.assertAlmostEqual(float(coverage[0, 0]), 0.5)

    def test_focal_mean_matches_brute_force(self):
        rng = np.random.default_rng(1)
        a = rng.random((12, 15))
        a[rng.random(a.shape) < 0.3] = np.nan
        result = focal_mean(a, 3, 0.5)
        for i in range(12):
            for j in range(15):
                window = np.pad(a, 1, constant_values=np.nan)[i : i + 3, j : j + 3]
                valid = np.isfinite(window).sum()
                expected = np.nanmean(window) if valid >= 4.5 else np.nan
                np.testing.assert_allclose(result[i, j], expected, equal_nan=True)

    def test_dilate(self):
        mask = np.zeros((7, 7), bool)
        mask[3, 3] = True
        self.assertEqual(int(dilate(mask, 1).sum()), 9)
        self.assertEqual(int(dilate(mask, 2).sum()), 25)

    def test_best_per_cell_and_composite(self):
        c1 = (np.array([[1.0, 0.5]]), np.array([[[1.0, 2.0]]]))
        c2 = (np.array([[0.9, 0.9]]), np.array([[[5.0, 6.0]]]))
        count, values = best_per_cell([c1, c2])
        np.testing.assert_array_equal(values[0], [[1.0, 6.0]])
        tie = best_per_cell([c1, (np.array([[1.0, 0.0]]), np.array([[[9.0, 9.0]]]))])
        self.assertEqual(float(tie[1][0, 0, 0]), 1.0)

        when = datetime(2026, 7, 1, 10, tzinfo=timezone.utc)
        cache = {
            1: (np.array([[1.0]]), np.full((5, 1, 1), 1.0)),
            2: (np.array([[1.0]]), np.full((5, 1, 1), 3.0)),
            3: (np.array([[0.5]]), np.full((5, 1, 1), 100.0)),  # insufficient support
            4: (np.array([[1.0]]), np.full((5, 1, 1), 50.0)),
        }  # outside the window
        acquisitions = [
            (1, when - timedelta(days=3)),
            (2, when + timedelta(days=4)),
            (3, when + timedelta(days=1)),
            (4, when + timedelta(days=20)),
        ]
        median, dates, n = composite(acquisitions, cache, when, 15, 0.8)
        self.assertEqual(len(dates), 3)
        self.assertEqual(float(median[0, 0, 0]), 2.0)
        self.assertEqual(int(n[0, 0]), 2)

    def test_balanced_folds_deterministic(self):
        folds = balanced_folds(range(23), 5, "seed")
        self.assertEqual(folds, balanced_folds(range(23), 5, "seed"))
        sizes = np.bincount(list(folds.values()))
        self.assertLessEqual(sizes.max() - sizes.min(), 1)


class Sentinel2Indexing(unittest.TestCase):
    """Regression tests for the transposed-cell bug found on 10 November 2026."""

    def test_sql_columns_are_iy_then_ix(self):
        import re

        select = S2_SQL.split("FROM")[0]
        aliases = re.findall(r"AS (\w+)", select)
        self.assertEqual(aliases[:2], ["iy", "ix"])
        iy_expr, ix_expr = (
            select.split("AS iy")[0],
            select.split("AS iy")[1].split("AS ix")[0],
        )
        self.assertIn("p.row", iy_expr)
        self.assertIn("ymax", iy_expr)
        self.assertIn("p.col", ix_expr)
        self.assertIn("xmin", ix_expr)

    def test_cells_from_rows_orientation(self):
        grid = Grid(0.0, 0.0, 500.0, 300.0, 3, 5)
        support, values = cells_from_rows(
            [(1, 3, 20, 0.5), (0, 4, 25, 0.7), (7, 0, 25, 9.0)], grid, 1, 25
        )
        self.assertEqual(float(support[1, 3]), 0.8)
        self.assertEqual(float(values[0, 0, 4]), 0.7)
        self.assertEqual(int((support > 0).sum()), 2)  # out-of-grid row ignored

    def test_footprint_guard(self):
        cache = {1: (np.array([[1.0, 0.0], [1.0, 1.0]]), None)}
        iy, ix = np.array([0, 0, 1, 1]), np.array([0, 1, 0, 1])
        with self.assertRaises(ValueError):
            s2_footprint_check(cache, iy, ix)
        self.assertEqual(s2_footprint_check(cache, iy, ix, minimum=0.7), 0.75)


class UrbanCovariates(unittest.TestCase):
    def test_class_shares_from_a_categorical_raster(self):
        import tempfile
        import rasterio
        from rasterio.transform import from_origin
        from models.ab.spatial_common import class_shares_to_grid

        # One 100 m cell = 10 x 10 pixels at 10 m in EPSG:32632: 30 buildings (111),
        # 20 generic consumption (1), 40 not consumed (2), 10 NoData (255).
        codes = np.full((10, 10), 2, dtype="uint8")
        codes[:3] = 111
        codes[3:5] = 1
        codes[9] = 255
        grid = Grid(700000.0, 4800000.0, 700100.0, 4800100.0, 1, 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "codes.tif"
            with rasterio.open(
                path,
                "w",
                driver="GTiff",
                width=10,
                height=10,
                count=1,
                dtype="uint8",
                crs="EPSG:32632",
                transform=from_origin(700000, 4800100, 10, 10),
                nodata=255,
            ) as ds:
                ds.write(codes, 1)
            shares, coverage, epsg = class_shares_to_grid(
                path, grid, {"consumed": [1, 111], "buildings": [111]}, 255
            )
        self.assertEqual(epsg, 32632)
        self.assertAlmostEqual(float(coverage[0, 0]), 0.9)
        self.assertAlmostEqual(float(shares["consumed"][0, 0]), 50 / 90, places=5)
        self.assertAlmostEqual(float(shares["buildings"][0, 0]), 30 / 90, places=5)

    def test_ascii_grid_reader(self):
        from models.ab.heights import read_ascii_grid

        text = (
            b"ncols 3\nnrows 2\nxllcorner 100.5\nyllcorner 200.0\ncellsize 1\nnodata_value -9999\n"
            b"1 2 3\n4 -9999 6\n"
        )
        array, xll, yll, size = read_ascii_grid(text)
        self.assertEqual((xll, yll, size), (100.5, 200.0, 1.0))
        self.assertEqual(array.shape, (2, 3))
        self.assertTrue(np.isnan(array[1, 1]))
        self.assertEqual(float(array[0, 2]), 3.0)  # first data row is the northern row
        with self.assertRaises(ValueError):
            read_ascii_grid(text.replace(b"6\n", b"\n"))

    def test_feature_sets_and_groups(self):
        from models.ab.spatial_common import FEATURE_SETS, ISPRA_FEATURES, groups_for

        self.assertEqual(FEATURE_SETS["base"], FEATURES)
        self.assertEqual(FEATURE_SETS["ispra"], FEATURES + ISPRA_FEATURES)
        for features in FEATURE_SETS.values():
            grouped = [f for cols in groups_for(features).values() for f in cols]
            self.assertEqual(sorted(grouped), sorted(features))
            self.assertFalse(set(features) & FORBIDDEN_PREDICTORS)


class Contracts(unittest.TestCase):
    def test_no_target_leakage(self):
        self.assertFalse(set(FEATURES) & FORBIDDEN_PREDICTORS)
        self.assertFalse(any("lst" in f or "temperature" in f for f in FEATURES))

    def test_groups_cover_every_feature_once(self):
        grouped = [f for cols in GROUPS.values() for f in cols]
        self.assertEqual(sorted(grouped), sorted(FEATURES))

    def test_fold_sets_are_separated_in_time_space_and_embargo(self):
        grid = Grid(0.0, 0.0, 9000.0, 9000.0, 90, 90)
        rows = []
        start = datetime(2026, 1, 1, 10, tzinfo=timezone.utc)
        for d in range(0, 80, 4):
            when = start + timedelta(days=d)
            for iy in range(0, 90, 3):
                for ix in range(0, 90, 3):
                    rows.append(
                        dict(
                            date=when.date().isoformat(), observed_at=when, iy=iy, ix=ix
                        )
                    )
        data = pd.DataFrame(rows)
        data["observed_at"] = pd.to_datetime(data.observed_at, utc=True)
        data, grid_fold = spatial_train.assign_folds(data, grid, start.date())
        seconds = (
            (data.observed_at - pd.Timestamp("1970-01-01", tz="UTC"))
            .dt.total_seconds()
            .to_numpy()
        )
        for k in range(spatial_train.FOLDS):
            train, test = spatial_train.fold_sets(data, grid_fold, k)
            self.assertTrue(test.any() and train.any())
            self.assertFalse((train & test).any())
            self.assertFalse(set(data.time_block[train]) & set(data.time_block[test]))
            # Every training cell is more than 500 m (Chebyshev) from every test-fold block.
            near = dilate(grid_fold == k, spatial_train.BUFFER_CELLS)
            self.assertFalse(near[data.iy[train], data.ix[train]].any())
            gap = np.abs(seconds[train][:, None] - np.unique(seconds[test])[None]).min()
            self.assertGreater(gap, spatial_train.EMBARGO_SECONDS)


if __name__ == "__main__":
    unittest.main()
