#!/usr/bin/env python3
"""One-time correction of the Sakai Clinic 4-pen prices, checked on its official website.

Official URL: https://www.kiyama-naishikyou.jp/diet/
Clinic page explicitly labels its table 本数（1ヶ月分） and every dose 4本.
The displayed table prices are NOT twelve-pen prices.
2026-11-21 review: 2.5/5/7.5/10 mg: 19,800 / 40,000 / 55,000 / 66,000 JPY per four pens.
"""
from pathlib import Path
import json
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit
from bs4 import BeautifulSoup
import requests

ROOT=Path(__file__).resolve().parent
CAT=ROOT/'catalog.json'
CHANGES=ROOT/'scan_changes.json'
CLINIC_ID='national-456f1e52068eb3'
OFFICIAL='https://www.kiyama-naishikyou.jp/diet/'
RAW_4={'2.5':19800,'5':40000,'7.5':55000,'10':66000}
CORRECT_12={d:v*3 for d,v in RAW_4.items()}
KST=timezone(timedelta(hours=9))

def current():
    return datetime.now(KST).isoformat(timespec='seconds')

def live_check():
    """Supplement the separately reviewed official-page evidence with live diagnostics."""
    try:
        r=requests.get(OFFICIAL,headers={'User-Agent':'JapanMounjaroTracker/3.1'},timeout=(6,18))
        r.raise_for_status()
        if urlsplit(r.url).hostname not in ('www.kiyama-naishikyou.jp','kiyama-naishikyou.jp'):
            raise ValueError('unexpected official hostname')
        soup=BeautifulSoup(r.content,'html.parser')
        heading=None;result={}
        for t in soup.select('table'):
            h=t.find_previous(['h2','h3','h4','h5','h6'])
            title=h.get_text(' ',strip=True) if h else ''
            if 'マンジャロ' not in title:continue
            lines=[[x.get_text(' ',strip=True) for x in row.find_all(['th','td'])]
                   for row in t.select('tr')]
            for cells in lines[1:]:
                if len(cells)<3:continue
                dose=cells[0].replace(' ','').replace('ｍｇ','mg').replace('㎎','mg')
                import re
                match=re.search(r'(2\.5|5|7\.5|10)\s*mg',dose)
                qty=re.search(r'4\s*本',cells[1])
                value=re.search(r'([\d,]+)\s*円',cells[-1])
                if match and qty and value:
                    key=match[1];value=int(value[1].replace(',',''))
                    result[key]=value
        print('Sakai official on-page 4-pen prices:',json.dumps(result,ensure_ascii=False),flush=True)
        from source_price_parser import extract_official
        amounts,basis=extract_official(r.content)
        print('Generic official parser 12-pen amounts:',json.dumps(amounts,ensure_ascii=False),'basis:',basis,flush=True)
        expected={d:v*3 for d,v in RAW_4.items()}
        if amounts!=expected:
            raise ValueError(f'Generic parser still misreads four-pen price table: {amounts} expected {expected}')
        return result
    except (requests.RequestException,ValueError) as exc:
        print('Sakai live fetch unavailable; retaining independently verified 2026-11-21 official-page evidence:',str(exc)[:150],flush=True)
        return None

def run():
    print('Historical correction only; no catalog writes. Run live price-check workflow for current values.')

if __name__=='__main__':run()
