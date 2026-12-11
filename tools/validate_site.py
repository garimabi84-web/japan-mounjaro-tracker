"""Validate an offline build or deployed HTML against its input catalog."""
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from bs4 import BeautifulSoup

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from price_integrity import DOSES, published_price, public_catalog
from catalog_policy import active_rows

def main():
    html=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'index.html'
    soup=BeautifulSoup(html.read_bytes(),'html.parser')
    records=json.loads(soup.select_one('script#seed').string)['clinics']
    source=public_catalog(json.loads((ROOT/'catalog.json').read_text()))['clinics']
    assert len(records)==len(source)==len({c['id'] for c in records})
    with (ROOT/'catalog.csv').open(encoding='utf-8-sig',newline='') as f:
        exports=list(csv.DictReader(f))
    assert len(exports)==len(records)
    for raw,row,export in zip(source,records,exports):
        assert raw['id']==row['id']==export['병원 ID']
        assert row['server_revision'] and raw['status']==row['status']
        for d in DOSES:
            amount=published_price(raw,d)
            assert amount==row['prices'].get(d), (row['id'],d)
            assert export[f'{d}mg 12펜 기본가(엔)']==('' if amount is None else str(amount))
    for key in ('dose','tbody','scanstart','editform','importinput','visitor','shipping'):
        assert soup.find(id=key),key
    js='\n'.join(s.get_text() for s in soup.select('script:not([src])') if s.get('type')!='application/json')
    with tempfile.TemporaryDirectory() as temp:
        path=Path(temp)/'tracker.js'; path.write_text(js)
        subprocess.run(['node','--check',str(path)],check=True)
    print(f'{len(records)} unique clinics, {len(records)*len(DOSES)} HTML/CSV dose checks; JS syntax valid')
if __name__=='__main__':
    main()
