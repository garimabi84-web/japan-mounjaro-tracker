"""Independent clinic website/identity audit. Never writes price or catalog fields."""
import argparse
import csv
import gzip
import ipaddress
import json
import re
import socket
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit, urljoin, urlunsplit

import requests
from bs4 import BeautifulSoup
from catalog_policy import active_rows, REGISTRY, hostname
from discover import potential_official_site, fetch_rss, fetch_bing_html, UA, now
from national_sources import parse_registry_zip, newest_government_source, clean_url

ROOT=Path(__file__).resolve().parent
BLOCKED={'px.a8.net','a8.net','jobby-time.com','sushijaro.net','sushijaro.app'}
SUFFIX=re.compile(r'は\s*1\s*本\s*[\d,]+\s*円.*\Z')
LEGAL=re.compile(r'^(?:医療法人(?:社団|財団)?|一般社団法人|一般財団法人|社会医療法人)\s*\S+\s+')

def plain(s):
    return unicodedata.normalize('NFKC',str(s or '')).strip()

def key(s):
    return re.sub(r'[\W_]+','',plain(s).lower())

def names(s):
    raw=SUFFIX.sub('',plain(s))
    return {key(x) for x in (raw,LEGAL.sub('',raw)) if len(key(x))>=4}

def site(u):
    u=clean_url(u)
    h=hostname(u)
    return u if u and potential_official_site(u) and not any(h==d or h.endswith('.'+d) for d in BLOCKED) else ''

def home(u):
    p=urlsplit(u)
    # Shared personal hosting uses a path as its site root.
    path=p.path.split('/')
    root='/'+path[1]+'/' if len(path)>1 and path[1].startswith('~') else '/'
    return urlunsplit((p.scheme,p.netloc,root,'',''))

def public_host(u):
    h=urlsplit(u).hostname
    if not h:
        return False
    try:
        ips={a[4][0] for a in socket.getaddrinfo(h,443,type=socket.SOCK_STREAM)}
        return bool(ips) and all(ipaddress.ip_address(x).is_global for x in ips)
    except (OSError,ValueError):
        return False

def fetch(session,u):
    for _ in range(5):
        if not site(u) or not public_host(u):
            raise ValueError('non-official or non-public URL')
        with session.get(u,timeout=(6,12),allow_redirects=False,stream=True) as r:
            if r.is_redirect:
                u=urljoin(u,r.headers['Location'])
                continue
            r.raise_for_status()
            data=bytearray()
            for chunk in r.iter_content(65536):
                data.extend(chunk)
                if len(data)>2500000:
                    raise ValueError('response too large')
            if data.startswith(b'%PDF-'):
                raise ValueError('PDF is a price document, not an identity page')
            soup=BeautifulSoup(bytes(data),'html.parser')
            if re.search(r'access denied|just a moment|verify you are human',soup.title.get_text() if soup.title else '',re.I):
                raise ValueError('access challenge')
            return u,soup
    raise ValueError('redirect limit')

def registry_index(records):
    by_id={r['id']:r for r in records if r.get('id')}
    by_name=defaultdict(list)
    for r in records:
        for n in names(r.get('name')):
            by_name[n].append(r)
    return by_id,by_name

def registry_matches(row,index):
    by_id,by_name=index
    if row.get('mhlw_id') in by_id:
        prior=by_id[row['mhlw_id']]
        a,b=key(row.get('address')),key(prior.get('address'))
        if names(row['name']) & names(prior['name']) or (min(len(a),len(b))>=10 and (a in b or b in a)):
            return [prior]
    matches={r['id']:r for n in names(row['name']) for r in by_name.get(n,[])}
    city=plain(row.get('city'))
    if city and city!='미확인':
        local={i:r for i,r in matches.items() if r.get('prefecture')==city}
        if local:
            matches=local
    address=key(row.get('address'))
    if address:
        local={i:r for i,r in matches.items() if key(r.get('address')) and (key(r['address']) in address or address in key(r['address']))}
        if local:
            matches=local
    return list(matches.values())

def identity(row,gov,soup,final):
    """Strong brand + location/registry evidence; not mere article mentions."""
    brand=[n.get('content','') for n in soup.select('meta[property="og:site_name"]')]
    for n in soup.select('header, [role=banner], h1, title'):
        brand.append(n.get_text(' ',strip=True)[:450])
        brand.extend(i.get('alt','') for i in n.select('img[alt]'))
    keys=names(row['name']) | (names(gov['name']) if gov else set())
    brand_match=any(k in key(b) for k in keys for b in brand)
    text=key(soup.get_text(' ',strip=True))
    address=key((gov or {}).get('address') or row.get('address'))
    address_match=bool(len(address)>=10 and address in text)
    registered_url=(gov or {}).get('url','')
    same_registered=bool(registered_url and hostname(final)==hostname(registered_url))
    if same_registered and home(registered_url)!=home(final):
        same_registered=False
    if address_match and (brand_match or same_registered):
        return 'confirmed','registered address matches page; brand or registered website matches'
    if same_registered and brand_match:
        return 'confirmed','government-listed website and clinic branding match'
    if brand_match:
        return 'site_found_identity_pending','clinic branding matches; independent location/registry evidence still needed'
    if same_registered:
        return 'registry_site_identity_pending','government-listed website reached; clinic identity needs additional evidence'
    return 'identity_mismatch','clinic branding/address not established on page'

def search_sites(session,row,gov):
    label=(gov or {}).get('name') or SUFFIX.sub('',plain(row['name']))
    pref=(gov or {}).get('prefecture') or row.get('city','')
    queries=[f'"{label}" 公式 ホームページ',f'{LEGAL.sub("",label)} {pref if pref!="미확인" else ""} 医院 公式']
    found=[]
    for q in dict.fromkeys(queries):
        try:
            hits=list(fetch_rss(session,q,'bing'))
            if not hits:
                hits=list(fetch_bing_html(session,q))
            for title,u,desc in hits:
                if site(u) and any(n in key(title+' '+desc) for n in names(label)):
                    found.append(u)
        except Exception:
            continue
    return list(dict.fromkeys(found))[:5]

def audit(row,index,full_registry):
    result={'id':row['id'],'name':row['name'],'checked_at':now(),'attempts':[]}
    matches=registry_matches(row,index)
    gov=matches[0] if len(matches)==1 else None
    result['registry_matches']=len(matches)
    result['registry_status']=('website_listed' if gov.get('url') else 'website_not_listed') if gov else ('ambiguous' if matches else 'not_matched')
    if not full_registry and not gov:
        result['registry_status']='incomplete_registry_not_matched'
    if gov:
        result['registry']=gov
    historical=row.get('website_collection',{}).get('url')
    sources=[(gov or {}).get('url'),REGISTRY.get(row['id'],{}).get('website'),row.get('official_url_hint'),historical,row.get('url')]
    candidates=[]
    for u in sources:
        u=site(u)
        if u:
            candidates.extend([home(u),u])
    best=None
    priority={'confirmed':4,'site_found_identity_pending':3,'registry_site_identity_pending':2,'identity_mismatch':1}
    with requests.Session() as session:
        session.headers.update({'User-Agent':UA,'Accept-Language':'ja,en;q=0.7'})
        seen=set()
        def check(urls):
            nonlocal best
            for u in urls:
                if u in seen:
                    continue
                seen.add(u)
                try:
                    final,soup=fetch(session,u)
                    status,reason=identity(row,gov,soup,final)
                    item={'url':u,'final_url':final,'status':status,'reason':reason}
                    if not best or priority[status]>priority[best['status']]:
                        best=item
                    result['attempts'].append(item)
                    if status=='confirmed':
                        return True
                except Exception as exc:
                    result['attempts'].append({'url':u,'status':'access_failed','reason':str(exc)[:180]})
            return False
        if not check(candidates[:8]):
            check(search_sites(session,row,gov))
    if best:
        result.update(status=best['status'],candidate_url=best['final_url'],reason=best['reason'])
    elif result['attempts']:
        result.update(status='access_failed',reason='candidate website could not be accessed')
    else:
        result.update(status='website_not_found',reason='no website found; absence not proven')
    return result

def load_registry():
    state=json.loads((ROOT/'national_source_state.json').read_text())
    with requests.Session() as session:
        session.headers.update({'User-Agent':UA})
        try:
            url=newest_government_source(session,state)
            if not url or urlsplit(url).hostname!='www.mhlw.go.jp':
                raise ValueError('government source URL unavailable')
            response=session.get(url,timeout=(12,70))
            response.raise_for_status()
            records=parse_registry_zip(response.content,include_missing_urls=True)
            if len(records)<2000:
                raise ValueError('incomplete government data')
            return records,True,url
        except Exception as exc:
            print('Full registry unavailable:',str(exc)[:180],flush=True)
    return json.loads(gzip.decompress((ROOT/'national_registry.json.gz').read_bytes())),False,'cached website-bearing records'

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--all',action='store_true')
    ap.add_argument('--limit',type=int)
    args=ap.parse_args()
    cat=json.loads((ROOT/'catalog.json').read_text())
    rows=active_rows(cat)
    if not args.all:
        rows=[r for r in rows if r.get('website_collection',{}).get('status')=='unresolved' or r.get('identity_conflict') or not r.get('identity_verified')]
    if args.limit is not None:
        rows=rows[:args.limit]
    records,full,source=load_registry()
    index=registry_index(records)
    print('URL audit:',len(rows),'rows; registry:',len(records),'full:',full,flush=True)
    results=[]
    with ThreadPoolExecutor(max_workers=10) as pool:
        for i,result in enumerate(pool.map(lambda r:audit(r,index,full),rows),1):
            results.append(result)
            if i%25==0:
                print(i,len(rows),dict(Counter(r['status'] for r in results)),flush=True)
    report={'checked_at':now(),'registry_source':source,'full_registry':full,'registry_count':len(records),
            'total':len(results),'statuses':dict(Counter(r['status'] for r in results)),'results':results}
    (ROOT/'official_url_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    with (ROOT/'official_url_audit.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['id','name','status','registry_status','candidate_url','reason','checked_at']
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(results)
    print(report['statuses'],flush=True)

if __name__=='__main__':
    main()
