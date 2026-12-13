"""Single writer for website observations, independent from X and identity discovery."""
import argparse
import hashlib
from functools import lru_cache
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup

from discover import CATALOG, ROOT, UA, now, potential_official_site
from enrich_official import branded_identity, official_host, official_link, set_identity
from observations import project_conditions, replace_web_facts, website_facts
from price_integrity import DOSES, trusted
from price_failure_diagnostics import diagnose_layout
from website_prices import read_prices
from price_assets import pdf_html, image_links, read_image
from registry_price_scope import scoped_entries
from review_schedule import tier, due, finish_review
import contact_review
from tariff_review import previous_tariffs, changes as tariff_changes
from link_priority import link_scores, order_key
from official_navigation import safe_link, search_links, sitemap_links, rank

MAX_NAV_PAGES=24
MAX_EXTRA_PAGES=36
MAX_EXTRA_DEPTH=4

REGISTRY=json.loads((ROOT/'data/source_registry.json').read_text(encoding='utf-8'))
SNAPSHOT_FIELDS=('prices','price_evidence','price_conflicts','basis','price_variants','limited_supply_prices',
                 'purchase_limit_pens','price_effective_from','price_total_inclusive','price_source_verified_url')

def save(path, value):
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tmp.replace(path)

def audited_registry(row):
    proof=row.get('official_identity_audit') or {}
    gov=proof.get('registry') or {}
    if (proof.get('status')=='confirmed' and gov.get('id') and
        gov.get('id')==row.get('mhlw_id') and proof.get('candidate_url') and
        official_host(proof['candidate_url'])==official_host(gov.get('url',''))):
        return gov
    return None

def website(row):
    if audited_registry(row):
        audit=row['official_identity_audit']
        gov=audit['registry']
        # Preserve a registered branch-specific path rather than replacing it
        # with the common brand homepage.
        return gov['url'] if urlsplit(gov['url']).path.rstrip('/') and not gov['url'].lower().endswith('.pdf') else audit['candidate_url']
    registered=REGISTRY.get(row['id'],{}).get('website')
    if registered:
        return registered
    fresh=(row.get('review_trigger') or {}).get('url')
    if fresh and potential_official_site(fresh):return fresh
    hint=row.get('official_url_hint')
    if hint and potential_official_site(hint):
        prior=row.get('price_source_verified_url') or row.get('url','')
        if row.get('identity_verified') and official_host(prior)==official_host(hint):
            return prior
        return hint
    return ''

def queue(rows, candidate_limit=None, verified_limit=None, at=None):
    """Use the same due set for daily and manual discovery runs."""
    at=at or now()
    rows=[r for r in rows if due(r,at)]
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
    body=pdf_html(r.content) if r.content.startswith(b'%PDF-') else r.content
    soup=BeautifulSoup(body,'html.parser')
    if re.search(r'just a moment|access denied|verify you are human',soup.title.get_text() if soup.title else '',re.I):
        raise ValueError('access challenge')
    return r.url,body,soup

def homepage(url):
    p=urlsplit(url)
    return urlunsplit(('https',p.netloc,'/','',''))

def fetch_entry(session,source,root):
    try:
        return fetch_page(session,source,root)
    except (requests.RequestException,ValueError) as exc:
        if isinstance(exc,requests.exceptions.SSLError) or 'NameResolutionError' in str(exc):
            # Try the equivalent HTTPS hostname. Keep normal certificate checks enabled.
            p=urlsplit(source)
            if safe_link(source,source) and p.hostname and not p.port:
                alias=root if p.hostname.startswith('www.') else 'www.'+root
                try:
                    return fetch_page(session,p._replace(netloc=alias).geturl(),root)
                except (requests.RequestException,ValueError):
                    pass
        home=homepage(source)
        if home==source:raise
        return fetch_page(session,home,root)


@lru_cache(maxsize=1)
def audited_sites():
    path=ROOT/'official_url_audit.json'
    if not path.exists():return {}
    return {r['id']:r for r in json.loads(path.read_text())['results']}


def relocated_site(session,row,source,owners):
    """An audit candidate is a lead only. Require fresh branding and registered street address."""
    from official_url_audit import site, key, plain
    record=audited_sites().get(row['id'],{})
    gov=record.get('registry') or {}
    dest=site(record.get('candidate_url') or '')
    if (not dest or not row.get('mhlw_identity_matched') or not gov.get('id')
            or gov['id']!=row.get('mhlw_id') or official_host(gov.get('url'))!=official_host(source)
            or official_host(dest)==official_host(source) or official_host(dest) in owners
            or not safe_link(dest,dest) or not gov.get('address')):
        return None
    try:
        page=fetch_page(session,dest,official_host(dest))
    except (ValueError,requests.RequestException):
        return None
    if not branded_identity(row,page[1]):return None
    def street(value):
        text=re.sub(r'\s+','',plain(value))
        return re.sub(r'(?<=\d)(?:丁目|番地?|[‐‑−ー–—-])(?=\d)','-',text)
    address=street(gov['address'])
    lot=re.match(r'^(.+?\d+(?:-\d+){1,3})(?![0-9-])',address)
    if not lot or len(key(lot[1]))<8:return None
    if not re.search(re.escape(lot[1])+r'(?![0-9-])',street(page[2].get_text(' ',strip=True))):
        return None
    return page

def price_diagnosis(parsed, pages, truncated=False):
    reasons=[d.get('reason','') for _,_,d in parsed]
    if any(d.get('conflicts') for _,_,d in parsed):return 'conflict','복수의 공식 가격 후보'
    rejected=sorted({d for p,_,_ in parsed for d in p},key=float)
    if rejected:
        return 'table_format_unconfirmed','가격 추출 후 원문·수량·환산 검증 실패 · '+', '.join(rejected)+'mg'
    if 'price_evidence_unresolved' in reasons:
        labels={'ambiguous_amount':'한 행에 금액이 여러 개이거나 금액 형식 불명확',
                'ambiguous_quantity':'펜 수량 누락 또는 기간과 수량 불일치',
                'explicit_pack_unparsed':'수량 표기와 금액 연결 확인 필요',
                'missing_or_ambiguous_pack':'판매 수량 누락 또는 복수 단위',
                'mixed_product_fragment':'여러 약품이 함께 표기됨',
                'historical_or_conditional_fragment':'과거·조건부 가격 포함',
                'fee_context':'진찰료·배송비 구분 필요',
                'product_dose_amount_not_locally_linked':'약명·용량·금액 분산 표기'}
        hints={k for (_,_,diag),(_,_,doc) in zip(parsed,pages)
               if diag.get('reason')=='price_evidence_unresolved' for k in diagnose_layout(doc)}
        hints.update(k for _,_,d in parsed for k in d.get('layout_issues',[]))
        return 'table_format_unconfirmed',' · '.join(v for k,v in labels.items() if k in hints) or '가격과 판매 단위 연결 미확인'
    if 'parser_error' in reasons:return 'parser_error','가격 원문 처리 오류 · 해당 페이지 재검증 필요'
    if any(r and r not in ('product_not_found','price_not_found') for r in reasons):
        return 'table_format_unconfirmed','공식 페이지의 적용 조건 또는 진료 경로 재확인 필요'
    if truncated:return 'navigation_incomplete','공식 관련 페이지 탐색 한도 도달; 가격표 추가 확인 필요'
    if any(r=='price_not_found' for r in reasons):return 'price_not_found','확인한 공식 페이지에서 가격·용량 표기를 찾지 못함'
    return 'product_not_found','확인한 공식 페이지에서 마운자로 원문을 찾지 못함'

def collect(row, at, shared, owners, review_url=None):
    from clinic_notices import inspect_page
    screened_contact=contact_review.screened(row)
    source=website(row)
    row['website_attempted_at']=at
    result={'clinic_ids':[row['id']],'name':row['name'],'url':source,'checked_at':at,'status':'error'}
    if row.get('identity_conflict'):
        result.update(status='unresolved',error='기관 동일성 충돌: 공식 가격 귀속 불가')
        return result
    with requests.Session() as session:
        session.headers.update({'User-Agent':UA,'Accept-Language':'ja,ko;q=0.8'})
        foreign_owners={h for h,ids in owners.items() if row['id'] not in ids}
        if source and official_host(source) in foreign_owners and row['id'] not in REGISTRY and not row.get('identity_verified') and not row.get('mhlw_identity_matched'):
            replacement=official_link(session,row['name'],exclude_hosts=foreign_owners)
            if replacement:source=replacement
        if not source:
            source=official_link(session,row['name'],exclude_hosts=foreign_owners)
            if not source:
                result.update(status='unresolved',error='공식 URL 미확인')
                return result
        root=official_host(source)
        result['url']=source
        try:
            try:
                url,html,soup=fetch_entry(session,source,root)
            except requests.Timeout:
                # Retry only the entry point, never a full navigation tree.
                url,html,soup=fetch_entry(session,source,root)
        except (requests.RequestException,ValueError) as exc:
            moved=None
            if not shared and row['id'] not in REGISTRY and not audited_registry(row) and not row.get('price_verified'):
                moved=relocated_site(session,row,source,owners)
            if not moved:
                result['error']=str(exc)[:240]
                return result
            url,html,soup=moved
            row['site_relocation']=dict(previous=source,current=url,checked_at=at,
                                         reason='registered address and clinic branding matched')
            root=official_host(url)
            result['url']=url
        registered=row['id'] in REGISTRY
        gov=audited_registry(row)
        if gov:
            from official_url_audit import identity
            status,reason=identity(row,gov,soup,url)
            if status!='confirmed':
                result.update(status='unresolved',error='독립 홈페이지 재검증 실패: '+reason)
                return result
            row.update(identity_verified=True,website_name_matched=True,official_url_hint=url,official_domain=root)
        if not registered and not gov:
            if root in owners and row['id'] not in owners[root]:
                result.update(status='unresolved',error='다른 기관에 연결된 도메인')
                return result
            if not branded_identity(row,html):
                rejected={root}|foreign_owners
                replacement=official_link(session,row['name'],exclude_hosts=rejected)
                if replacement:
                    try:
                        new_root=official_host(replacement)
                        new_url,new_html,new_soup=fetch_entry(session,replacement,new_root)
                        if branded_identity(row,new_html):
                            source,root,url,html,soup=replacement,new_root,new_url,new_html,new_soup
                            result['url']=source
                    except (requests.RequestException,ValueError):
                        pass
                if not branded_identity(row,html):
                    row.update(identity_verified=False,website_name_matched=False)
                    row.pop('official_url_hint',None)
                    row.pop('official_domain',None)
                    row.pop('website_claims',None)
                    result.update(status='unresolved',error='기관 자체 브랜드 및 공식 도메인 미확인')
                    return result
            if not set_identity(row,url,soup.get_text(' ',strip=True)):
                result.update(status='unresolved',error='기관 동일성 미확인')
                return result
        row['verified_source_host']=root
        row['source_identity_checked_at']=at
        # Historic observations from unrelated domains and social sources
        # must not supply current prescribing conditions.
        for fact in row.get('condition_observations',[]):
            if fact.get('channel')!='website' or official_host(fact.get('source_url',''))!=root:
                fact.setdefault('superseded_at',at)
        row['notices']=[n for n in row.get('notices',[]) if official_host(n.get('url',''))==root]
        row.pop('website_claims',None)
        pages=[(url,html,soup)]
        # Discover product and notice pages from the actual clinic's navigation.
        # Always revisit the previously used source, even if its navigation moved.
        scores=link_scores(soup,url)
        links=[u for u,v in scores.items() if v<=5]
        last=row.get('website_collection') or {}
        previous={d['url'] for d in last.get('page_diagnostics',[]) if d.get('url')} if last.get('navigation_truncated') else set()
        remembered=[e['url'] for e in REGISTRY.get(row['id'],{}).get('price_pages',[]) if official_host(e['url'])==root]
        if url!=source and safe_link(url,source)==source and url==homepage(source):
            remembered.append(source)
        if review_url and safe_link(url,review_url)==review_url:
            remembered.append(review_url)
        remembered+=sorted({e['source_url'] for e in row.get('price_evidence',{}).values()
                            if e.get('source_type')!='공식 이미지 OCR' and e.get('source_url') and official_host(e['source_url'])==root})
        remembered+=previous_tariffs(row,url)
        links=list(dict.fromkeys(u for u in remembered+links if u!=url))
        prior=row.get('price_source_verified_url','')
        if prior and prior!=url and official_host(prior)==root:
            links=[prior]+[u for u in links if u!=prior]
        errors=[]
        def parse_page(page):
            page_url,body,doc=page
            inspect_page(row,body,page_url,at)
            replace_web_facts(row,page_url,website_facts(doc,page_url,at),at)
            try:
                return read_prices(body,page_url,at,row.get('mode',''),shared)
            except ValueError as exc:
                # Keep examining independent pages. Never publish a malformed page's amounts.
                errors.append(dict(url=page_url,error='parser: '+str(exc)[:120]))
                return {},{},dict(reason='parser_error')
        parsed=[parse_page(pages[0])]
        # Revisit all remembered URLs, and follow relevant navigation two levels.
        # The navigation safety cap is per clinic, never a clinic-count cap.
        frontier={u:1 for u in links}
        home=homepage(url)
        if home!=url and home not in links:
            frontier[home]=1
        # A homepage fallback did not inspect the original tariff URL.
        visited={url} if source in remembered and url!=source else {source,url}
        navigated=0
        deferred=set()
        remembered_set=set(remembered)
        if prior:remembered_set.add(prior)
        while frontier:
            if navigated>=MAX_NAV_PAGES and not remembered_set.intersection(frontier):
                deferred.update(frontier)
                break
            link=min(frontier,key=lambda u:order_key(u,-2 if u in remembered_set else -1 if u==home else scores[u],previous))
            depth=frontier.pop(link)
            if link in visited:continue
            visited.add(link)
            if link not in remembered_set:navigated+=1
            try:
                page=fetch_page(session,link,official_host(link) if link in remembered_set else root)
                if page[0] in visited and page[0]!=link:continue
                visited.add(page[0])
                parsed.append(parse_page(page))
                pages.append(page)
                if depth<2:
                    for u,score in link_scores(page[2],page[0]).items():
                        if score<=5 and u not in visited:
                            scores[u]=min(score,scores.get(u,99))
                            frontier.setdefault(u,depth+1)
            except (requests.RequestException,ValueError) as exc:
                errors.append({'url':link,'error':str(exc)[:140]})
        # Expand only unresolved institutions with unambiguous domain ownership.
        # Never broaden branch/route attribution or disturb previously confirmed prices.
        expansion=(not row.get('price_verified') or any(e.get('source_type')=='공식 이미지 OCR' for e in row.get('price_evidence',{}).values())) and not shared and len(owners.get(root,set()))<=1
        if expansion and not any(p or d.get('conflicts') for p,_,d in parsed):
            extra={}
            search_urls=set()
            def add_extra(u,depth,score):
                if u not in visited and depth<=MAX_EXTRA_DEPTH:
                    extra[u]=min(extra.get(u,(99,99)),(score,depth))
            def discover_extra(doc,page_url,depth):
                for u,score in link_scores(doc,page_url).items():
                    add_extra(u,depth,score)
                if len(search_urls)<2:
                    for u in search_links(doc,page_url):
                        if len(search_urls)>=2:break
                        search_urls.add(u)
                        add_extra(u,depth,5)
            for page_url,_,doc in pages:
                discover_extra(doc,page_url,1)
            for u in sitemap_links(session,url):
                add_extra(u,1,rank(u) if rank(u) is not None else 4)
            examined=0
            # After the normal budget only follow direct product links, never general menus.
            while extra and examined<MAX_EXTRA_PAGES+12:
                link=min(extra,key=lambda u:order_key(u,extra[u][0],previous))
                if examined>=MAX_EXTRA_PAGES and extra[link][0]>1:break
                _,depth=extra.pop(link)
                if link in visited:continue
                visited.add(link)
                examined+=1
                try:
                    page=fetch_page(session,link,root)
                    if page[0] in visited and page[0]!=link:continue
                    visited.add(page[0])
                    # Search result snippets are navigation hints, not evidence.
                    if link not in search_urls:
                        parsed.append(parse_page(page))
                        pages.append(page)
                    if depth<MAX_EXTRA_DEPTH:
                        discover_extra(page[2],page[0],depth+1)
                except (requests.RequestException,ValueError) as exc:
                    errors.append({'url':link,'error':str(exc)[:140]})
            deferred.update(extra)
            result['extra_navigation_checked']=examined
        result['page_errors']=errors
        result['pages_checked']=len(pages)
        # Recheck lost doses and sharp increases before replacing a verified snapshot.
        previous_prices=row.get('prices') or {}
        current={}
        for p,ev,_ in parsed:
            for d,v in p.items():
                if d not in current or ev[d]['pens']>current[d][0]:current[d]=(ev[d]['pens'],v)
        flags=tariff_changes(previous_prices,{d:v for d,(_,v) in current.items()})
        if flags:
            result['price_recheck']=flags
            retry={row.get('price_evidence',{}).get(d,{}).get('source_url') for d in flags}
            retry.update(page[0] for page,(p,_,_) in zip(pages,parsed) if flags.keys() & p.keys())
            for link in sorted(u for u in retry if u and safe_link(url,u)==u):
                try:
                    refreshed=fetch_page(session,link,root)
                    if refreshed[0]!=link:continue
                    again=parse_page(refreshed)
                    if again[2].get('reason')=='parser_error':continue
                    # Keep disagreements visible to the normal conflict resolver.
                    idx=next((i for i,page in enumerate(pages) if page[0]==link),None)
                    if idx is None:
                        pages.append(refreshed)
                        parsed.append(again)
                    elif not parsed[idx][0] and not parsed[idx][2].get('conflicts'):
                        pages[idx],parsed[idx]=refreshed,again
                    else:
                        p,ev,diag=parsed[idx]
                        for d in flags:
                            if d in p and again[0].get(d)!=p[d]:
                                diag.setdefault('conflicts',[]).append(d)
                                diag.setdefault('conflict_prices',{})[d]=sorted({p[d]} | ({again[0][d]} if d in again[0] else set()))
                            elif d not in p and d in again[0] and d not in diag.get('conflicts',[]):
                                p[d],ev[d]=again[0][d],again[1][d]
                except (requests.RequestException,ValueError) as exc:
                    errors.append(dict(url=link,error=str(exc)[:140]))
        pending=deferred-visited
        truncated=bool(pending)
        result['navigation_truncated']=truncated
        result['navigation_remaining']=len(pending)
        result['navigation_new_pages']=sum(p[0] not in previous for p in pages) if previous else None
        prices,proof,conflicts,by_dose,conflict_proofs=combine_tariffs(pages,parsed,at)
        result['page_diagnostics']=[dict(url=page[0],reason=diag.get('reason',''),doses=sorted(p),
                                        conflicts=diag.get('conflicts',[]),
                                        layout_issues=diag.get('layout_issues',[]),
                                        **{k:diag[k] for k in ('dynamic_options','dynamic_status') if k in diag}) for (p,_,diag),page in zip(parsed,pages)]
        project_conditions(row)
        from prescription import project
        project(row,at)
        if not prices and not conflicts:
            assets=list(dict.fromkeys(u for page_url,_,doc in pages for u in image_links(doc,page_url)))
            result['image_candidates']=[]
            image_limit=8 if expansion else 4
            for asset in assets[:image_limit]:
                try:
                    result['image_candidates'].append(read_image(session,asset))
                except Exception as exc:
                    result['image_candidates'].append(dict(url=asset,status='error',error=str(exc)[:120]))
            result['image_candidates_truncated']=len(assets)>image_limit
            if (not shared and not result['image_candidates_truncated'] and not errors
                    and not any(d.get('reason')=='parser_error' for _,_,d in parsed)):
                from price_review_rules import image_proof
                proof=image_proof(result['image_candidates'],at)
                prices={d:e['equivalent_12'] for d,e in proof.items()}
        # A failed unrelated link must not hide successful page diagnostics.
        # Retain all errors and classify the available official pages.
        if errors and not prices and not conflicts and len(pages)==1 and parsed[0][2].get('reason')!='parser_error':
            result['error']='공식 하위 페이지 접근 실패'
            return result
        store_prices(row,prices,proof,conflicts,by_dose,url,at,conflict_proofs)
        if not row['price_verified'] and not row.get('price_conflicts'):
            code,reason=price_diagnosis(parsed,pages,truncated)
            if any(a['status']=='price_text_candidate' for a in result.get('image_candidates',[])):
                code,reason='image_price_candidate','공식 이미지 OCR에서 가격표 단서 발견; 원문과 단위 추가 검증 필요'
            row.update(price_review_code=code,price_review_reason=reason)
        row.pop('contact_review',None)
        still_screened=screened_contact and row.get('price_review_code')=='table_format_unconfirmed'
        if still_screened or row.get('price_review_code') in contact_review.MISSING:
            # Same-origin contact pages only. Never follow messenger links or submit forms.
            contact_pages=list(pages)
            contact_errors=[]
            for link in contact_review.additional(pages,root):
                if link in visited:continue
                try:
                    contact_pages.append(fetch_page(session,link,root))
                except (requests.RequestException,ValueError) as exc:
                    contact_errors.append(dict(url=link,error=str(exc)[:140]))
            row['contact_review']=(contact_review.inspect_screened(contact_pages,at,source,at,contact_errors)
                                   if still_screened else contact_review.inspect(contact_pages,at,contact_errors))
        result['price_review_code']=row.get('price_review_code','')
        result['status']='checked'
        result['price_refresh']='verified' if row['price_verified'] else 'pending'
        result['hash']=hashlib.sha256('\n'.join(doc.get_text(' ',strip=True) for _,_,doc in pages).encode()).hexdigest()
        return result

def combine_tariffs(pages,parsed,at):
    from conflict_rules import refine
    refine(pages,parsed,at)
    by_dose=defaultdict(dict)
    blocked=set()
    conflicts=defaultdict(set)
    conflict_proofs=defaultdict(list)
    for (p,ev,diag),(page_url,_,doc) in zip(parsed,pages):
        for d,v in p.items():
            by_dose[d][page_url]=dict(ev[d],checked_at=at)
        blocked.update(diag.get('conflicts',[]))
        for d,vs in diag.get('conflict_prices',{}).items():
            conflicts[d].update(vs)
        for d,entries in diag.get('conflict_evidence',{}).items():
            conflict_proofs[d].extend(dict(e,checked_at=at) for e in entries)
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
            conflict_proofs[d].extend(observations)
    return prices,proof,conflicts,by_dose,conflict_proofs


def store_prices(row,prices,proof,conflicts,by_dose,url,at,conflict_proofs=None):
    before={key:deepcopy(row[key]) for key in SNAPSHOT_FIELDS if key in row}
    prev_date=row.get('official_price_audited_at') or row.get('updated')
    old={d:v for d,v in row.get('prices',{}).items() if isinstance(v,(float,int))}
    row.update(prices={d:prices.get(d) for d in DOSES},price_evidence=proof,price_integrity='strict_v2',
               official_price_audit_status='checked',price_review_pending=False)
    for d in list(proof):
        if not trusted(row,d):
            row['prices'][d]=None
            del proof[d]
    row['price_conflicts']={}
    for d,vals in conflicts.items():
        entries=[e for e in (conflict_proofs or {}).get(d,[]) if
                 official_host(e.get('source_url',''))==official_host(url) and e.get('quote') and
                 trusted(dict(prices={d:e.get('equivalent_12')},price_evidence={d:e},
                              price_integrity='strict_v2'),d)]
        amounts=sorted({e['equivalent_12'] for e in entries})
        if len(amounts)>1 and set(amounts)==set(vals):
            row['price_conflicts'][d]=dict(amounts=amounts,minimum=min(amounts),
                 source_url=entries[0]['source_url'],sources=entries,checked_at=at)
    row.update(price_verified=bool(proof),price_review_pending=not bool(proof),
               price_review_attempted_at=at,official_price_audited_at=at,
               partial_price_verification=bool(set(old)-proof.keys() or row['price_conflicts']),
               price_source_kind='official_website',price_source_verified_url=next(
                   (e['source_url'] for e in proof.values() if e.get('source_type')!='공식 이미지 OCR'),url))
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

def run(rows,batch,at,review_urls=None):
    scopes=scoped_entries(rows,website)
    owners=defaultdict(set)
    for c in rows:
        if website(c) and (c['id'] in REGISTRY or c.get('identity_verified')):
            owners[official_host(website(c))].add(c['id'])
    def work(row):
        trial=deepcopy(row)
        previous=tier(row)
        try:
            if scopes.get(row['id'])=='branch':
                report=dict(clinic_ids=[row['id']],name=row['name'],url=website(row),checked_at=at,
                            status='unresolved',error='공통 URL의 지점별 가격 적용 범위 미확인')
            else:
                report=collect(trial,at,scopes.get(row['id'])=='route',owners,(review_urls or {}).get(row['id']))
        except Exception as exc:
            # Keep other clinics in the batch runnable and discard partial parser writes.
            trial=deepcopy(row)
            trial['website_attempted_at']=at
            report=dict(clinic_ids=[row['id']],name=row['name'],url=website(row),checked_at=at,
                        status='error',error=f'{type(exc).__name__}: {exc}'[:240])
        if report['status'] in ('error','unresolved'):
            trial.pop('contact_review',None)
            store_prices(trial,{}, {}, {}, {}, report.get('url',''),at)
            trial.update(official_price_audit_status='page_unavailable',
                         price_review_code='collection_unconfirmed',
                         price_review_reason=report.get('error','공식 출처 재검증 실패'))
            if report['status']=='unresolved':
                trial['verified_source_host']=''
                trial['source_identity_checked_at']=''
        trial['website_collection']={k:v for k,v in report.items() if k in ('status','error','url','checked_at','page_errors','pages_checked','navigation_truncated','navigation_remaining','navigation_new_pages','page_diagnostics','price_review_code','image_candidates','image_candidates_truncated','extra_navigation_checked')}
        if previous=='archive' and report['status']!='checked':
            # A rejected lead is not a price-source credential.
            trial['price_source_verified_url']=row.get('price_source_verified_url','')
        finish_review(trial,previous,at)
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
    from catalog_policy import quarantine
    cat=json.loads(CATALOG.read_text()); at=now()
    from conflict_recheck import consolidate
    consolidate(cat,at)
    print('Quarantined unverified social leads:',quarantine(cat,at),flush=True)
    rows=cat['clinics']
    batch=([r for r in rows if r['id'] in args.only] if args.only else queue(rows,args.candidates,args.verified,at))
    if any(v is not None and v<0 for v in (args.candidates,args.verified)):
        ap.error('diagnostic caps must be nonnegative')
    scheduled=not args.only and args.candidates is None and args.verified is None
    eligible=[r for r in rows if due(r,at)]
    skipped=Counter(tier(r) for r in rows if not due(r,at))
    if scheduled and Counter(r['id'] for r in batch)!=Counter(r['id'] for r in eligible):
        raise RuntimeError('Scheduled queue coverage mismatch')
    print('Due:',len(eligible),'Deferred:',dict(skipped),flush=True)
    print(f'Website price audit: {len(batch)}/{len(rows)} catalog rows',flush=True)
    results=run(rows,batch,at)
    expected=Counter(c['id'] for c in batch)
    completed=Counter(i for r in results for i in r['clinic_ids'])
    if expected!=completed:
        raise RuntimeError('Website price audit result coverage mismatch')
    coverage=dict(full_scan=len(batch)==len(rows),scheduled_scan=scheduled,
                  due=len(eligible),deferred=dict(skipped) if scheduled else {},registered=len(rows),attempted=len(results),
                  unattempted=len(rows)-len(results),statuses=dict(Counter(r['status'] for r in results)),
                  verified=sum(r.get('price_refresh')=='verified' for r in results),
                  price_review_codes=dict(Counter(r.get('price_review_code') or r.get('status') for r in results)))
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
    from product_evidence_policy import quarantine_products
    print('Archived unsupported product leads:',quarantine_products(cat,at),flush=True)
    rows=cat['clinics']
    save(CATALOG,cat); save(state_path,state)
    save(ROOT/'price_audit.json',dict(ran_at=at,coverage=coverage,results=results))
    display=ROOT/'monitor.js'
    prev=json.loads(display.read_text().strip().removeprefix('window.__PRICE_WATCH__ = ').removesuffix(';'))
    done={c['id'] for c in batch}
    active={c['id'] for c in rows}
    entries=[r for r in prev.get('sources',[]) if active.intersection(r.get('clinic_ids',[])) and not done.intersection(r.get('clinic_ids',[]))]+results
    display.write_text('window.__PRICE_WATCH__ = '+json.dumps(dict(ran_at=at,sources=entries,summary=Counter(r['status'] for r in entries)),ensure_ascii=False)+';\n')

if __name__=='__main__':
    main()
