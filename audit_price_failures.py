"""Read-only audit of unresolved phase three pages; never edits catalog prices."""
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
import requests
from tracker_scan import ROOT, CATALOG, UA, now, save, fetch_page, official_host, website
from price_failure_diagnostics import diagnose_layout

def jobs(audit,cat):
    rows={r['id']:r for r in cat['clinics']}
    result={}
    for r in audit['results']:
        if r.get('verified_doses'):continue
        for i in r['clinic_ids']:
            row=rows.get(i)
            if not row or row.get('identity_conflict'):continue
            root=row.get('verified_source_host') or official_host(website(row))
            if not root:continue
            for p in r.get('page_diagnostics',[]):
                url=p.get('url','')
                if p.get('reason')!='price_evidence_unresolved' and not p.get('conflicts'):continue
                if urlsplit(url).scheme!='https' or official_host(url)!=root:continue
                result.setdefault((root,url),set()).add(i)
    return result

def inspect(item):
    (root,url),ids=item
    result=dict(url=url,clinic_ids=sorted(ids))
    try:
        with requests.Session() as s:
            s.headers.update({'User-Agent':UA})
            _,_,soup=fetch_page(s,url,root)
        for hidden in soup.select('script,style,template,noscript,nav,footer,[hidden],[aria-hidden=true],del,s'):
            hidden.decompose()
        result['codes']=diagnose_layout(soup)
    except (requests.RequestException,ValueError) as exc:
        result.update(codes=['access_error'],error=str(exc)[:160])
    return result

def main():
    audit=json.loads((ROOT/'phase3_price_audit.json').read_text())
    cat=json.loads(CATALOG.read_text())
    tasks=jobs(audit,cat)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(inspect,sorted(tasks.items())))
    by_code={}
    for result in results:
        for code in result['codes']:
            by_code.setdefault(code,set()).update(result['clinic_ids'])
    save(ROOT/'price_failure_diagnostics.json',dict(ran_at=now(),pages=len(results),
        clinics=len({i for r in results for i in r['clinic_ids']}),
        page_codes=dict(Counter(c for r in results for c in r['codes'])),
        clinic_codes={c:len(ids) for c,ids in sorted(by_code.items())},results=results))
    print({c:len(ids) for c,ids in sorted(by_code.items())},flush=True)

if __name__=='__main__':main()
