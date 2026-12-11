"""Recheck prices only for independently confirmed, previously unresolved rows."""
import csv
import json
from collections import Counter, defaultdict
from catalog_policy import active_rows
from price_integrity import DOSES, published_price
from national_sources import region_for
from tracker_scan import CATALOG, ROOT, now, run, save, audited_registry
from official_url_audit import site

UNRESOLVED={'공식 URL 미확인','기관 동일성 미확인'}

def targets(report, review_rows):
    wanted={r['병원 ID'] for r in review_rows if r['가격 검증 상태'] in UNRESOLVED}
    return {r['id']:r for r in report['results'] if r['id'] in wanted and r['status']=='confirmed'}

def apply_proof(row, proof):
    gov=proof['registry']
    url=proof['candidate_url']
    if not site(url) or not gov.get('id'):
        return False
    # Keep existing registered branch-specific entry URL when it belongs to the
    # confirmed site; the independently audited URL remains the binding evidence.
    row['official_identity_audit']={k:proof[k] for k in ('registry','candidate_url','status','checked_at','reason')}
    row['mhlw_id']=gov['id']
    if not audited_registry(row):
        row.pop('official_identity_audit',None)
        return False
    row.update(official_url_hint=url,identity_conflict=False,identity_verified=True,
               website_name_matched=True,mhlw_identity_matched=True)
    row['address']=gov.get('address') or row.get('address','')
    pref=gov.get('prefecture')
    if pref:
        row['city']=pref
        row['region']=region_for(pref)
    return True

def main():
    report=json.loads((ROOT/'official_url_audit.json').read_text())
    with (ROOT/'price-review.csv').open(encoding='utf-8-sig',newline='') as f:
        selected=targets(report,csv.DictReader(f))
    cat=json.loads(CATALOG.read_text())
    rows=cat['clinics']
    active={r['id']:r for r in active_rows(cat)}
    batch=[]
    skipped=[]
    for rid,proof in selected.items():
        if rid not in active:
            skipped.append({'id':rid,'reason':'not in active catalog'})
            continue
        row=active[rid]
        if any(published_price(row,d) is not None for d in DOSES):
            skipped.append({'id':rid,'reason':'already priced'})
            continue
        if apply_proof(row,proof):
            batch.append(row)
        else:
            skipped.append({'id':rid,'reason':'proof not applicable'})
    at=now()
    print('Selected:',len(selected),'attempted:',len(batch),'skipped:',len(skipped),flush=True)
    if not batch:
        raise RuntimeError('No eligible independently confirmed rows')
    results=run(rows,batch,at)
    if Counter(r['id'] for r in batch)!=Counter(i for r in results for i in r['clinic_ids']):
        raise RuntimeError('Targeted scan coverage mismatch')
    for report,row in zip(results,batch):
        report.pop('hash',None)
        report['verified_doses']=[d for d in DOSES if published_price(row,d) is not None]
    # Preserve last full audit; targeted output records only this operation.
    by_id={r['id']:r for r in batch}
    state_path=ROOT/'watch_state.json'
    state=json.loads(state_path.read_text())
    state['targeted_price_audit_at']=at
    display=ROOT/'monitor.js'
    prev=json.loads(display.read_text().strip().removeprefix('window.__PRICE_WATCH__ = ').removesuffix(';'))
    entries=[r for r in prev.get('sources',[]) if not set(r.get('clinic_ids',[])).intersection(by_id)]
    entries.extend(results)
    same=defaultdict(list)
    for r in rows:
        if r.get('mhlw_id'):
            same[r['mhlw_id']].append(r['id'])
    possible_duplicates=[{'registry_id':k,'clinic_ids':v} for k,v in same.items() if len(v)>1 and set(v).intersection(by_id)]
    save(CATALOG,cat)
    save(state_path,state)
    display.write_text('window.__PRICE_WATCH__ = '+json.dumps(dict(ran_at=at,sources=entries,summary=Counter(r['status'] for r in entries)),ensure_ascii=False)+';\n')
    summary={'selected':len(selected),'attempted':len(batch),'skipped':len(skipped),
             'verified':sum(bool(r['verified_doses']) for r in results),
             'by_dose':{d:sum(d in r['verified_doses'] for r in results) for d in DOSES},
             'statuses':dict(Counter(r['price_review_code'] if r.get('price_review_code') else r['status'] for r in results)),
             'possible_duplicate_groups':len(possible_duplicates)}
    save(ROOT/'confirmed_website_price_audit.json',dict(ran_at=at,summary=summary,skipped=skipped,results=results,possible_duplicates=possible_duplicates))
    print(summary,flush=True)

if __name__=='__main__':
    main()
