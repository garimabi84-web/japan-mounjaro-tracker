"""Separate unsupported product leads; never infer non-prescribing from a failed fetch."""
import re
from copy import deepcopy
from urllib.parse import urlsplit

ARCHIVE='retired_product_leads'
PRODUCT=re.compile(r'マンジャロ|マウンジャロ|mounjaro|チルゼパチド|tirzepatide|마운자로',re.I)
OFFER=re.compile(r'処方(?:して|し|いたし|を行|を開始|可能|料金)|取扱(?:い|って|開始)|取り扱(?:い|って|開始)|導入(?:し|開始)|提供(?:し|開始)|投与(?:を行|しています)|prescrib(?:e|es|ing)|we offer|처방(?:합니다|하고|가능)|취급',re.I)
NEGATIVE=re.compile(r'処方(?:していません|しておりません|できません|しません|不可|中止|停止)|取り扱(?:っていません|っておりません|いなし)|取扱(?:なし|中止|停止)|未導入|not (?:offer|prescribe)|do not|does not|処方を(?:中止|停止)|처방(?:하지 않|중단)',re.I)

def archive_match(cat,row):
    from catalog_policy import normalized_name, hostname
    name=normalized_name(row.get('name'))
    # Only the independently verified official host, never a shared directory.
    official=hostname(row.get('official_url_hint') or row.get('official_domain') and 'https://'+row['official_domain'] or '')
    for key,record in cat.get(ARCHIVE,{}).items():
        if record.get('restored_at'):continue
        old=record['row']
        if row.get('id')==key or (row.get('mhlw_id') and row['mhlw_id']==old.get('mhlw_id')):
            return key
        if name and name==normalized_name(old.get('name')) and official and official==record.get('official_host'):
            return key
    return None

def protected(row):
    from catalog_policy import has_price
    return bool(has_price(row) or row.get('price_verified') or row.get('price_evidence') or row.get('price_conflicts'))

def negative_observation(row):
    from catalog_policy import hostname
    wc=row.get('website_collection') or {}
    return bool(not protected(row) and not row.get('identity_conflict') and
                row.get('identity_verified') and row.get('verified_source_host') and
                hostname(wc.get('url'))==row['verified_source_host'] and
                wc.get('status')=='checked' and wc.get('price_review_code')=='product_not_found' and
                wc.get('checked_at') and not wc.get('page_errors') and
                wc.get('navigation_truncated') is False and not wc.get('image_candidates') and
                wc.get('image_candidates_truncated') is False)

def eligible(row):
    wc=row.get('website_collection') or {}
    # Contact-reviewed negatives stay in the catalog for the scheduler and archive UI.
    return (not row.get('contact_review') and negative_observation(row)
            and wc.get('pages_checked',0)>=2 and 'extra_navigation_checked' in wc)

def quarantine_products(cat,at):
    archive=cat.setdefault(ARCHIVE,{})
    active=[]
    for row in cat.get('clinics',[]):
        match=archive_match(cat,row)
        if match and not protected(row):
            if row['id']!=match:
                aliases=archive[match].setdefault('blocked_alias_ids',[])
                if row['id'] not in aliases:aliases.append(row['id'])
            continue
        if eligible(row):
            archive[row['id']]={'retired_at':at,'reason':'historical_price_observation' if row.get('price_history') else 'official_product_evidence_not_found',
                'official_host':row['verified_source_host'],'row':deepcopy(row)}
        else:
            active.append(row)
    count=len(cat['clinics'])-len(active)
    cat['clinics']=active
    return count

def explicit_offer(text):
    for m in PRODUCT.finditer(text):
        context=text[max(0,m.start()-60):m.end()+90]
        if OFFER.search(context) and not NEGATIVE.search(context):return True
    return False

def try_restore(cat, name, url, at, mhlw_id='', candidate_id=''):
    """Only fresh, direct official-page leads may enter this path; directory mentions cannot."""
    from catalog_policy import hostname
    key=archive_match(cat,{'id':candidate_id,'name':name,'official_url_hint':url,'mhlw_id':mhlw_id})
    if not key:return False
    record=cat[ARCHIVE][key]
    if hostname(url)!=record['official_host'] or urlsplit(url).scheme!='https':return False
    from tracker_scan import branded_identity
    import requests
    from bs4 import BeautifulSoup
    try:
        with requests.get(url,timeout=(5,12),allow_redirects=False,stream=True) as response:
            if response.status_code!=200:return False
            chunks=bytearray()
            for chunk in response.iter_content(65536):
                chunks.extend(chunk)
                if len(chunks)>1_500_000:return False
            soup=BeautifulSoup(bytes(chunks),'html.parser')
            if not branded_identity(record['row'],str(soup)):return False
            for node in soup(['script','style','nav','footer','header']):node.decompose()
            body=soup.get_text(' ',strip=True)
            if not explicit_offer(body):return False
    except (requests.RequestException,ValueError,UnicodeError):return False
    row=deepcopy(record['row'])
    if any(r['id']==key for r in cat['clinics']):return False
    row.pop('website_collection',None)
    row.pop('price_review_code',None)
    row.pop('price_review_reason',None)
    row['official_price_audit_status']='pending'
    row['official_url_hint']=url
    row['product_reactivated_at']=at
    row['product_reactivated_source']=url
    record['restored_at']=at
    record['restored_source']=url
    cat['clinics'].append(row)
    return True
