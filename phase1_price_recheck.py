"""Phase one: clean corroborated aliases and recheck prior route failures."""
import json
from collections import Counter
from catalog_policy import quarantine
from price_integrity import DOSES, published_price
from tracker_scan import CATALOG, ROOT, now, run, save

def phase_targets(report):
    return {i for r in report['results'] if not r.get('verified_doses')
            and any('진료 경로별' in d.get('reason','') for d in r.get('page_diagnostics',[]))
            for i in r['clinic_ids']}

def main():
    at=now()
    previous=json.loads((ROOT/'confirmed_website_price_audit.json').read_text())
    wanted=phase_targets(previous)
    cat=json.loads(CATALOG.read_text())
    original_count=len(cat['clinics'])
    before_archive=set(cat.get('retired_duplicate_leads',{}))
    quarantine(cat,at)
    archived=cat.get('retired_duplicate_leads',{})
    new_archives={i:archived[i]['retained_ids'] for i in set(archived)-before_archive}
    rows=cat['clinics']
    active={r['id']:r for r in rows}
    # Follow archive mappings without rechecking already verified prices.
    actual=set()
    for i in wanted:
        seen=set()
        pending=[i]
        while pending:
            j=pending.pop()
            if j in seen:continue
            seen.add(j)
            if j in active:actual.add(j)
            elif j in archived:pending.extend(archived[j]['retained_ids'])
    batch=[r for r in rows if r['id'] in actual and not any(published_price(r,d) is not None for d in DOSES)]
    print('Phase one: original targets',len(wanted),'retained targets',len(actual),'recheck',len(batch),'archived aliases',len(new_archives),flush=True)
    results=run(rows,batch,at)
    if Counter(r['id'] for r in batch)!=Counter(i for r in results for i in r['clinic_ids']):
        raise RuntimeError('Phase one coverage mismatch')
    for result,row in zip(results,batch):
        result.pop('hash',None)
        result['verified_doses']=[d for d in DOSES if published_price(row,d) is not None]
    done={r['id'] for r in batch}
    monitor=ROOT/'monitor.js'
    old=json.loads(monitor.read_text().strip().removeprefix('window.__PRICE_WATCH__ = ').removesuffix(';'))
    entries=[r for r in old.get('sources',[]) if set(r.get('clinic_ids',[])).intersection(active) and not done.intersection(r.get('clinic_ids',[]))]
    entries.extend(results)
    monitor.write_text('window.__PRICE_WATCH__ = '+json.dumps(dict(ran_at=at,sources=entries,summary=Counter(r['status'] for r in entries)),ensure_ascii=False)+';\n')
    save(CATALOG,cat)
    report=dict(ran_at=at,phase='registry_and_price_scope',original_targets=len(wanted),
                active_targets=len(actual),attempted=len(batch),raw_before=original_count,
                raw_after=len(rows),archived_aliases=new_archives,
                verified=sum(bool(r['verified_doses']) for r in results),
                by_dose={d:sum(d in r['verified_doses'] for r in results) for d in DOSES},
                already_verified=len(actual)-len(batch),results=results)
    save(ROOT/'phase1_price_audit.json',report)
    print({k:v for k,v in report.items() if k not in ('results','archived_aliases')},flush=True)

if __name__=='__main__':
    main()
