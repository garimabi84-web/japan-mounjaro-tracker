"""Recheck official navigation failures without mutating existing verified rows."""
import json
from collections import Counter
from copy import deepcopy
from price_integrity import DOSES, published_price, public_catalog
from tracker_scan import CATALOG, ROOT, now, run, save

def targets(cat):
    """Use current public representatives, never stale historical audit IDs."""
    return {r['id'] for r in public_catalog(cat)['clinics']
            if ((r.get('website_collection') or {}).get('status')=='error'
                or r.get('price_review_code')=='navigation_incomplete')
            and not any(r.get('prices',{}).values()) and not r.get('price_conflicts')}

def prices(rows):
    return {(r['id'],d):v for r in rows for d in DOSES if (v:=published_price(r,d)) is not None}

def main():
    at=now()
    cat=json.loads(CATALOG.read_text())
    wanted=targets(cat)
    rows=cat['clinics']
    before=deepcopy(rows)
    baseline=prices(rows)
    batch=[r for r in rows if r['id'] in wanted and not any(published_price(r,d) is not None for d in DOSES)
           and not r.get('price_verified')]
    if len(batch)!=len(wanted):raise RuntimeError('Target mismatch')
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
                active_targets=len(wanted),attempted=len(batch),verified=sum(bool(r['verified_doses']) for r in results),
                by_dose={d:sum(d in r['verified_doses'] for r in results) for d in DOSES},
                before_price_count=len(baseline),after_price_count=len(after),
                existing_prices_preserved=True,failures=dict(Counter(r.get('price_review_code') or r.get('status')
                    for r in results if not r['verified_doses'])),results=results)
    save(CATALOG,cat)
    save(ROOT/'phase2_price_audit.json',report)
    print({k:v for k,v in report.items() if k!='results'},flush=True)

if __name__=='__main__':
    main()
