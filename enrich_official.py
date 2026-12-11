#!/usr/bin/env python3
"""Conservatively attach publicly confirmed OFFICIAL 12-week pricing to SNS candidates.

Only parses explicit 12-pen/3-month tables or 4-pen/1-month unit prices.
Never guesses foreigner eligibility, online access, shipping, or promo validity.
No SNS advertisement price is promoted without official price-page evidence.
"""
import argparse, datetime as dt, json, re, urllib.parse, unicodedata, os
from pathlib import Path
from bs4 import BeautifulSoup
import requests
from discover import ROOT,CATALOG,UA,fetch_rss,fetch_bing_html,now,DOSES,potential_official_site
from strict_price_parser import extract_with_evidence, self_test as official_price_self_test, store_price_conflicts

EXCLUDE=['sushijaro','mounjarojp','kireireport','yahoo','instagram','facebook','x.com','twitter','note.com','reddit','beauty.hotpepper','kuchikomi','a-clinic-column','seikeitimes','jihi-shohou','google.com','news.google','blogspot']
def official_link(session,name,hint=None,exclude_hosts=()):
    # When the official-site search found a probable clinic page, try that
    # exact URL before another name lookup, but never treat its pricing as
    # verified until we actually fetch and validate the page below.
    if hint and potential_official_site(hint) and official_host(hint) not in exclude_hosts:
        return hint
    for q in (f'"{name}" マンジャロ 料金',f'{name} マンジャロ 3ヶ月 価格',f'"{name}" 마운자로 가격'):
        try:
            candidates=list(fetch_rss(session,q,'bing'))
            if not candidates:
                candidates=list(fetch_bing_html(session,q))
            usable=[]
            for title,url,desc in candidates:
                if not potential_official_site(url) or official_host(url) in exclude_hosts:continue
                if not re.search(r'マンジャロ|マウンジャロ|mounjaro|마운자로',title+' '+desc,re.I):continue
                usable.append((title,url,desc))
            key=normalize_name(name)
            # Prefer a result containing the actual clinic name, not merely
            # another clinic's Mounjaro price page. Page identity is checked later.
            exact=[u for t,u,d in usable if len(key)>=6 and key in normalize_name(t+' '+d)]
            if exact:return exact[0]
            # An unrelated search result is not an official-site candidate.
        except Exception:pass
    return None

def official_host(url):
    try:
        host=(urllib.parse.urlsplit(url).hostname or '').lower()
        return host.removeprefix('www.')
    except (TypeError,ValueError):
        return ''

# Identity confirmation is independent of price verification.
PREF_REGIONS={
 '규슈':'福岡県 佐賀県 長崎県 熊本県 大分県 宮崎県 鹿児島県',
 '오키나와':'沖縄県','홋카이도/도호쿠':'北海道 青森県 岩手県 宮城県 秋田県 山形県 福島県',
 '간토':'東京都 神奈川県 埼玉県 千葉県 茨城県 栃木県 群馬県',
 '주부':'新潟県 富山県 石川県 福井県 山梨県 長野県 岐阜県 静岡県 愛知県',
 '간사이':'三重県 滋賀県 京都府 大阪府 兵庫県 奈良県 和歌山県',
 '주고쿠':'鳥取県 島根県 岡山県 広島県 山口県','시코쿠':'徳島県 香川県 愛媛県 高知県'}
def normalize_name(value):
    return re.sub(r'[^a-z0-9가-힣ぁ-んァ-ヴ一-龥]','',unicodedata.normalize('NFKC',value).lower())

def branded_identity(item, html):
    """Check the provider's own branding, not mentions in an article body."""
    key=normalize_name(item['name'])
    if len(key)<5:
        return False
    soup=BeautifulSoup(html,'html.parser')
    def norm(node):
        return normalize_name(node.get_text(' ',strip=True))
    brand=[normalize_name(n.get('content','')) for n in soup.select('meta[property="og:site_name"]')]
    for node in soup.select('header, [role=banner]'):
        brand.append(norm(node)[:350])
        brand.extend(normalize_name(img.get('alt','')) for img in node.select('img[alt]'))
    # Explicit different publisher branding must not be overridden by a named article.
    if brand and any(brand):
        return any(key in b for b in brand)
    # Fallback: exact heading or name repeated in title and footer.
    title=norm(soup.title) if soup.title else ''
    footer=' '.join(norm(n) for n in soup.select('footer'))
    headings=[norm(n) for n in soup.select('h1')]
    return key in headings or (key in title and key in footer)

def capture_website_claims(item,url,html,text):
    """Keep page assertions separate from verified institution and price fields."""
    if not item.get('website_name_matched'):
        return
    text=unicodedata.normalize('NFKC',text)
    prior=item.get('website_claims',{})
    claim={'source_url':url,'checked_at':now(),'verified':False}
    # Require an address-like context rather than incidental city mentions.
    aliases={'東京都':'도쿄','大阪府':'오사카','福岡県':'후쿠오카','京都府':'교토',
             '神奈川県':'가나가와','北海道':'홋카이도','沖縄県':'오키나와'}
    found=set()
    for region,group in PREF_REGIONS.items():
        for pref in group.split():
            names=[pref]+([aliases[pref]] if pref in aliases else [])
            for n in names:
                if re.search(r'(?:住所|所在地|アクセス|所在地住所|주소|소재지|위치)\s*[:：]?\s*[^\n。]{0,30}'+re.escape(n),text) or re.search(r'(?:〒\s*)?\d{3}[-‐−]\d{4}\s*'+re.escape(n),text):
                    found.add((region,pref))
    if len(found)==1:
        claim['region'],claim['city']=next(iter(found))
    elif prior.get('region'):
        claim['region']=prior['region'];claim['city']=prior.get('city','')
        claim['location_source']=prior.get('location_source',prior.get('source_url',url))
    # Parser only accepts explicit product/dose/quantity evidence; no promotion to prices.
    try:
        diagnostics={}
        prices,evidence=extract_with_evidence(html,url,diagnostics)
        if prices:
            claim['prices']=prices
            claim['price_evidence']=evidence
        if diagnostics.get('conflicts'):
            claim['price_conflicts']=diagnostics['conflicts']
    except Exception as exc:
        claim['parse_error']=str(exc)[:250]
    item['website_claims']=claim

def set_identity(item,url,text):
    key=normalize_name(item['name'])
    if not item.get('mhlw_identity_matched') and (len(key)<6 or key not in normalize_name(text)):
        return False
    item['official_url_hint']=url
    item['official_domain']=official_host(url)
    item['website_name_matched']=True
    item['identity_checked_at']=now()
    # A landing page on a shared hosting domain does not independently establish a licensed clinic's identity.
    if official_host(url).endswith(('.pages.dev','.vercel.app','.netlify.app')) and not (item.get('mhlw_identity_matched') or item.get('identity_source')):
        item['identity_verified']=False
        item['candidate_review_reason']='웹사이트 명칭 확인 · 의료기관 등록명 및 운영 주체 별도 확인 필요'
        return False
    item['identity_verified']=True
    # Require a street-address-like Japanese postal code, and avoid ambiguous multi-site addresses.
    address_text=unicodedata.normalize('NFKC',text)
    prefs={pref for region,group in PREF_REGIONS.items() for pref in group.split()
           if re.search(r'(?:〒\s*)?\d{3}[-‐−]\d{4}\s*'+re.escape(pref),address_text)}
    if len(prefs)==1:
        pref=next(iter(prefs))
        if item.get('city','미확인') in ('','미확인'):
            item['city']=pref
        if item.get('region','미확인') in ('','미확인'):
            item['region']=next(region for region,group in PREF_REGIONS.items() if pref in group.split())
    item['candidate_review_reason']='공식 기관 확인 완료; 가격 원문 및 판매 단위 별도 검증 대기'
    return True

def self_test():
    official_price_self_test()
    assert official_host('https://www.miraimedical.com/price')=='miraimedical.com'
    assert official_host('https://mirai-medical.clinic/ko/mounjaro/')=='mirai-medical.clinic'
    assert official_host('https://miraimedical.com/')!=official_host('https://mirai-medical.clinic/')
    assert official_link(None,"サンプルクリニック","https://sample-clinic.jp/mounjaro/")=="https://sample-clinic.jp/mounjaro/"
    assert not potential_official_site("https://sushijaro.app/ja/clinic/example")
    sample={'name':'こやま内科クリニック','region':'미확인','city':'미확인','status':'candidate','prices':{}}
    assert set_identity(sample,'https://koyama-naika.com/','こやま内科クリニック 〒811-2123 福岡県糟屋郡宇美町光正寺2-6-2')
    assert sample['region']=='규슈' and sample['city']=='福岡県' and sample['status']=='candidate' and not sample['prices']
    assert not set_identity({'name':'別の内科クリニック'},'https://koyama-naika.com/','こやま内科クリニック')
    korean={'name':'도쿄 스시자로 클리닉','region':'미확인','city':'미확인','status':'candidate','prices':{}}
    assert not set_identity(korean,'https://example-clinic.pages.dev/','도쿄 스시자로 클리닉 마운자로 안내')
    assert korean.get('website_name_matched') and not korean.get('identity_verified')
    capture_website_claims(korean,'https://example-clinic.pages.dev/',b'<html></html>','주소: 도쿄 시나가와')
    assert korean['website_claims']['region']=='간토' and not korean['website_claims']['verified'] and not korean['prices']
    assert set_identity(korean,'https://example-clinic.jp/','도쿄 스시자로 클리닉 마운자로 안내')
    assert not set_identity({'name':'다른 한국어 클리닉'},'https://example-clinic.pages.dev/','도쿄 스시자로 클리닉')
    print('self-test OK: official prices, source hints and distinct same-name domains')

def run():
    ap=argparse.ArgumentParser();ap.add_argument('--self-test',action='store_true');arg=ap.parse_args()
    if arg.self_test:
        self_test()
        return
    from tracker_scan import main
    main()

if __name__=='__main__':run()
