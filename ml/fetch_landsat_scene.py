"""Download the selected 7 August 2026 Landsat L2SP scene from public storage."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import urlopen, urlretrieve


def fetch(output):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    query = {'collections':'landsat-c2-l2', 'bbox':'11.5,43.2,12.2,43.8',
             'datetime':'2026-08-07T00:00:00Z/2026-08-07T23:59:59Z', 'limit':100}
    url = 'https://planetarycomputer.microsoft.com/api/stac/v1/search?' + urlencode(query)
    with urlopen(url, timeout=45) as response:
        data = json.load(response)
    (output/'catalog-search.json').write_text(json.dumps({'request_url':url,'response':data},indent=2))
    scene = next(f for f in data['features'] if f['id']=='LC08_L2SP_192030_20260807_02_T1')
    receipts = []
    for role in ['lwir11','qa_pixel','qa_radsat','qa','mtl.txt']:
        href = scene['assets'][role]['href']
        if not href.startswith('https://'):
            raise ValueError('Expected public HTTPS asset')
        path = output / Path(urlparse(href).path).name
        if path.exists():
            raise FileExistsError(f'Refusing to overwrite {path}; use a new output directory')
        sign = 'https://planetarycomputer.microsoft.com/api/sas/v1/sign?' + urlencode({'href':href})
        with urlopen(sign, timeout=45) as response:
            signed = json.load(response)['href']
        temp = path.with_suffix(path.suffix+'.part')
        urlretrieve(signed, temp)
        temp.rename(path)
        h = hashlib.sha256()
        with path.open('rb') as stream:
            for chunk in iter(lambda:stream.read(1024*1024),b''):
                h.update(chunk)
        receipts.append({'role':role,'path':str(path),'source':href,'sha256':h.hexdigest(),
                         'bytes':path.stat().st_size})
        print(f'{role}: {path.stat().st_size} bytes', flush=True)
    (output/'download-receipt.json').write_text(json.dumps({'scene':scene['id'],'assets':receipts},indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True)
    fetch(parser.parse_args().output)
