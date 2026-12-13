"""Replay only the official pages behind existing conflicts; retain unrelated observations."""
from collections import defaultdict,Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import requests
from tracker_scan import (ROOT,CATALOG,now,save,fetch_page,official_host,UA,read_prices,
                          store_prices,combine_tariffs)
from registry_price_scope import registry_key,route,has_audit
from official_navigation import safe_link


def consolidate(cat,at):
    groups=defaultdict(list)
    for r in cat['clinics']:
        if registry_key(r):groups[registry_key(r)].append(r)
    removed={}
    for group in groups.values():
        if len(group)!=2 or not any(has_audit(r) for r in group):continue
        keep,other=sorted(group,key=lambda r:r.get('discovery')=='auto')
        if keep.get('discovery')!='national' or other.get('discovery')!='auto':continue
        if route(keep)!=route(other) or not keep.get('price_conflicts'):continue
        if any(r.get('events') or r.get('promotions') or any(r.get('prices',{}).values()) for r in group):continue
        if any(keep.get(k)!=other.get(k) for k in ('foreign','online','ship','fees','status','booking_type',
               'prescribing_state','price_source_verified_url','verified_source_host')):continue
        def signature(r):
            return {d:sorted((e['source_url'],e['quote'],e['equivalent_12']) for e in c['sources'])
                    for d,c in r['price_conflicts'].items()}
        if signature(keep)!=signature(other):continue
        cat.setdefault('retired_duplicate_leads',{})[other['id']]=dict(row=other,retired_at=at,
            reason='same_registry_and_identical_offers',retained_ids=[keep['id']])
        removed[other['id']]=keep['id']
    cat['clinics']=[r for r in cat['clinics'] if r['id'] not in removed]
    return removed


def refresh(row,at):
    root=row.get('verified_source_host')
    wc=row['website_collection']
    urls={e['source_url'] for c in row['price_conflicts'].values() for e in c['sources']}
    urls.update(e['source_url'] for e in row.get('price_evidence',{}).values())
    result=dict(id=row['id'],urls=sorted(urls),before=list(row['price_conflicts']),status='pending')
    pages=[]
    parsed=[]
    with requests.Session() as session:
        session.headers.update({'User-Agent':UA,'Accept-Language':'ja,ko;q=0.8'})
        for url in sorted(urls):
            if not root or row.get('identity_conflict') or safe_link(wc['url'],url)!=url:
                return dict(result,status='identity_review')
            for attempt in range(2):
                try:
                    page=fetch_page(session,url,root)
                    if page[0]!=url:raise ValueError('source moved')
                    item=read_prices(page[1],url,at,row.get('mode',''))
                    if not item[0] and not item[2].get('conflicts'):raise ValueError('source not reproduced')
                    break
                except (requests.RequestException,ValueError) as exc:
                    if attempt:return dict(result,status='retry',error=str(exc)[:140],failed_url=url)
            pages.append(page)
            parsed.append(item)
    trial=deepcopy(row)
    p,e,c,b,ce=combine_tariffs(pages,parsed,at)
    store_prices(trial,p,e,c,b,wc['url'],at,ce)
    excluded=all(diag.get('reason')=='external_clinic_comparison' for _,_,diag in parsed)
    previous=set(row['price_conflicts'])|set(row.get('price_evidence',{}))
    missing=previous-set(trial['price_evidence'])-set(trial['price_conflicts'])
    if missing and not excluded:return dict(result,status='incomplete',missing=sorted(missing))
    if excluded:
        trial.update(price_review_code='external_clinic_comparison',price_review_reason='타 기관 비교 글 제외')
    checks={url:dict(url=url,doses=sorted(p),reason=diag.get('reason',''),conflicts=diag.get('conflicts',[]))
            for (url,_,_),(p,_,diag) in zip(pages,parsed)}
    wc=trial['website_collection']
    wc.update(checked_at=at,price_review_code=trial['price_review_code'],pages_checked=len(pages),
              page_diagnostics=[checks.get(item.get('url'),item) for item in wc.get('page_diagnostics',[])])
    row.update(trial)
    return dict(result,status='checked',after=list(row['price_conflicts']),verified_doses=list(row['price_evidence']))


def main():
    cat=json.loads(CATALOG.read_text())
    at=now()
    removed=consolidate(cat,at)
    batch=[r for r in cat['clinics'] if r.get('price_conflicts')]
    with ThreadPoolExecutor(6) as pool:
        results=list(pool.map(lambda row:refresh(row,at),batch))
    audit=dict(phase='conflict_review',ran_at=at,archived_aliases=removed,results=results,
               summary=Counter(r['status'] for r in results))
    save(CATALOG,cat)
    save(ROOT/'phase3_price_audit.json',audit)
    print(audit['summary'],flush=True)
