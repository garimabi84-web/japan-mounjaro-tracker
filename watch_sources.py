#!/usr/bin/env python3
"""Alert-only clinic source-page change scanner.

Changed curated official sources are revalidated in the same scan; ambiguous prices
remain pending and are not published as verified.
"""
from __future__ import annotations
import copy
import hashlib
import json
import re
import sys
import datetime as dt
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
import requests
from bs4 import BeautifulSoup
from curated_refresh import curated, refresh
from clinic_notices import inspect_page
from notice_corrections import apply_notice_corrections
from remaining_price_sources import PLAN_LIST

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / 'catalog.json'
STATE = ROOT / 'watch_state.json'
DISPLAY = ROOT / 'monitor.js'
UA = 'MounjaroPriceTracker-SourceChangeChecker/1.0 (personal-research; contact: repo-owner)'


def normalize(url: str) -> str:
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip('/') or '/', parts.query, ''))


def relevant_text(html: str) -> str:
    soup = BeautifulSoup(html, 'html.parser')
    for tag in soup(['script', 'style', 'nav', 'footer', 'header', 'noscript', 'svg']):
        tag.decompose()
    text = ' '.join(soup.stripped_strings)
    text = re.sub(r'\s+', ' ', text)
    # Keep context of every price/dosage keyword to reduce noise from large pages.
    ranges = []
    for m in re.finditer(r'(?:マンジャロ|Mounjaro|mounjaro|2[.]5\s*mg|7[.]5\s*mg|10\s*mg|15\s*mg|円|¥|￥)', text, re.I):
        ranges.append((max(m.start()-50, 0), min(m.end()+115, len(text))))
    if not ranges:
        return text[:20000]
    merged = []
    for l, r in ranges:
        if merged and l <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], r))
        else:
            merged.append((l, r))
    return ' '.join(text[l:r] for l, r in merged)[:45000]


def run() -> None:
    cat = apply_notice_corrections(json.loads(CATALOG.read_text(encoding='utf-8')))
    for c in cat['clinics']:
        if c.get('id') in PLAN_LIST:
            c['url']=PLAN_LIST[c['id']]
    old = json.loads(STATE.read_text(encoding='utf-8')) if STATE.exists() else {}
    seen = set()
    sources = []
    only = set(sys.argv[sys.argv.index('--only')+1].split(',')) if '--only' in sys.argv else None
    prior_sources = []
    if '--pending' in sys.argv:
        only={c['id'] for c in cat['clinics'] if curated(c) and (c.get('price_review_pending') or c.get('partial_price_verification') or c.get('purchase_limit_pens') or not any(isinstance(v,(int,float)) and v>0 for v in c.get('prices',{}).values()))}
        if DISPLAY.exists():
            prev=json.loads(DISPLAY.read_text(encoding='utf-8').strip().removeprefix('window.__PRICE_WATCH__ = ').removesuffix(';'))
            urls={normalize(x['url']) for x in prev.get('sources',[]) if x.get('price_refresh') in ('pending','partial') or x.get('status')=='error'}
            only.update(c['id'] for c in cat['clinics'] if normalize(c.get('url','')) in urls)
    if only is not None and DISPLAY.exists():
        prior_sources = json.loads(DISPLAY.read_text(encoding='utf-8').strip().removeprefix('window.__PRICE_WATCH__ = ').removesuffix(';')).get('sources', [])
    hashes = old.get('hashes', {})
    pending = {} if '--ack' in sys.argv else old.get('pending', {})
    now = dt.datetime.now(dt.timezone.utc).astimezone(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec='seconds')
    session = requests.Session()
    session.headers.update({'User-Agent': UA, 'Accept-Language': 'ja,ko;q=0.8,en;q=0.7'})
    for clinic in cat['clinics']:
        if only is not None and clinic.get('id') not in only and not ( '--shared' in sys.argv and sum(x.get('status')!='candidate' and normalize(x.get('url',''))==normalize(clinic.get('url','')) for x in cat['clinics'])>1):
            continue
        if clinic.get('status') == 'candidate':
            continue  # candidate URL may be an SNS post; no official price page yet
        url = clinic.get('url', '')
        if not url.startswith('https://'):
            continue
        key = normalize(url)
        if key in seen:
            continue
        seen.add(key)
        members=[x for x in cat['clinics'] if x.get('status')!='candidate' and normalize(x.get('url',''))==key]
        names=[x['name'] for x in members]
        entry={'name':' / '.join(names),'url':url,'status':None,'clinic_ids':[x['id'] for x in members]}
        try:
            rsp = session.get(url, timeout=(5, 11), allow_redirects=True)
            rsp.raise_for_status()
            if rsp.encoding is None or rsp.encoding.lower()=='iso-8859-1':
                rsp.encoding=rsp.apparent_encoding
            text = relevant_text(rsp.text)
            for related_clinic in cat['clinics']:
                if normalize(related_clinic.get('url',''))==key:
                    inspect_page(related_clinic,rsp.content,rsp.url,now)
            if len(text) < 50:
                raise ValueError('price-page content too short')
            new_hash = hashlib.sha256(text.encode('utf-8')).hexdigest()
            prior = hashes.get(key)
            hashes[key] = new_hash
            entry['status'] = 'new' if not prior else ('changed' if prior != new_hash else 'unchanged')
            if entry['status'] == 'changed':
                pending[key] = pending.get(key, {'since': now, 'name': entry['name']})
            elif key in pending:
                entry['review_pending_since'] = pending[key]['since']
            related=[c for c in members if curated(c)]
            if related and (entry['status'] in ('new','changed') or only is not None or key in pending or any(c.get('price_review_pending') or c.get('partial_price_verification') or c.get('purchase_limit_pens') for c in related)):
                verified=[]
                entry['clinic_results']={}
                for c in related:
                    # One record's parser error cannot invalidate its siblings.
                    trial=copy.deepcopy(c)
                    try:
                        ok=refresh(trial,rsp.text,rsp.url,now,shared=len(members)>1)
                        c.clear()
                        c.update(trial)
                    except Exception as exc:
                        ok=False
                        c['price_review_attempted_at']=now
                        c['price_review_reason']='가격 파서 오류: '+str(exc)[:120]
                        c['price_review_code']='parser_error'
                        c['price_review_pending']=True
                        c['source_refresh_status']='pending'
                    verified.append(ok)
                    entry['clinic_results'][c['id']]={'status':'verified' if ok else 'pending','reason':c.get('price_review_reason','')}
                if all(verified):
                    pending.pop(key,None)
                    entry['status']='changed' if prior!=new_hash else 'unchanged'
                    entry.pop('review_pending_since',None)
                    entry['price_refresh']='verified'
                else:
                    pending[key]=pending.get(key,{'since':now,'name':entry['name']})
                    entry['status']='changed' if prior!=new_hash else 'unchanged'
                    entry['review_pending_since']=pending[key]['since']
                    entry['price_refresh']='partial' if any(verified) else 'pending'
                    entry['reasons']=[c.get('price_review_reason','') for c in related if c.get('price_review_pending')]
            entry['checked_at']=now
            entry['text_sample'] = text[:250] if entry['status'] == 'changed' else ''
        except Exception as exc:
            entry['status'] = 'error'
            entry['checked_at']=now
            entry['error'] = str(exc)[:120]
            for c in cat['clinics']:
                if normalize(c.get('url',''))==key and curated(c):
                    c['price_review_attempted_at']=now
                    c['price_review_reason']='공식 페이지 접근 실패: '+str(exc)[:120]
                    c['price_review_code']='access_failed'
                    c['price_review_pending']=True
        sources.append(entry)
        print(f"{entry['status']:9} {entry['name'][:24]} {url}")
    if only is not None:
        sources=[x for x in prior_sources if normalize(x.get('url','')) not in seen]+sources
    CATALOG.write_text(json.dumps(cat,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    STATE.write_text(json.dumps({'ran_at': now, 'hashes': hashes, 'pending': pending}, ensure_ascii=False, indent=2), encoding='utf-8')
    payload = {'ran_at': now, 'sources': sources, 'summary': {
        s: sum(x['status'] == s for x in sources) for s in ['new', 'changed', 'unchanged', 'error']}}
    DISPLAY.write_text('window.__PRICE_WATCH__ = '+json.dumps(payload, ensure_ascii=False, separators=(',', ':'))+';\n', encoding='utf-8')
    print('Result:', json.dumps(payload['summary'], ensure_ascii=False))


if __name__ == '__main__':
    run()
