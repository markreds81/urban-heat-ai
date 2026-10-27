"""Synthetic tests of matching rules; no database writes or fabricated field results."""
from datetime import datetime,timedelta,timezone
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

MODULE=Path(__file__).resolve().parents[1]/'align_meteo_overpass.py'
if not MODULE.is_file():
    MODULE=Path(__file__).with_name('align_meteo_overpass.py')
spec=importlib.util.spec_from_file_location('align_meteo_overpass',MODULE)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
T=datetime(2026,8,7,9,58,48,824551,tzinfo=timezone.utc)


def observation(pkid,offset,context=1,station=1,value=25.0):
    return {'pkid':pkid,'fk_meteo_station':station,'fk_meteo_variable':1,'fk_meteo_context':context,
            'observed_at':m.iso(T+timedelta(seconds=offset)),'registered_at':None,'value':value}


def fixture(rows):
    return {'schema_version':1,'scene':{'target_at':m.iso(T),'target_at_rome':T.astimezone(m.ZoneInfo('Europe/Rome')).isoformat(),
            'scene_product_id':'SYNTHETIC','spatial_scope':{'kind':'test'}},
        'window_start':m.iso(T-timedelta(hours=1)),'window_end':m.iso(T+timedelta(hours=1)),
        'database':{'read_only':'on','isolation':'repeatable read'},
        'stations':[{'pkid':1,'code':'S1','display_name':'Synthetic 1','source':'TEST','network':'TEST',
            'longitude':11.8,'latitude':43.4,'elevation':None},
            {'pkid':2,'code':'S2','display_name':'Synthetic 2','source':'TEST','network':'TEST',
            'longitude':11.9,'latitude':43.5,'elevation':250}],
        'variables':[{'pkid':1,'code':'AIR_TEMP','unit':'°C','is_circular':False},
                     {'pkid':2,'code':'REL_HUMIDITY','unit':'%','is_circular':False}],
        'contexts':[{'pkid':1,'code':'INSTANT_2M','processing':'instant','period_seconds':None,
                     'level_type':'height_above_ground','level_height':2},
                    {'pkid':2,'code':'SUM_15MIN','processing':'sum','period_seconds':900,
                     'level_type':'surface','level_height':None}], 'observations':rows}


class AlignmentTests(unittest.TestCase):
    def test_exact_precision_and_no_rounding(self):
        rows=[observation(1,-48.824551),observation(2,11.175449)]
        self.assertIsNone(m.choose(rows,T,'exact',0))
        self.assertEqual(m.choose(rows,T,'backward',120)['pkid'],1)
        self.assertEqual(m.choose(rows,T,'nearest',120)['pkid'],2)
        self.assertEqual(m.stamp('2026-08-07T11:58:48.824551+02:00'),T)
        with self.assertRaisesRegex(ValueError,'offset'):
            m.stamp('2026-08-07T09:58:48')

    def test_ties_boundaries_and_zeros(self):
        rows=[observation(1,-120,value=0),observation(2,120)]
        self.assertEqual(m.choose(rows,T,'nearest',120)['pkid'],1)
        self.assertEqual(m.choose(rows,T,'backward',120)['value'],0)
        self.assertIsNone(m.choose(rows,T,'backward',119))
        self.assertEqual(m.choose([observation(3,0)],T,'exact',0)['pkid'],3)

    def test_missing_series_future_flags_and_read_only_export(self):
        snapshot=fixture([observation(1,-200),observation(2,60)])
        before=m.fingerprint(snapshot)
        results=m.align(snapshot)
        primary=results['primary']
        self.assertEqual(len(primary),1)
        self.assertEqual(primary[0]['time_offset'],-200)
        self.assertFalse(primary[0]['uses_future'])
        nearest=[r for r in results['matches'] if r['policy']=='nearest' and r['tolerance']==120 and r['matched']]
        self.assertEqual(len(nearest),1)
        self.assertTrue(nearest[0]['uses_future'])
        missing=[r for r in results['matches'] if r['fk_meteo_variable']==2]
        self.assertTrue(all(r['value'] is None and not r['matched'] for r in missing))
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory)/'out'
            report=m.export(snapshot,out)
            self.assertEqual(report['variables_without_observations_in_window'],['REL_HUMIDITY'])
            self.assertEqual(report['stations_in_scope'],2)
            saved=json.loads((out/'input_snapshot.json').read_text())
            replay=m.align(saved)
            self.assertEqual(results,replay)
            for filename,expected in report['outputs_sha256'].items():
                self.assertEqual(m.digest(out/filename),expected)
            with self.assertRaises(FileExistsError):
                m.export(snapshot,out)
        self.assertEqual(before,m.fingerprint(snapshot))

    def test_interval_and_context_conflicts_are_not_instant(self):
        result=m.align(fixture([observation(1,60,context=2)]))
        selected=[r for r in result['matches'] if r['matched']]
        self.assertTrue(selected)
        self.assertTrue(all(not r['instant_eligible'] for r in selected))
        self.assertTrue(all(r['interval_contains_overpass'] for r in selected))
        self.assertFalse(result['primary'])
        mixed=m.align(fixture([observation(1,-60),observation(2,-30,context=2)]))
        self.assertFalse(mixed['primary'])
        self.assertTrue(all(r['context_conflict'] for r in mixed['coverage'] if r['window_observations']))

    def test_duplicate_identity_and_short_window_fail(self):
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            m.align(fixture([observation(1,-60),observation(2,-60)]))
        f=fixture([]);f['window_end']=m.iso(T+timedelta(seconds=10))
        with self.assertRaisesRegex(ValueError,'window'):
            m.align(f)


if __name__=='__main__':
    unittest.main()
