"""Recheck unresolved price layouts without mutating existing verified rows."""
import json
import os
from collections import Counter
from copy import deepcopy
from price_integrity import DOSES, published_price
from concurrent.futures import ThreadPoolExecutor
import requests
from official_navigation import safe_link
from linked_tariffs import linked_offers
from conditional_tariffs import conditional_offers
from comparable_packs import comparable_offers
import contact_review
from tracker_scan import CATALOG, ROOT, now, run, save, fetch_page, website, official_host, UA

LAYOUT_CODES={'table_format_unconfirmed','conflict','unresolved','price_evidence_unresolved'}

def targets(*reports):
    return {i for audit in reports for report in audit['results']
            if not report.get('verified_doses') and (
                report.get('price_review_code') in LAYOUT_CODES or
                report.get('image_candidates') or
                any(p.get('reason')=='price_evidence_unresolved' or p.get('conflicts')
                    for p in report.get('page_diagnostics',[])))
            for i in report['clinic_ids']}

def active_targets(wanted,cat):
    active={r['id'] for r in cat['clinics']}
    archived=cat.get('retired_duplicate_leads',{})
    pending=list(wanted)
    seen=set()
    retained=set()
    while pending:
        i=pending.pop()
        if i in seen:continue
        seen.add(i)
        if i in active:retained.add(i)
        elif i in archived:pending.extend(archived[i]['retained_ids'])
    return retained

def prices(rows):
    return {(r['id'],d):v for r in rows for d in DOSES if (v:=published_price(r,d)) is not None}

def current_layout_targets(rows, active_only=False):
    return {r['id'] for r in rows if r.get('price_review_code')=='table_format_unconfirmed'
            and (not active_only or r.get('status')=='active')
            and not r.get('price_conflicts') and not r.get('price_verified')}

def candidate_sources(row):
    """Reuse already checked official URLs only. The probe cannot publish a price."""
    source=website(row)
    if not source or row.get('identity_conflict'):
        return []
    links=[]
    for diag in row.get('website_collection',{}).get('page_diagnostics',[]):
        if diag.get('reason') in ('product_not_found','price_not_found'):
            continue
        link=safe_link(source,diag.get('url'))
        if link and link not in links:
            links.append(link)
    return links


def probe(row, at=None):
    at=at or now()
    links=candidate_sources(row)
    failed=0
    with requests.Session() as session:
        session.headers.update({'User-Agent':UA,'Accept-Language':'ja,ko;q=0.8'})
        for i,link in enumerate(links,1):
            try:
                try:
                    url,_,doc=fetch_page(session,link,official_host(link))
                except requests.Timeout:
                    url,_,doc=fetch_page(session,link,official_host(link))
                for node in doc.select('script,style,template,noscript,[hidden],[aria-hidden=true],del,s'):
                    node.decompose()
                if (next(comparable_offers(doc,url,at),None) or next(conditional_offers(doc,url,at),None)
                        or next(linked_offers(doc,url),None)):
                    return dict(id=row['id'],attempted=i,failed=failed,match=True,url=url)
            except (requests.RequestException,ValueError):
                failed+=1
    return dict(id=row['id'],attempted=len(links),failed=failed,match=False)


def missing_probe(row):
    """Inspect every previously unpriced official product page, including alternate languages."""
    from dynamic_tariffs import eligible, inspect_rates
    source=website(row)
    links=dict.fromkeys(u for p in row.get('website_collection',{}).get('page_diagnostics',[])
                        if p.get('reason')=='price_not_found' and (u:=safe_link(source,p.get('url'))))
    checks=[]
    with requests.Session() as session:
        session.headers.update({'User-Agent':UA,'Accept-Language':'ja,ko;q=0.8'})
        for link in links:
            check=dict(url=link)
            checks.append(check)
            try:
                try:
                    url,html,doc=fetch_page(session,link,official_host(link))
                except requests.Timeout:
                    url,html,doc=fetch_page(session,link,official_host(link))
                if not eligible(doc):
                    check['status']='no_supported_selector'
                    continue
                evidence=inspect_rates(html,url,doc,check)
                check['status']='match' if evidence else 'unconfirmed'
            except (requests.RequestException,ValueError) as exc:
                check.update(status='error',error=str(exc)[:140])
    matches=[c['url'] for c in checks if c['status']=='match']
    return dict(id=row['id'],attempted=len(checks),failed=sum(c['status']=='error' for c in checks),
                match=bool(matches),url=next(iter(matches),None),checks=checks)


def review_targets(cat):
    from price_integrity import public_catalog
    return {r['id'] for r in public_catalog(cat)['clinics']
            if r.get('price_review_code') in ('conflict','image_price_candidate')
            and not any(r.get('prices',{}).values())}


def review_contacts(row,source,at):
    wc=row['website_collection']
    base=wc['url']
    root=official_host(base)
    pages=[]
    errors=[]
    urls=list(dict.fromkeys([base,source]))
    with requests.Session() as session:
        session.headers.update({'User-Agent':UA,'Accept-Language':'ja,ko;q=0.8'})
        def visit(link):
            try:
                try:
                    page=fetch_page(session,link,root)
                except requests.Timeout:
                    page=fetch_page(session,link,root)
                for tag in page[2].select('script,style,template,noscript,[hidden],[aria-hidden=true],del,s'):
                    tag.decompose()
                pages.append(page)
            except (requests.RequestException,ValueError) as exc:
                errors.append(dict(url=link,error=str(exc)[:140]))
        for link in urls:
            visit(link)
        for link in contact_review.additional(pages,root):
            if link not in urls:visit(link)
    row['contact_review']=contact_review.inspect_screened(pages,at,base,wc['checked_at'],errors)
    result=contact_review.decision(row,False)
    if not result:raise RuntimeError('Stale contact review')
    return dict(id=row['id'],tier=result[0],pages=len(pages),errors=len(errors))


def main():
    at=now()
    cat=json.loads(CATALOG.read_text())
    rows=cat['clinics']
    probes=[]
    contact_sources={}
    scope=os.getenv('PRICE_REVIEW_SCOPE','layouts')
    # Automatic releases advance through the reviewed layout groups.
    # Manual layout checks still cover all unresolved rows.
    if 'PRICE_REVIEW_SCOPE' not in os.environ and os.getenv('GITHUB_EVENT_NAME')=='push':
        last=ROOT/'phase3_price_audit.json'
        if last.exists():
            previous=json.loads(last.read_text()).get('phase')
            if previous=='conflict_review':
                from notice_recheck import main as review_notices
                return review_notices()
            if previous=='tariff_history':
                from conflict_recheck import main as review_conflicts
                return review_conflicts()
            scope={'price_layouts':'packs','reviewed_packs':'terms','conditional_tariffs':'screened','screened_layouts':'remaining','remaining_layouts':'history'}.get(previous,'layouts')
    retired=set()
    approved={}
    if scope=='history':
        from catalog_policy import quarantine
        from tariff_review import probe_history
        original={r['id'] for r in rows}
        quarantine(cat,at,priced_only=True)
        rows=cat['clinics']
        retired=original-{r['id'] for r in rows}
        probes=probe_history(rows,at)
        wanted={p['id'] for p in probes if p['match']}
        approved={(p['id'],d):v for p in probes if p['match'] for d,v in p['expected'].items()}
    elif scope=='dynamic':
        from price_integrity import public_catalog
        missing=[r for r in public_catalog(cat)['clinics'] if r.get('price_review_code')=='price_not_found'
                 and not any(r.get('prices',{}).values()) and not r.get('price_verified')]
        with ThreadPoolExecutor(max_workers=8) as pool:
            probes=list(pool.map(missing_probe,missing))
        wanted={p['id'] for p in probes if p['match']}
        print('Screened',len(probes),'unpriced clinics, matched',len(wanted),flush=True)
    elif scope in ('layouts','packs','terms','screened','remaining'):
        from price_integrity import public_catalog
        public=public_catalog(cat)['clinics']
        backlog=current_layout_targets(public)
        # Revisit extracted but unpublished packs first.
        pending=[r for r in public if r['id'] in backlog]
        if scope in ('screened','remaining'):
            from layout_review import load_reviews, matching_review, SCREENING
            records=load_reviews(ROOT/'data/layout_screening.csv',SCREENING)
            eligible={r['id']:item for r in pending if (item:=matching_review(r,records))}
            if scope=='remaining':
                pending=[r for r in pending if eligible.get(r['id'],{}).get('category')==SCREENING[2]]
            else:
                contact_sources={i:x['source_url'] for i,x in eligible.items() if x['category']==SCREENING[3]}
                pending=[r for r in pending if eligible.get(r['id'],{}).get('category') in SCREENING[:2]]
        if scope in ('packs','terms'):
            category='조건·변경가 확인' if scope=='terms' else '판매가·수량 후보'
            from layout_review import load_reviews, matching_review
            observations=load_reviews(ROOT/'data/layout_observations.csv')
            priority=[r for r in pending if (item:=matching_review(r,observations))
                     and item['category']==category]
            if priority or os.getenv('PRICE_REVIEW_SCOPE')==scope:
                pending=priority
            else:
                scope='layouts'
        pending.sort(key=lambda r:not any(p.get('doses') for p in r.get('website_collection',{}).get('page_diagnostics',[])))
        with ThreadPoolExecutor(max_workers=8) as pool:
            probes=list(pool.map(lambda row:probe(row,at),pending))
        wanted={p['id'] for p in probes if p['match']}
        if scope=='remaining':
            contact_sources={p['id']:eligible[p['id']]['source_url'] for p in probes
                             if not p['match'] and p['attempted']>p['failed']}
        print('Screened',len(probes),'layouts, matched',len(wanted),flush=True)
    else:
        wanted=review_targets(cat)
    before=deepcopy(rows)
    baseline=prices(rows)
    actual=active_targets(wanted,cat)
    batch=[r for r in rows if r['id'] in actual and not any(published_price(r,d) is not None for d in DOSES)
           and not r.get('price_verified')]
    if scope=='history':batch=[r for r in rows if r['id'] in wanted]
    if {r['id'] for r in batch}!=wanted:raise RuntimeError('Review target mismatch')
    print('Phase three:',len(wanted),'original targets;',len(batch),'unresolved active targets',flush=True)
    results=run(rows,batch,at,review_urls={p['id']:p['url'] for p in probes if p['match']})
    if Counter(r['id'] for r in batch)!=Counter(i for r in results for i in r['clinic_ids']):
        raise RuntimeError('Phase three coverage mismatch')
    done={r['id'] for r in batch}
    if [r for r in before if r['id'] not in done]!=[r for r in rows if r['id'] not in done]:
        raise RuntimeError('Untargeted row changed')
    contacts=[]
    if contact_sources:
        review_batch=[r for r in rows if r['id'] in contact_sources]
        if len(review_batch)!=len(contact_sources) or done.intersection(contact_sources):
            raise RuntimeError('Contact target mismatch')
        with ThreadPoolExecutor(max_workers=8) as pool:
            contacts=list(pool.map(lambda r:review_contacts(r,contact_sources[r['id']],at),review_batch))
    after=prices(rows)
    if any(after.get(k)!=v for k,v in approved.items()):
        raise RuntimeError('Second scan disagrees with the selected duration')
    if any(after.get(k)!=approved.get(k,v) for k,v in baseline.items()):
        raise RuntimeError('Existing published price regression')
    by_id={r['id']:r for r in batch}
    for result in results:
        result.pop('hash',None)
        result['verified_doses']=[d for d in DOSES if any(published_price(by_id[i],d) is not None for i in result['clinic_ids'])]
    monitor=ROOT/'monitor.js'
    old=json.loads(monitor.read_text().strip().removeprefix('window.__PRICE_WATCH__ = ').removesuffix(';'))
    entries=[r for r in old.get('sources',[]) if not (done|retired).intersection(r.get('clinic_ids',[]))]
    entries.extend(results)
    monitor.write_text('window.__PRICE_WATCH__ = '+json.dumps(dict(ran_at=at,sources=entries,summary=Counter(r['status'] for r in entries)),ensure_ascii=False)+';\n')
    recovered=sorted({i for i,d in after.keys()-baseline.keys()})
    report=dict(ran_at=at,phase={'dynamic':'dynamic_tariffs','packs':'reviewed_packs','terms':'conditional_tariffs','screened':'screened_layouts','remaining':'remaining_layouts','history':'tariff_history'}.get(scope,'price_layouts'),original_targets=len(probes) or len(wanted),probes=probes,
                recovered_clinic_ids=recovered,added_dose_count=len(after.keys()-baseline.keys()),
                active_targets=len(actual),attempted=len(batch),verified=sum(bool(r['verified_doses']) for r in results),
                by_dose={d:sum(d in r['verified_doses'] for r in results) for d in DOSES},
                before_price_count=len(baseline),after_price_count=len(after),
                existing_prices_preserved=all(after.get(k)==v for k,v in baseline.items()),failures=dict(Counter(r.get('price_review_code') or r.get('status')
                    for r in results if not r['verified_doses'])),results=results)
    if scope=='history':
        report.update(archived_aliases=sorted(retired),corrected_prices=sum(after[k]!=v for k,v in baseline.items()))
    if contacts:report['contact_reviews']=contacts
    save(CATALOG,cat)
    save(ROOT/'phase3_price_audit.json',report)
    print({k:v for k,v in report.items() if k not in ('results','probes')},flush=True)

if __name__=='__main__':
    main()
