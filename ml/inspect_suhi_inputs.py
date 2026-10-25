"""Read-only inspection of configured raster grids and rural selection."""
import argparse
import json
from pathlib import Path
import numpy as np
import rasterio as rio
from suhi_ml import load_config, digest


def inspect(config):
    records = {}
    arrays = {}
    for role, asset in config['assets'].items():
        path = asset.get('path')
        if role == 'mtl' or not path or not Path(path).is_file():
            continue
        with rio.open(path) as src:
            record = {'path':path, 'sha256':digest(path), 'crs':str(src.crs),
                      'width':src.width, 'height':src.height, 'transform':list(src.transform),
                      'nodata':src.nodata,'dtype':src.dtypes[0]}
            if role in ['worldcover','distance_to_builtup','dtm','rural_mask']:
                data = src.read(1, masked=True)
                arrays[role] = data
                record.update(valid=int(data.count()),minimum=float(data.min()),maximum=float(data.max()))
                if role == 'rural_mask':
                    record['selected_pixels']=int((data.filled(0)==1).sum())
            records[role]=record
    selected = arrays['rural_mask'].filled(0)==1
    keys = ['worldcover','distance_to_builtup','dtm','rural_mask']
    aligned = all((records[k]['crs'],records[k]['transform'],records[k]['width'],records[k]['height']) ==
                  (records['worldcover']['crs'],records['worldcover']['transform'],records['worldcover']['width'],records['worldcover']['height']) for k in keys)
    result = {'rasters':records,'territorial_grids_aligned':aligned}
    if aligned:
        result['rural_selection']={'pixels':int(selected.sum()),
          'worldcover_classes':np.unique(arrays['worldcover'][selected].compressed()).tolist(),
          'minimum_distance':float(arrays['distance_to_builtup'][selected].min()),
          'elevation_minimum':float(arrays['dtm'][selected].min()),
          'elevation_maximum':float(arrays['dtm'][selected].max())}
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config')
    parser.add_argument('--output',required=True)
    args = parser.parse_args()
    target = Path(args.output)
    with target.open('x') as stream:
        json.dump(inspect(load_config(args.config)),stream,indent=2,allow_nan=False)
