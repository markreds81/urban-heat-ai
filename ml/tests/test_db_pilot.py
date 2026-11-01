"""Scientific contract tests with synthetic values; never accuracy evidence."""
from dataclasses import replace
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import db_pilot as p


class ContractTests(unittest.TestCase):
    def test_source_selection_rejects_future_and_ambiguous_products(self):
        at=datetime(2026,8,7,10,tzinfo=timezone.utc)
        ls=dict(mission='LANDSAT',item_id=p.Config.scene,import_status='completed',observed_at=at,resolution_x=30)
        before=dict(mission='SENTINEL_2',item_id='past',import_status='completed',observed_at=at-timedelta(days=2),resolution_x=20)
        future=dict(before,item_id='future',observed_at=at+timedelta(minutes=1))
        slstr=dict(mission='SENTINEL_3',item_id='s3',import_status='completed',observed_at=at-timedelta(minutes=5),resolution_x=None)
        selected=p.select_sources([ls,before,future,slstr],p.Config())
        self.assertEqual(selected[1]['item_id'],'past')
        with self.assertRaises(ValueError):p.select_sources([ls,ls,before,slstr],p.Config())

    def test_target_quality_and_zero_are_preserved(self):
        data=pd.DataFrame(dict(observation_id=np.arange(16),pixel_id=np.arange(16),row=np.repeat(np.arange(4),4),col=np.tile(np.arange(4),4),
            surface_temperature=np.zeros(16),uncertainty=np.ones(16),**{k:np.zeros(16,dtype=int) for k in ['qa_fill','qa_dilated_cloud','qa_cirrus','qa_cloud','qa_cloud_shadow','qa_snow','qa_water']}))
        target,members=p.aggregate_target(data,dict(origin_x=0,origin_y=120),p.Config())
        self.assertEqual(target.target.iloc[0],0);self.assertTrue(target.target_eligible.iloc[0]);self.assertEqual(members.target_valid.sum(),16)
        data.loc[:4,'qa_water']=1
        target,_=p.aggregate_target(data,dict(origin_x=0,origin_y=120),p.Config())
        self.assertFalse(target.target_eligible.iloc[0])

    def test_s2_overlap_conserves_area_at_cell_boundary(self):
        # A 20 m source straddles two 120 m analysis cells equally.
        raw=pd.DataFrame(dict(x=[120.],y=[60.],scl=[4],qa_clear=[True],
            **{b:[.2] for b in p.BANDS},**{b+'_valid':[True] for b in p.BANDS}))
        target=pd.DataFrame(dict(cell_row=[0,0],cell_col=[0,1]))
        result,_=p.aggregate_s2(raw,target,dict(origin_x=0.,origin_y=120.),p.Config())
        np.testing.assert_allclose(result.s2_coverage,[200/14400,200/14400])
        np.testing.assert_allclose(result.ndvi,[0,0]);self.assertAlmostEqual((result.s2_coverage*14400).sum(),400)

    def test_spatial_split_has_buffer_and_no_shared_slstr_sources(self):
        x,y=np.meshgrid(np.arange(0,18000,120),np.arange(0,18000,120))
        x=x.ravel();y=y.ravel()
        frame=pd.DataFrame(dict(x=x,y=y,eligible=True,s3_observation_id=(x//1000)*100+y//1000))
        split,audit=p.spatial_split(frame,p.Config())
        train=split[split.split=='train'];test=split[split.split=='validation']
        self.assertGreaterEqual(audit['min_train_validation_distance'],1000)
        self.assertFalse(set(train.block_id)&set(test.block_id))
        self.assertFalse(set(train.s3_observation_id)&set(test.s3_observation_id))
        again,_=p.spatial_split(frame,p.Config());self.assertTrue(split.split.equals(again.split))

    def test_station_contexts_not_pooled(self):
        now=datetime(2026,8,7,10,tzinfo=timezone.utc)
        observations=[]
        for station,context,temperature in [(1,'INSTANT_2M',25.),(2,'INSTANT_4M',45.)]:
            for i,(variable,value,unit) in enumerate([('AIR_TEMP',temperature,'°C'),('REL_HUMIDITY',50.,'%')]):
                observations.append(dict(source='MH',network='SIR',context=context,observed_at=now-timedelta(minutes=10),
                    processing='instant',variable=variable,unit=unit,station_id=station,x=0.,y=0.,value=value,observation_id=station*10+i))
        target=pd.DataFrame(dict(x=[0.],y=[0.]))
        result,audit=p.attach_weather(target,pd.DataFrame(observations),now,p.Config())
        self.assertEqual(result.sir_air_temperature.iloc[0],25.);self.assertEqual(audit['SIR']['paired_stations'],1)
        observations[0]['observed_at']=now+timedelta(minutes=1)
        with self.assertRaisesRegex(ValueError,'Future'):p.attach_weather(target,pd.DataFrame(observations),now,p.Config())


if __name__=='__main__':unittest.main()
