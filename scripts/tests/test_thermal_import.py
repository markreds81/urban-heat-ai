"""Self-contained synthetic thermal deliveries; DB tests always roll back."""
import copy
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import thermal_import as t


def fixture(directory,kind):
    units={'LST_K/LST_uncertainty_K':'kelvin','LST_C':'gradi Celsius','longitude/latitude':'gradi WGS84'}
    if kind=='landsat':
        product=dict(resolution_m=30,sensor_resolution_m={'ST_B10':100},pixel_convention='center',
            boundary_rule='pixel center inside municipality',units=units,
            calibration={'ST_B10':dict(scale=.00341802,offset=149.,nodata=0.),'ST_QA':dict(scale=.01,offset=0.,nodata=-9999.)},
            qa_bitfields=[dict(name=k,offset=o,length=l) for k,o,l in t.LS_BITS])
        acquisitions=[dict(item_id=f'LC0{platform}_L2SP_192030_20260807_02_T1',platform=f'landsat-{platform}',
            time_utc='2026-08-07T09:58:48.824551+00:00',rows=2,rows_with_lst=1,rows_qa_clear=2,rows_fill=0,
            crs='EPSG:32632',transform=[30.,0.,699960.,0.,-30.,4900020.],shape=[2,2],source_row_offset=0,source_col_offset=0)
            for platform in [8,9]]
        header=t.LS_HEADER
    else:
        product=dict(nominal_resolution_m=1000,swath_shape=[1200,1500],units=units,
            boundary_rule='centro del pixel dichiarato dal prodotto dentro il comune',confidence_flags=t.S3_FLAGS,
            encodings={'LST':dict(data_type='int16',scale=.002,offset=290.,nodata=-32768),
                       'LST_uncertainty':dict(data_type='int16',scale=.002,offset=0.,nodata=-32768),
                       'confidence_in':dict(data_type='uint16',nodata=32),
                       'longitude_in':dict(scale=1e-6,offset=0.,nodata=-2147483648),
                       'latitude_in':dict(scale=1e-6,offset=0.,nodata=-2147483648)})
        acquisitions=[]
        for i in range(3):
            item=f'S3A_SL_2_LST_2026080{i+1}T090000_2026080{i+1}T090300_TEST'
            acquisitions.append(dict(item_id=item,platform='Sentinel-3A',product_name=item+'.SEN3',
                time_utc=f'2026-08-0{i+1}T09:01:30+00:00',start_utc=f'2026-08-0{i+1}T09:00:00Z',end_utc=f'2026-08-0{i+1}T09:03:00Z',
                processing_baseline='005',rows=0 if i==2 else 2,rows_with_lst=0 if i==2 else 1,
                rows_day=0 if i==2 else 1,rows_cosmetic=0 if i==2 else 1,rows_summary_cloud=0))
        header=t.S3_HEADER
    rows=[]
    for i,a in enumerate(acquisitions):
        for col in range(a['rows']):
            r=dict(observation_id=f'{i+1:064x}',item_id=a['item_id'],time_utc=a['time_utc'],row=0,col=col,longitude=11.8,latitude=43.5)
            if kind=='landsat':
                dn=50000 if col==0 else 0;uq=0 if col==0 else -9999;qa=64
                r.update(crs='EPSG:32632',resolution_m=30,x=699960+(col+.5)*30,y=4900020-15,
                    ST_B10_dn=dn,ST_QA_dn=uq,QA_PIXEL=qa)
                kelvin=dn*.00341802+149 if dn else None;unc=0 if col==0 else None
                for k,o,l in t.LS_BITS:r['qa_'+k]=(qa>>o)&((1<<l)-1)
            else:
                qa=1288 if col==0 else 40
                r.update(row_time_utc=a['end_utc'].replace('09:03:00','09:03:18'),LST_dn=10000 if col==0 else -32768,
                    LST_uncertainty_dn=500 if col==0 else -32768,confidence_in=qa)
                kelvin=310 if col==0 else None;unc=1 if col==0 else None
                for k,mask in t.S3_FLAGS.items():r['flag_'+k]=int(bool(qa&mask))
            r.update(LST_K='' if kelvin is None else kelvin,LST_C='' if kelvin is None else kelvin-273.15,
                LST_uncertainty_K='' if unc is None else unc)
            rows.append(r)
    m=dict(product=product,acquisitions=acquisitions,period=dict(start='2026-08-01T00:00:00Z',end='2026-08-07T23:59:59Z'),
           municipality={'istat_code':'051002'},verification={'status':'synthetic'})
    path=Path(directory)/(kind+'.csv')
    save(path,m,header,rows)
    return path,m,header,rows


def save(path,m,header,rows):
    with path.open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=header);writer.writeheader();writer.writerows(rows)
    path.with_name(path.stem+'_metadati.json').write_text(json.dumps(m))


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)

    def test_landsat_nodata_zero_uncertainty_and_bits(self):
        path,m,header,rows=fixture(self.temp.name,'landsat');job=t.prepare(path,'landsat');batch=[]
        report=t.stream(job,1,lambda b:batch.extend(b))
        self.assertEqual(report['rows'],4);self.assertEqual(report['acquisitions'],2)
        self.assertEqual(batch[0][3][3],0);self.assertIsNone(batch[1][3][2])
        for field,value in [('LST_K','100'),('qa_clear','0'),('x','0'),('LST_C','NaN'),('ST_B10_dn','-1')]:
            r={k:str(v) for k,v in rows[0].items()};r[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):t.parse_row(r,job)

    def test_swath_duplicates_centres_empty_granule_and_row_time(self):
        path,m,header,rows=fixture(self.temp.name,'sentinel3');job=t.prepare(path,'sentinel3')
        report=t.stream(job,1)
        self.assertEqual(report['rows'],4);self.assertEqual(report['acquisitions'],3)
        self.assertEqual(report['counters'][m['acquisitions'][-1]['item_id']],{})
        # Identical coordinates in distinct swath cells are intentionally preserved.
        rows[1]['col']=0;save(path,m,header,rows)
        with self.assertRaisesRegex(ValueError,'duplicate'):t.stream(t.prepare(path,'sentinel3'),1)

    def test_counter_checksum_mutation_and_conflicting_flags(self):
        path,m,header,rows=fixture(self.temp.name,'sentinel3')
        checksum=Path(self.temp.name)/'impronte_sha256.txt'
        checksum.write_text(t.digest(path)+'  '+path.name+'\n')
        self.assertIsNotNone(t.prepare(path,'sentinel3')['published_checksum'])
        checksum.write_text('0'*64+'  '+path.name+'\n')
        with self.assertRaisesRegex(ValueError,'checksum mismatch'):t.prepare(path,'sentinel3')
        checksum.unlink();job=t.prepare(path,'sentinel3')
        with path.open('a') as f:f.write('\n')
        with self.assertRaisesRegex(ValueError,'changed since'):t.stream(job,1)
        rows[0]['flag_cosmetic']=0;save(path,m,header,rows)
        with self.assertRaisesRegex(ValueError,'bit mismatch'):t.stream(t.prepare(path,'sentinel3'),1)
        rows[0]['flag_cosmetic']=1;m['acquisitions'][0]['rows_with_lst']=2;save(path,m,header,rows)
        with self.assertRaisesRegex(ValueError,'counter mismatch'):t.stream(t.prepare(path,'sentinel3'),1)


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'),'set UHAI_TEST_DB=1 for rollback-only DB tests')
class DatabaseTests(unittest.TestCase):
    def test_multi_acquisition_atomic_replay_flags_swath_and_regression(self):
        import psycopg
        with psycopg.connect(host=os.getenv('PGHOST','127.0.0.1'),port=os.getenv('PGPORT',os.getenv('UHAI_DB_PORT','5432')),
            dbname=os.getenv('PGDATABASE','uhai'),user=os.getenv('PGUSER','uhai'),
            password=os.getenv('PGPASSWORD',os.getenv('UHAI_DB_PASSWORD','uhai_dev_only')),autocommit=True) as conn:
            with conn.transaction():
                with tempfile.TemporaryDirectory() as tmp:
                    provider='TEST_THERMAL_'+uuid.uuid4().hex
                    for kind in ['landsat','sentinel3']:
                        path,m,header,rows=fixture(tmp,kind);job=t.prepare(path,kind);collection=provider+'/'+kind
                        report=t.import_job(conn,job,provider,collection,1)
                        self.assertEqual(report['rows'],4)
                        self.assertEqual(t.import_job(conn,job,provider,collection,3)['status'],'skipped')
                        extracts=report['extraction_ids'];table='landsat_observation' if kind=='landsat' else 'sentinel3_observation'
                        self.assertEqual(conn.execute('SELECT count(*) FROM uhai.'+table+' WHERE fk_satellite_extraction=ANY(%s)',(extracts,)).fetchone()[0],4)
                        self.assertEqual(conn.execute('SELECT count(*) FROM uhai.'+table+'_accepted WHERE fk_satellite_extraction=ANY(%s)',(extracts,)).fetchone()[0],0)
                        if kind=='sentinel3':
                            self.assertEqual(len(extracts),3)
                            self.assertEqual(conn.execute('SELECT count(*) FROM uhai.sentinel3_observation WHERE fk_satellite_extraction=ANY(%s) AND flag_unfilled',(extracts,)).fetchone()[0],2)
                            self.assertEqual(conn.execute('SELECT count(*) FROM uhai.sentinel3_observation WHERE fk_satellite_extraction=ANY(%s) AND flag_cosmetic',(extracts,)).fetchone()[0],2)
                        before=conn.execute('SELECT count(*) FROM uhai.satellite_extraction').fetchone()[0]
                        # Failure after rows have been COPYed must undo every extraction.
                        job['sha256']='0'*64
                        with self.assertRaisesRegex(ValueError,'changed since'):
                            t.import_job(conn,job,provider+'BAD',collection,1)
                        self.assertEqual(conn.execute('SELECT count(*) FROM uhai.satellite_extraction').fetchone()[0],before)
                raise psycopg.Rollback()


if __name__=='__main__':unittest.main()
