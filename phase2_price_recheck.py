"""Recheck official navigation failures without mutating existing verified rows."""
import json
from collections import Counter
from copy import deepcopy
from price_integrity import DOSES, published_price
from tracker_scan import CATALOG, ROOT, now, run, save

NAV_CODES={'navigation_incomplete','product_not_found','price_not_found'}

def targets(original,phase1):
    return {i for report in original['results'] if not report.get('verified_doses')
            and report.get('price_review_code') in NAV_CODES for i in report['clinic_ids']} | {
            i for report in phase1['results'] if not report.get('verified_doses') for i in report['clinic_ids']}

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

def main():
    at=now()
    original=json.loads((ROOT/'confirmed_website_price_audit.json').read_text())
    phase1=json.loads((ROOT/'phase1_price_audit.json').read_text())
    wanted=targets(original,phase1)
    cat=json.loads(CATALOG.read_text())
    rows=cat['clinics']
    before=deepcopy(rows)
    baseline=prices(rows)
    actual=active_targets(wanted,cat)
    batch=[r for r in rows if r['id'] in actual and not any(published_price(r,d) is not None for d in DOSES)
           and not r.get('price_verified')]
    print('Phase two:',len(wanted),'original targets;',len(batch),'unresolved active targets',flush=True)
    results=run(rows,batch,at)
    if Counter(r['id'] for r in batch)!=Counter(i for r in results for i in r['clinic_ids']):
        raise RuntimeError('Phase two coverage mismatch')
    done={r['id'] for r in batch}
    if [r for r in before if r['id'] not in done]!=[r for r in rows if r['id'] not in done]:
        raise RuntimeError('Untargeted row changed')
    after=prices(rows)
    if any(after.get(k)!=v for k,v in baseline.items()):
        raise RuntimeError('Existing published price regression')
    for result,row in zip(results,batch):
        result.pop('hash',None)
        result['verified_doses']=[d for d in DOSES if published_price(row,d) is not None]
    monitor=ROOT/'monitor.js'
    old=json.loads(monitor.read_text().strip().removeprefix('window.__PRICE_WATCH__ = ').removesuffix(';'))
    entries=[r for r in old.get('sources',[]) if not done.intersection(r.get('clinic_ids',[]))]
    entries.extend(results)
    monitor.write_text('window.__PRICE_WATCH__ = '+json.dumps(dict(ran_at=at,sources=entries,summary=Counter(r['status'] for r in entries)),ensure_ascii=False)+';\n')
    report=dict(ran_at=at,phase='official_navigation',original_targets=len(wanted),
                active_targets=len(actual),attempted=len(batch),verified=sum(bool(r['verified_doses']) for r in results),
                by_dose={d:sum(d in r['verified_doses'] for r in results) for d in DOSES},
                before_price_count=len(baseline),after_price_count=len(after),
                existing_prices_preserved=True,failures=dict(Counter(r.get('price_review_code') or r.get('status')
                    for r in results if not r['verified_doses'])),results=results)
    save(CATALOG,cat)
    save(ROOT/'phase2_price_audit.json',report)
    print({k:v for k,v in report.items() if k!='results'},flush=True)

if __name__=='__main__':
    main()
