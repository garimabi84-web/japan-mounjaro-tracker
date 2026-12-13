"""Generate a small web edition from the validated offline snapshot.
Full records are retained; only the web transport is split into assets.
"""
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
# Only fields used by table, filters, price integrity and CSV export.
SUMMARY = set("""
id name region regions city notes address channel discovery official_domain official_url_hint common_guide_url shared_price_scope
website_claims search_aliases candidate_quality status identity_conflict identity_verified
mhlw_identity_matched website_name_matched x_discovered x_discovery_sources
last_checked_prices candidate_review_reason prescribing_state prescription_notice foreign online ship
price_review_pending limited_supply_prices events promotions prices price_integrity price_verified
official_price_audit_status price_evidence price_conflicts price_effective_from
management_tier purchase_limit_pens updated url review_state layout_category layout_screening server_revision basis fees
""".split())

def packed(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')

def make(dest):
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    assets = dest / 'assets'
    if assets.exists():
        shutil.rmtree(assets)
    assets.mkdir()
    html = (ROOT/'index.html').read_text(encoding='utf-8')
    def seed(key):
        pattern = r'(<script id="'+re.escape(key)+r'" type="application/json">)(.*?)(</script>)'
        m = re.search(pattern,html,re.S)
        assert m, key
        return json.loads(m[2]),pattern
    def replace_seed(pattern,data):
        nonlocal html
        html,n = re.subn(pattern,lambda m:m[1]+packed(data)+m[3],html,count=1,flags=re.S)
        assert n == 1
    def asset(prefix, data):
        payload=packed(data).encode('utf-8')
        name=prefix+'-'+sha256(payload).hexdigest()+'.json'
        (assets/name).write_bytes(payload)
        return 'assets/'+name
    catalog, cp = seed('seed')
    changes, chp = seed('changes-seed')
    finds, fp = seed('discovery-seed')
    latest=changes.get('latest') or {}
    grouped=latest.get('by_clinic')
    if not isinstance(grouped,dict):
        grouped={}
        for item in latest.get('items',[]):
            if item.get('clinic_id'):
                grouped.setdefault(item['clinic_id'],[]).append(item)
    ids=latest.get('clinic_ids')
    if not isinstance(ids,list):
        ids=list(grouped)
    version=sha256(packed([catalog,changes]).encode()).hexdigest()
    today=datetime.now(timezone(timedelta(hours=9))).date()
    summaries=[]; notices={}
    for row in catalog['clinics']:
        info={k:v for k,v in row.items() if k in SUMMARY}
        # Keep the comparison logic's exact inputs, including quote/unit evidence.
        info['detail_asset']=asset('clinic',{'clinic':row,'changes':grouped.get(row['id'],[])})
        summaries.append(info)
        recent=[]
        for n in row.get('notices',[]):
            try:
                day=date.fromisoformat(str(n.get('date',''))[:10])
            except ValueError:
                continue
            if day <= today:
                recent.append(n)
        if recent:
            notices[row['id']]=recent
    summary=asset('summary',{'version':version,'clinics':summaries})
    notice=asset('notices',{'version':version,'notices':notices})
    full=asset('backup',{'version':version,'clinics':catalog['clinics']})
    replace_seed(cp,{'retired_clinic_ids':catalog.get('retired_clinic_ids',[]),'remote':{'version':version,'summary':summary,'notices':notice,'full':full}})
    replace_seed(chp,{'latest':{'at':latest.get('at'),'clinic_ids':ids} if latest else None})
    # The UI only shows the last 20 discoveries. Keep the actual aggregate counts.
    finds['archive']=finds.get('archive',[])[-20:]
    finds['hits_this_run']=[]
    replace_seed(fp,finds)
    # The monitor panel uses only the first 12 changed/error sources, not page diagnostics.
    pattern=r'window\.__PRICE_WATCH__\s*=\s*(\{.*?\});?\s*</script>'
    m=re.search(pattern,html,re.S)
    if m:
        monitor=json.loads(m[1])
        changed=[r for r in monitor.get('sources',[]) if r.get('status') in ('changed','error')]
        reduced={'ran_at':monitor.get('ran_at'),'changed_count':len(changed),
                 'sources':[{k:r.get(k) for k in ('name','url','status')} for r in changed[:12]]}
        html=html[:m.start(1)]+packed(reduced)+html[m.end(1):]
    (dest/'index.html').write_text(html,encoding='utf-8')
    # Check no clinic or price evidence was lost, and every detail asset is readable.
    assert len(summaries)==len(catalog['clinics'])==len({r['id'] for r in summaries})
    for row,mini in zip(catalog['clinics'],summaries):
        assert all(mini[k]==v for k,v in row.items() if k in SUMMARY)
        assert json.loads((dest/mini['detail_asset']).read_text())['clinic']==row
    initial=(dest/'index.html').stat().st_size+(dest/summary).stat().st_size
    assert initial < (ROOT/'index.html').stat().st_size
    print('Web initial bytes (HTML + summary):',initial,'offline bytes:',(ROOT/'index.html').stat().st_size)
    print('Web HTML:',(dest/'index.html').stat().st_size,'summary:',(dest/summary).stat().st_size,'notices:',(dest/notice).stat().st_size)
    return dest

if __name__=='__main__':
    make(sys.argv[1] if len(sys.argv)>1 else ROOT/'_site')
