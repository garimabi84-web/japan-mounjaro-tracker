"""Single writer for website observations, independent from X and identity discovery."""
import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

from discover import CATALOG, ROOT, UA, now, potential_official_site
from enrich_official import capture_website_claims, official_host, official_link, set_identity
from observations import project_conditions, replace_web_facts, website_facts
from price_integrity import DOSES, trusted
from website_prices import read_prices

REGISTRY=json.loads((ROOT/'data/source_registry.json').read_text(encoding='utf-8'))
FOLLOW=re.compile(r'mounjaro|マンジャロ|마운자로|medical.?diet|料金|price|가격표|診療案内|重要なお知らせ',re.I)
SNAPSHOT_FIELDS=('prices','price_evidence','price_conflicts','basis','price_variants','limited_supply_prices',
                 'purchase_limit_pens','price_effective_from','price_total_inclusive','price_source_verified_url')

def save(path, value):
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tmp.replace(path)

def website(row):
    registered=REGISTRY.get(row['id'],{}).get('website')
    if registered:
        return registered
    hint=row.get('official_url_hint')
    if hint and potential_official_site(hint):
        prior=row.get('price_source_verified_url') or row.get('url','')
        if row.get('identity_verified') and official_host(prior)==official_host(hint):
            return prior
        return hint
    return ''

def queue(rows, candidate_limit=None, verified_limit=None):
    """Default to every catalog row; explicit limits are diagnostic only."""
    key=lambda r:(r.get('website_attempted_at',''), r.get('official_checked_at',''),r['id'])
    if candidate_limit is None and verified_limit is None:
        return sorted(rows,key=key)
    verified, candidates=[],[]
    for row in rows:
        if not row.get('identity_conflict') and website(row) and (
                row['id'] in REGISTRY or row.get('identity_verified') or row['status']!='candidate'):
            verified.append(row)
        else:
            candidates.append(row)
    return sorted(verified,key=key)[:verified_limit]+sorted(candidates,key=key)[:candidate_limit]

def fetch_page(session,url,root):
    r=session.get(url,timeout=(8,15))
    r.raise_for_status()
    if official_host(r.url)!=root or urlsplit(r.url).scheme!='https':
        raise ValueError('official domain mismatch')
    if len(r.content)>5_000_000 or not r.content.strip():
        raise ValueError('empty or oversized response')
    soup=BeautifulSoup(r.content,'html.parser')
    if re.search(r'just a moment|access denied|verify you are human',soup.title.get_text() if soup.title else '',re.I):
        raise ValueError('access challenge')
    return r.url,r.content,soup

def candidate_links(soup,url):
    links=[]
    for a in soup.select('a[href]'):
        u=urljoin(url,a['href']).split('#')[0]
        if (u!=url and u.startswith('https://') and official_host(u)==official_host(url)
            and FOLLOW.search(a.get_text(' ',strip=True)+' '+u) and u not in links):
            links.append(u)
    return sorted(links,key=lambda u:(not bool(re.search('mounjaro|マンジャロ',u,re.I)),len(u)))

def collect(row, at, shared, owners):
    from clinic_notices import inspect_page
    source=website(row)
    row['website_attempted_at']=at
    result={'clinic_ids':[row['id']],'name':row['name'],'url':source,'checked_at':at,'status':'error'}
    if row.get('identity_conflict'):
        result.update(status='unresolved',error='기관 동일성 충돌: 공식 가격 귀속 불가')
        return result
    with requests.Session() as session:
        session.headers.update({'User-Agent':UA,'Accept-Language':'ja,ko;q=0.8'})
        if not source:
            source=official_link(session,row['name'])
            if not source:
                result.update(status='unresolved',error='공식 URL 미확인')
                return result
        root=official_host(source)
        result['url']=source
        try:
            url,html,soup=fetch_page(session,source,root)
        except (requests.RequestException,ValueError) as exc:
            result['error']=str(exc)[:240]
            return result
        registered=row['id'] in REGISTRY
        if not registered:
            if root in owners and row['id'] not in owners[root]:
                result.update(status='unresolved',error='다른 기관에 연결된 도메인')
                return result
            if not set_identity(row,url,soup.get_text(' ',strip=True)):
                capture_website_claims(row,url,html,soup.get_text(' ',strip=True))
                result.update(status='unresolved',error='기관 동일성 미확인')
                return result
        pages=[(url,html,soup)]
        # Discover product and notice pages from the actual clinic's navigation.
        # Always revisit the previously used source, even if its navigation moved.
        links=candidate_links(soup,url)
        remembered=[e['url'] for e in REGISTRY.get(row['id'],{}).get('price_pages',[])]
        remembered+=sorted({e['source_url'] for e in row.get('price_evidence',{}).values()
                            if e.get('source_url') and official_host(e['source_url'])==root})
        links=list(dict.fromkeys(u for u in remembered+links if u!=url))
        prior=row.get('price_source_verified_url','')
        if prior and prior!=url and official_host(prior)==root:
            links=[prior]+[u for u in links if u!=prior]
        errors=[]
        def parse_page(page):
            page_url,body,doc=page
            inspect_page(row,body,page_url,at)
            replace_web_facts(row,page_url,website_facts(doc,page_url,at),at)
            return read_prices(body,page_url,at,row.get('mode',''),shared)
        parsed=[parse_page(pages[0])]
        if not parsed[0][0] or any(u in links for u in remembered) or prior in links or '/products' in urlsplit(url).path or '/collections/' in urlsplit(url).path:
            for link in links[:8]:
                try:
                    page=fetch_page(session,link,official_host(link) if link in remembered else root)
                    parsed.append(parse_page(page))
                    pages.append(page)
                except (requests.RequestException,ValueError) as exc:
                    errors.append({'url':link,'error':str(exc)[:140]})
        result['page_errors']=errors
        project_conditions(row)
        by_dose=defaultdict(dict)
        blocked=set()
        conflicts=defaultdict(set)
        for (p,ev,diag),(page_url,_,doc) in zip(parsed,pages):
            for d,v in p.items():
                by_dose[d][page_url]=dict(ev[d],checked_at=at)
            blocked.update(diag.get('conflicts',[]))
            for d,vs in diag.get('conflict_prices',{}).items():
                conflicts[d].update(vs)
        prices,proof={},{}
        for d,urls in by_dose.items():
            observations=list(urls.values())
            if all(e.get('source_date') for e in observations):
                latest=max(e['source_date'] for e in observations)
                observations=[e for e in observations if e['source_date']==latest]
            largest=max(e['pens'] for e in observations)
            observations=[e for e in observations if e['pens']==largest]
            values={e['equivalent_12'] for e in observations}
            if len(values)==1 and d not in blocked:
                prices[d]=observations[0]['equivalent_12']
                proof[d]=observations[0]
            else:
                conflicts[d].update(values)
        if errors and not prices and not conflicts:
            result['error']='공식 하위 페이지 접근 실패'
            return result
        store_prices(row,prices,proof,conflicts,by_dose,url,at)
        result['status']='checked'
        result['price_refresh']='verified' if row['price_verified'] else 'pending'
        result['hash']=hashlib.sha256('\n'.join(doc.get_text(' ',strip=True) for _,_,doc in pages).encode()).hexdigest()
        return result

def store_prices(row,prices,proof,conflicts,by_dose,url,at):
    before={key:deepcopy(row[key]) for key in SNAPSHOT_FIELDS if key in row}
    prev_date=row.get('official_price_audited_at') or row.get('updated')
    old={d:v for d,v in row.get('prices',{}).items() if isinstance(v,(float,int))}
    row.update(prices={d:prices.get(d) for d in DOSES},price_evidence=proof,price_integrity='strict_v2',
               official_price_audit_status='checked',price_review_pending=False)
    for d in list(proof):
        if not trusted(row,d):
            row['prices'][d]=None
            del proof[d]
    row['price_conflicts']={d:dict(amounts=sorted(vals),minimum=min(vals),source_url=url,
                                   sources=list(by_dose[d].values()),checked_at=at)
                            for d,vals in conflicts.items() if len(vals)>1}
    row.update(price_verified=bool(proof),price_review_pending=not bool(proof),
               price_review_attempted_at=at,official_price_audited_at=at,
               partial_price_verification=bool(set(old)-proof.keys() or row['price_conflicts']),
               price_source_kind='official_website',price_source_verified_url=next(
                   (e['source_url'] for e in proof.values()),url))
    row['price_review_code']='conflict' if row['price_conflicts'] else '' if proof else 'parse_unconfirmed'
    row['price_review_reason']=('복수의 현행 공식 가격 후보' if row['price_conflicts'] else
                                '' if proof else '용량·판매 수량·금액을 원문에서 확인할 수 없음')
    # Legacy commercial terms are preserved with their original observation only.
    for k in ('price_variants','price_total_inclusive','price_effective_from','limited_supply_prices'):
        row.pop(k,None)
    limit=row.get('purchase_limit_pens')
    if limit and 0<limit<12:
        row['limited_supply_prices']={d:dict(pens=e['pens'],amount=e['raw_yen'],source_url=e['source_url'])
                                      for d,e in proof.items() if e['pens']==limit}
    row['basis']='공식 원문 용량별 판매 단위의 12펜 환산' if proof else '공식 가격 재확인 필요'
    changed=(old!={d:row['prices'][d] for d in proof} or
             before.get('price_conflicts',{}).keys()!=row['price_conflicts'].keys() or
             {d:v.get('amounts') for d,v in before.get('price_conflicts',{}).items()}
             !={d:v['amounts'] for d,v in row['price_conflicts'].items()} or
             any(before.get(k) for k in ('price_variants','price_total_inclusive','price_effective_from')) or
             before.get('limited_supply_prices',{})!=row.get('limited_supply_prices',{}) or
             any(before.get('price_evidence',{}).get(d,{}).get('quote')!=e.get('quote') for d,e in proof.items()))
    if changed:
        row.setdefault('price_history',[]).append(dict(observed_at=prev_date,archived_at=at,
                  source_url=before.get('price_source_verified_url') or row.get('url'),fields=before))
        row['last_checked_prices']={**row.get('last_checked_prices',{}),**old}
        row['updated']=at[:10]

def run(rows,batch,at):
    shared=Counter(website(c) for c in rows if website(c))
    owners=defaultdict(set)
    for c in rows:
        if website(c) and (c['id'] in REGISTRY or c.get('identity_verified')):
            owners[official_host(website(c))].add(c['id'])
    def work(row):
        trial=deepcopy(row)
        try:
            report=collect(trial,at,shared[website(row)]>1,owners)
        except Exception as exc:
            # Keep other clinics in the batch runnable and discard partial parser writes.
            trial=deepcopy(row)
            trial['website_attempted_at']=at
            report=dict(clinic_ids=[row['id']],name=row['name'],url=website(row),checked_at=at,
                        status='error',error=f'{type(exc).__name__}: {exc}'[:240])
        trial['website_collection']={k:v for k,v in report.items() if k in ('status','error','url','checked_at','page_errors')}
        row.clear()
        row.update(trial)
        return report
    with ThreadPoolExecutor(max_workers=10) as pool:
        return list(pool.map(work,batch))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--only',nargs='+')
    ap.add_argument('--candidates',type=int,default=None,help='Optional diagnostic cap; default: all candidates')
    ap.add_argument('--verified',type=int,default=None,help='Optional diagnostic cap; default: all verified clinics')
    ap.add_argument('--dry-run',action='store_true')
    args=ap.parse_args()
    cat=json.loads(CATALOG.read_text()); rows=cat['clinics']; at=now()
    batch=([r for r in rows if r['id'] in args.only] if args.only else queue(rows,args.candidates,args.verified))
    if any(v is not None and v<0 for v in (args.candidates,args.verified)):
        ap.error('diagnostic caps must be nonnegative')
    full_scan=not args.only and args.candidates is None and args.verified is None
    if full_scan and (len(batch)!=len(rows) or Counter(c['id'] for c in batch)!=Counter(c['id'] for c in rows)):
        raise RuntimeError('Full catalog queue coverage mismatch')
    print(f'Website price audit: {len(batch)}/{len(rows)} catalog rows',flush=True)
    results=run(rows,batch,at)
    expected=Counter(c['id'] for c in batch)
    completed=Counter(i for r in results for i in r['clinic_ids'])
    if expected!=completed:
        raise RuntimeError('Website price audit result coverage mismatch')
    coverage=dict(full_scan=full_scan,registered=len(rows),attempted=len(results),
                  unattempted=len(rows)-len(results),statuses=dict(Counter(r['status'] for r in results)),
                  verified=sum(r.get('price_refresh')=='verified' for r in results))
    print(json.dumps(coverage,ensure_ascii=False),flush=True)
    if args.dry_run:
        for c,r in zip(batch,results):
            print(c['id'],r['status'],r.get('error',''),list(c.get('price_evidence',{})))
        return
    state_path=ROOT/'watch_state.json'
    state=json.loads(state_path.read_text()); hashes=state.setdefault('hashes',{})
    pending=state.setdefault('pending',{})
    for r in results:
        if r['status']=='checked':
            url=r['url']; old=hashes.get(url); hashes[url]=r.pop('hash')
            r['status']='new' if old is None else 'unchanged' if old==hashes[url] else 'changed'
            if r['price_refresh']=='verified':
                pending.pop(url,None)
            elif r['status']=='changed':
                pending.setdefault(url,dict(since=at,name=r['name']))
    state['ran_at']=at
    save(CATALOG,cat); save(state_path,state)
    save(ROOT/'price_audit.json',dict(ran_at=at,coverage=coverage,results=results))
    display=ROOT/'monitor.js'
    prev=json.loads(display.read_text().strip().removeprefix('window.__PRICE_WATCH__ = ').removesuffix(';'))
    done={c['id'] for c in batch}
    entries=[r for r in prev.get('sources',[]) if not done.intersection(r.get('clinic_ids',[]))]+results
    display.write_text('window.__PRICE_WATCH__ = '+json.dumps(dict(ran_at=at,sources=entries,summary=Counter(r['status'] for r in entries)),ensure_ascii=False)+';\n')

if __name__=='__main__':
    main()
