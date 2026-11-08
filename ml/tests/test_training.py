import unittest
from datetime import datetime,timedelta,timezone
import numpy as np
import pandas as pd
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from train import split_for,day_block,plan_sources,equal_date_weights,check_splits,FEATURES,flatten

class TrainingContracts(unittest.TestCase):
 def test_date_blocks_and_inspected_date(self):
  self.assertEqual(split_for('2026-08-07'),'train')
  d=datetime(2026,1,1,tzinfo=timezone.utc)
  for i in range(100):
   a=d+timedelta(days=i);b=a+timedelta(hours=3)
   self.assertEqual(day_block(a),day_block(b));self.assertEqual(split_for(a),split_for(b))
 def test_no_future_source_and_ambiguity_fails(self):
  dt=datetime(2026,7,1,tzinfo=timezone.utc)
  base=dict(pkid=1,mission='LANDSAT',observed_at=dt,product_id='LS',file_sha256='x',srid=32632)
  before=dict(pkid=2,mission='SENTINEL_2',observed_at=dt-timedelta(hours=1),product_id='S2',file_sha256='y',resolution_x=20)
  future={**before,'pkid':3,'observed_at':dt+timedelta(hours=1)}
  self.assertEqual(plan_sources([base,before,future])[0]['sentinel2_id'],2)
  with self.assertRaises(ValueError):plan_sources([base,future])
  with self.assertRaises(ValueError):plan_sources([base,before,{**before,'pkid':4}])
 def test_equal_date_training_weight(self):
  df=pd.DataFrame(dict(date=['a','a','a','b']))
  w=equal_date_weights(df)
  self.assertAlmostEqual(w[:3].sum(),w[3]);self.assertAlmostEqual(w.mean(),1)
 def test_feature_target_leakage(self):
  forbidden={'surface_temperature','x','y','observed_at','landsat_extraction_id','target_uncertainty','target_coverage'}
  for values in FEATURES.values():self.assertFalse(set(values)&forbidden)
 def test_embargo_blocks(self):
  dt=pd.to_datetime(['2026-01-01','2026-01-01T03:00:00'],format='mixed',utc=True)
  df=pd.DataFrame(dict(split=['train','test'],date=['2026-01-01']*2,time_block=[1,1],observed_at=dt))
  for c in ['slstr_observation_id','aq_temperature_id','itis_temperature_id','skytel_temperature_id','sir_temperature_id']:df[c]=[1,2]
  with self.assertRaises(ValueError):check_splits(df)
 def test_flatten_missing_and_source_guards(self):
  w=dict(provider='CNR',network='AQ',age=60,distance=100,
    temperature_id=1,temperature_at='2026-07-01T09:00:00+00:00',humidity_at=None,
    air_temperature=30,relative_humidity=None)
  row=dict(meteorology=[w],sentinel3=None,observed_at=datetime(2026,7,1,tzinfo=timezone.utc),
    landsat_extraction_id=1,cell_size=120,cell_row=1,cell_col=1,
    target_coverage=1,sentinel2_coverage=1,sentinel2_age=100)
  data=flatten([row]);self.assertTrue(data.has_urban_weather.iloc[0])
  self.assertTrue(np.isnan(data.aq_relative_humidity.iloc[0]))
  self.assertTrue(np.isnan(data.sir_air_temperature.iloc[0]))
  with self.assertRaises(ValueError):flatten([{**row,'meteorology':[{**w,'age':-1}]}])
  with self.assertRaises(ValueError):flatten([{**row,'sentinel2_age':-1}])
  with self.assertRaises(ValueError):flatten([{**row,'meteorology':[{**w,'humidity_at':'other'}]}])
if __name__=='__main__':unittest.main()
