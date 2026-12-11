"""Recheck insufficiently explored negatives and archive only supported exclusions."""
import json
from collections import Counter
from copy import deepcopy
from tracker_scan import CATALOG, ROOT, now, run, save
from price_integrity import DOSES, published_price
from product_evidence_policy import ARCHIVE, eligible, negative_observation, quarantine_products

def main():
    at=now()
    cat=json.loads(CATALOG.read_text())
    rows=cat['clinics']
    before=deepcopy(rows)
    ids={r['id'] for r in rows if negative_observation(r)}
    pending=[r for r in rows if r['id'] in ids and not eligible(r)]
    baseline={(r['id'],d):p for r in rows for d in DOSES if (p:=published_price(r,d)) is not None}
    results=run(rows,pending,at)
    if Counter(r['id'] for r in pending)!=Counter(i for r in results for i in r['clinic_ids']):
        raise RuntimeError('Product evidence recheck coverage mismatch')
    touched={r['id'] for r in pending}
    if [r for r in before if r['id'] not in touched]!=[r for r in rows if r['id'] not in touched]:
        raise RuntimeError('Untargeted rows changed')
    count=quarantine_products(cat,at)
    remaining={r['id'] for r in cat['clinics']}
    after={(r['id'],d):p for r in cat['clinics'] for d in DOSES if (p:=published_price(r,d)) is not None}
    if any(after.get(k)!=v for k,v in baseline.items()):
        raise RuntimeError('Existing published price regression')
    report=dict(ran_at=at,negative_candidates=len(ids),rechecked=len(pending),archived=count,
        historical=sum(x.get('retired_at')==at and x.get('reason')=='historical_price_observation' for x in cat.get(ARCHIVE,{}).values()),
        pending=len(ids & remaining),active_before=len(before),active_after=len(cat['clinics']),
        existing_prices_preserved=True,archived_ids=sorted(ids-remaining))
    monitor=ROOT/'monitor.js'
    old=json.loads(monitor.read_text().strip().removeprefix('window.__PRICE_WATCH__ = ').removesuffix(';'))
    entries=[x for x in old.get('sources',[]) if not touched.intersection(x.get('clinic_ids',[])) and remaining.intersection(x.get('clinic_ids',[]))]
    for result in results:
        result.pop('hash',None)
        if remaining.intersection(result['clinic_ids']):entries.append(result)
    monitor.write_text('window.__PRICE_WATCH__ = '+json.dumps(dict(ran_at=at,sources=entries,summary=Counter(x['status'] for x in entries)),ensure_ascii=False)+';\n')
    save(CATALOG,cat)
    save(ROOT/'product_evidence_audit.json',report)
    print(report,flush=True)

if __name__=='__main__':main()
