"""Synthetic tests for local support and prespecified feature separation."""
from pathlib import Path
import sys
import unittest
import numpy as np
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from urban_network_comparison import NETWORKS,add_local_weather,feature_sets,assert_same_cells


class UrbanTests(unittest.TestCase):
    def test_frozen_membership_ignores_only_pandas_index(self):
        old=pd.DataFrame({'cell_id':['a','b']})
        new=pd.DataFrame({'cell_id':['a','b']},index=[100,300])
        assert_same_cells(old,new)
        with self.assertRaises(ValueError):assert_same_cells(old,new.iloc[::-1])

    def test_distance_age_and_missing_are_explicit(self):
        source=pd.DataFrame(dict(split=['train','validation','validation','buffer']))
        for net in NETWORKS:
            source[net+'_distance']=[4999.,5001.,100.,100.]
            source[net+'_temperature_age']=[100.,100.,-1.,1900.]
            source[net+'_humidity_age']=100.
            source[net+'_air_temperature']=30.
            source[net+'_relative_humidity']=40.
            source[net+'_station_id']=1
        result,audit=add_local_weather(source)
        for net in NETWORKS:
            self.assertEqual(result[net+'_local_available'].tolist(),[True,False,False,False])
            self.assertTrue(np.isnan(result[net+'_local_air_temperature'].iloc[1]))
            self.assertTrue(result[net+'_air_temperature'].eq(30).all())
        self.assertTrue(result.split.equals(source.split))

    def test_urban_primary_excludes_sir_and_control_excludes_weather(self):
        sets=feature_sets()
        self.assertFalse(any(k.startswith('sir_') for k in sets['satellites_urban']))
        for net in NETWORKS:self.assertIn(net+'_local_air_temperature',sets['satellites_urban'])
        self.assertIn('sir_air_temperature',sets['satellites_urban_sir'])
        self.assertFalse(any('local_air_temperature' in k for k in sets['coverage_control']))
        self.assertFalse(any('station_id' in k or k in ['x','y','target'] for cols in sets.values() for k in cols))


if __name__=='__main__':unittest.main()
