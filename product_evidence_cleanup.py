"""Recheck missing product or price pages and preserve every reviewed row."""
import json
from collections import Counter
from copy import deepcopy
from tracker_scan import CATALOG, ROOT, now, run, save
from price_integrity import DOSES, published_price
from contact_review import target
from review_schedule import tier

def main():
    at=now()
    cat=json.loads(CATALOG.read_text())
    rows=cat['clinics']
    before=deepcopy(rows)
    pending=[r for r in rows if target(r)]
    ids={r['id'] for r in pending}
    baseline={(r['id'],d):p for r in rows for d in DOSES if (p:=published_price(r,d)) is not None}
    results=run(rows,pending,at)
    if Counter(r['id'] for r in pending)!=Counter(i for r in results for i in r['clinic_ids']):
        raise RuntimeError('Product evidence recheck coverage mismatch')
    touched={r['id'] for r in pending}
    if [r for r in before if r['id'] not in touched]!=[r for r in rows if r['id'] not in touched]:
        raise RuntimeError('Untargeted rows changed')
    groups=Counter(tier(r) for r in pending)
    remaining={r['id'] for r in cat['clinics']}
    after={(r['id'],d):p for r in cat['clinics'] for d in DOSES if (p:=published_price(r,d)) is not None}
    if any(after.get(k)!=v for k,v in baseline.items()):
        raise RuntimeError('Existing published price regression')
    report=dict(ran_at=at,rechecked=len(pending),management=groups,
        statuses=Counter(r['status'] for r in results),existing_prices_preserved=True,
        archived_ids=sorted(r['id'] for r in pending if tier(r)=='archive'),
        reviews=[dict(id=r['id'],tier=tier(r),code=r.get('price_review_code'),
                      channels=len((r.get('contact_review') or {}).get('channels',[]))) for r in pending])
    monitor=ROOT/'monitor.js'
    old=json.loads(monitor.read_text().strip().removeprefix('window.__PRICE_WATCH__ = ').removesuffix(';'))
    entries=[x for x in old.get('sources',[]) if not touched.intersection(x.get('clinic_ids',[])) and remaining.intersection(x.get('clinic_ids',[]))]
    for result in results:
        result.pop('hash',None)
        if remaining.intersection(result['clinic_ids']):entries.append(result)
    monitor.write_text('window.__PRICE_WATCH__ = '+json.dumps(dict(ran_at=at,sources=entries,summary=Counter(x['status'] for x in entries)),ensure_ascii=False)+';\n')
    save(CATALOG,cat)
    save(ROOT/'product_evidence_audit.json',report)
    print('Contact reviews',len(ids),groups,flush=True)

if __name__=='__main__':main()
