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
def official_link(session,name,hint=None):
    # When the official-site search found a probable clinic page, try that
    # exact URL before another name lookup, but never treat its pricing as
    # verified until we actually fetch and validate the page below.
    if hint and potential_official_site(hint):
        return hint
    for q in (f'"{name}" マンジャロ 料金',f'{name} マンジャロ 3ヶ月 価格',f'"{name}" 마운자로 가격'):
        try:
            candidates=list(fetch_rss(session,q,'bing'))
            if not candidates:
                candidates=list(fetch_bing_html(session,q))
            for title,url,desc in candidates:
                if not potential_official_site(url):continue
                if not re.search(r'マンジャロ|マウンジャロ|mounjaro|마운자로',title+' '+desc,re.I):continue
                return url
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

def apply_confirmed_identity(cat):
    # Government directory and official website cross-match; do not assert price or stock.
    for item in cat['clinics']:
        if item['id']=='found-92e31deb5f1d' and item['name']=='こやま内科クリニック':
            item.update(region='규슈',city='福岡県',address='福岡県糟屋郡宇美町光正寺2-6-2',
                        official_url_hint='https://koyama-naika.com/medical/medical07.html',
                        official_domain='koyama-naika.com',identity_verified=True,
                        identity_checked_at='2026-12-02',
                        identity_source='https://www.iryou.teikyouseido.mhlw.go.jp/znk-web/juminkanja/S2430/initialize?kikanCd=2400077130&kikanKbn=2&prefCd=40',
                        candidate_review_reason='공식 기관·주소 확인 완료; 가격/현재 처방 여부 별도 검증 대기')

    for item in cat['clinics']:
        if item.get('id')=='found-9934ba42db54' and official_host(item.get('official_url_hint',''))=='tokyo-sushi-clinic.pages.dev':
            item['search_aliases']=sorted(set(item.get('search_aliases',[])+['도쿄 스시자로 클리닉','도쿄 스시자로 클리닉 시나가와','도쿄스시자로','스시자로','시나가와','TOKYO SUSHIJARO CLINIC','スシジャロ']))
            if not (item.get('mhlw_identity_matched') or item.get('identity_source')):
                item['website_name_matched']=True
                item['identity_verified']=False
                item['candidate_review_reason']='웹사이트 명칭 확인 · 의료기관 등록명 및 운영 주체 별도 확인 필요'
                item['notes']='한국어 안내 페이지에 도쿄 시나가와 소재로 표시됨. 의료기관 등록명·운영 주체 미확인으로 확정 가격 비교 제외.'
                claim=item.setdefault('website_claims',{})
                claim.update(region='간토',city='도쿄 시나가와',source_url=item['official_url_hint'],location_source=item['official_url_hint'],verified=False)
                claim.setdefault('checked_at',item.get('identity_checked_at',''))
    # Keep independently confirmed facts even when a price conflict remains.
    for item in cat['clinics']:
        if item['id']=='found-92e31deb5f1d' and item['name']=='こやま内科クリニック':
            facts={"mode":"대면·온라인 진료","online":"yes","fees":"초진 3,000엔 / 재진 1,000엔 (검사비 별도 가능)","booking_method":"전화 또는 홈페이지 예약 안내","booking_type":"official","booking_url":"https://koyama-naika.com/medical/medical13.html","booking_notes":"공식 페이지에 웹 예약 가능 명시. 구체적 예약 폼·외국인 단기 체류 진료·배송·재고는 별도 확인.","notes":"일반내과·위장내과, 당뇨병 진료. 약품 전용 공식 페이지에서 전 용량 취급 및 대면/온라인 진료 명시. 비급여 진료 페이지 수집값과 가격이 충돌하여 순위 제외. 사용자 제공 화면과 약품 전용 페이지에는 아래 참고가가 일치함. 현재 적용가·재고·12펜 일괄 처방 여부는 미확인.","url":"https://koyama-naika.com/medical/medical13.html","channel":"공식 홈페이지 및 후생노동성 기관 정보","basis":"기관·진료 정보 확인 / 공식 가격 참고값은 별도 표시, 가격 충돌 해소 전 순위 제외","official_price_references":[{"label":"약품 전용 공식 페이지 게시가 (사용자 제공 화면과 일치, 적용가 재검증 중)","source_url":"https://koyama-naika.com/medical/medical13.html","checked_at":"2026-12-02","unit":"1펜·세금 포함","per_pen":{"5":4300,"10":7400,"15":9900,"2.5":3120,"7.5":5800,"12.5":8900}},{"label":"비급여 페이지 수집값 (실제 노출 여부 미확인)","source_url":"https://koyama-naika.com/medical/medical07.html","checked_at":"2026-12-02","unit":"1펜·세금 포함","per_pen":{"5":5250,"10":9000,"15":13500,"2.5":3600,"7.5":7250,"12.5":11570}}]}
            for key,value in facts.items():
                if key not in ('basis','url','notes','channel') or item.get('status')=='candidate':
                    item[key]=value

def run():
    ap=argparse.ArgumentParser();ap.add_argument('--self-test',action='store_true');arg=ap.parse_args()
    if arg.self_test:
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
        return
    cat=json.loads(CATALOG.read_text(encoding='utf-8'))
    apply_confirmed_identity(cat)
    # A distinct branch/domain may use an identical Japanese display name.
    # Never attribute an existing clinic's official price to a newly found
    # namesake without explicit identity verification.
    claimed_domains={}
    for known in cat['clinics']:
        if known.get('status')!='active':
            continue
        host=official_host('https://'+known['official_domain']) if known.get('official_domain') else official_host(known.get('url',''))
        if host:
            claimed_domains.setdefault(host,set()).add(known['id'])
    session=requests.Session();session.headers.update({'User-Agent':UA,'Accept-Language':'ja,ko;q=0.8'})
    # Fair rotating verification queue: previously the same first twelve
    # unverified names were retried forever while later discoveries starved.
    # The oldest attempt is examined first on each run.
    queue=[x for x in cat['clinics'] if x.get('status')=='candidate' and x.get('discovery') in ('auto','national')]
    queue.sort(key=lambda x:(x.get('id')!='found-92e31deb5f1d',x.get('official_checked_at',''),x.get('first_seen','')))
    # Reserve slots for comparison-site links that point straight to a possible
    # official clinic website, without starving older name-only candidates.
    linked = [x for x in queue if x.get('official_url_hint')]
    name_only = [x for x in queue if not x.get('official_url_hint')]
    linked_limit=48 if os.environ.get('FULL_SCAN')=='true' else 32
    # Reserve one quarter of the linked slots for new official-site leads; rotate the rest by oldest attempt.
    recent=sorted((x for x in linked if x.get('channel')=='공식 홈페이지 검색 후보' and int(x.get('official_attempts',0))<2),key=lambda x:x.get('first_seen',''),reverse=True)[:linked_limit//4]
    recent_ids={x['id'] for x in recent}
    # Give website-confirmed but registration-pending leads a regular separate slot.
    website_pending=sorted((x for x in linked if x.get('website_name_matched') and not x.get('identity_verified') and x['id'] not in recent_ids),key=lambda x:x.get('official_checked_at',''))[:8]
    preferred=recent+website_pending
    preferred_ids={x['id'] for x in preferred}
    batch = preferred + [x for x in linked if x['id'] not in preferred_ids][:linked_limit-len(preferred)] + name_only[:(24 if os.environ.get('FULL_SCAN')=='true' else 12)]
    done=0
    for item in batch:
        done+=1
        item['official_checked_at']=now()
        item['official_attempts']=item.get('official_attempts',0)+1
        if item.get('identity_conflict'):
            item['notes']='다른 지역에 동일 명칭 병원이 존재. 주소·공식 도메인 검증 전 가격 자동 등록 보류.'
            continue
        official=official_link(session,item['name'],item.get('official_url_hint'))
        if official:
            host=official_host(official)
            if host and host in claimed_domains and item['id'] not in claimed_domains[host]:
                item['notes']='다른 등록 병원 공식 도메인에 속하는 가격표. 기관 동일성 확인 전 자동 등록 보류: '+official
                continue
        if not official:continue
        try:
            resp=session.get(official,timeout=(5,11));resp.raise_for_status()
            soup=BeautifulSoup(resp.content,'html.parser');text=soup.get_text(' ',strip=True)
            if official_host(resp.url)!=official_host(official):continue
            if not set_identity(item,resp.url,text):
                if item.get('website_name_matched') and not item.get('identity_verified'):
                    capture_website_claims(item,resp.url,resp.content,text)
                else:
                    item['notes']='공식 사이트 후보 발견, 병원명 교차 검증 실패: '+official
                continue
            # Strict medicine-scoped parsing only: do not use the permissive
            # legacy extractor, which can mix Mounjaro with other medicines.
            diagnostics={}
            prices,evidence=extract_with_evidence(resp.content,resp.url,diagnostics)
            if diagnostics.get('conflicts'):
                store_price_conflicts(item,diagnostics,resp.url,now())
                item['candidate_review_reason']='공식 공개 가격 충돌 또는 화면 확인 실패: '+', '.join(diagnostics['conflicts'])+'mg'
                if not prices:continue
            basis='검증 V2: 공식 용량·가격·판매 수량 확인'
            # A clinic homepage may link to a dedicated Mounjaro price page.
            if not prices:
                links=[]
                for a in soup.select('a[href]'):
                    href=urllib.parse.urljoin(official,a.get('href',''))
                    label=a.get_text(' ',strip=True)+' '+a.get('href','')
                    if official_host(href)!=official_host(official):continue
                    if href==official or not re.search(r'マンジャロ|mounjaro|チルゼパチド|medical[-_/]?diet|glp[-_/]?1|ダイエット|自由診療|料金|価格|美容',label,re.I):continue
                    if href not in links:links.append(href)
                links.sort(key=lambda u:(0 if re.search(r'マンジャロ|mounjaro',u,re.I)
                                         else 1 if re.search(r'料金|price|ダイエット|diet',u,re.I)
                                         else 2, len(u)))
                for href in links[:3]:
                    try:
                        follow=session.get(href,timeout=(5,9));follow.raise_for_status()
                        follow_diag={}
                        found,found_evidence=extract_with_evidence(follow.content,follow.url,follow_diag)
                        if follow_diag.get('conflicts'):
                            if official_host(follow.url)==official_host(official):store_price_conflicts(item,follow_diag,follow.url,now())
                            item['candidate_review_reason']='공식 공개 가격 충돌 또는 화면 확인 실패: '+', '.join(follow_diag['conflicts'])+'mg'
                            if found and official_host(follow.url)==official_host(official):
                                prices=found;evidence=found_evidence;official=follow.url;diagnostics=follow_diag
                            break
                        if found and official_host(follow.url)==official_host(official):
                            prices=found;evidence=found_evidence;official=follow.url
                            soup=BeautifulSoup(follow.content,'html.parser');text=soup.get_text(' ',strip=True)
                            break
                    except requests.RequestException:pass
            if not re.search('マンジャロ|mounjaro|마운자로|만자로',text,re.I):continue
            # A price table is useful only if it actually belongs to the named
            # institution. Do not attribute comparison articles to a clinic.
            normalized=lambda x:re.sub(r'[^a-z0-9ぁ-んァ-ヴ一-龥]','',unicodedata.normalize('NFKC',x).lower())
            key=normalized(item['name'])
            if not item.get('identity_verified') and not item.get('mhlw_identity_matched') and len(key)>=6 and key not in normalized(text[:3000]):
                item['notes']='공식 사이트 후보 발견, 병원명 교차 검증 실패: '+official
                continue
            if not prices:continue
            # Temporary campaign/coupon pages require a verifiable end date and
            # separate event treatment, so do not auto-promote their prices.
            if re.search(r'期間限定|初回限定|キャンペーン価格|クーポン適用',text[:5000]):
                item['notes']='공식 가격 페이지 후보 발견, 기간 한정/쿠폰 조건 때문에 자동 비교가 보류: '+official
                continue
            if not diagnostics.get('conflicts'):item.pop('price_conflicts',None)
            item['partial_price_verification']=bool(diagnostics.get('conflicts'))
            item['prices']={d:prices.get(d) for d in DOSES}
            item['price_integrity']='strict_v2'
            item['price_evidence']=evidence
            item['official_price_audit_status']='passed'
            item['official_price_audited_at']=now()
            item['basis']=basis+'; 공개 검색 후보를 공식 페이지로 교차 확인'
            item['url']=official;item['status']='active';item['price_verified']=True
            item['official_domain']=official_host(official)
            item['channel']=('공식 홈페이지 검색 → 공식 가격 검증' if item.get('official_url_hint')
                             else 'SNS·비교 사이트 발견 → 공식 가격 검증')
            item['updated']=now()[:10]
            item['notes']='가격은 공식 페이지에서 단위를 명시한 금액만 채움. 외국인/배송/온라인 진료는 검증 전이며 자동으로 가능 표시하지 않음.'
            print('Price confirmed:',item['name'],len(prices),'doses',official)
        except (requests.RequestException,ValueError) as exc:print('Page check failed:',item['name'],str(exc)[:100])
    CATALOG.write_text(json.dumps(cat,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Official candidate pages checked:',done)
if __name__=='__main__':run()
