#!/usr/bin/env python3
"""Refresh curated official prices only from independently attributable evidence."""
import re
import unicodedata
from urllib.parse import urlsplit
from bs4 import BeautifulSoup
from strict_price_parser import extract_with_evidence
from price_audit import suspicious
from dynamic_price import table_prices, rendered_html, official_article_prices
from price_recovery import recovery, scoped_structured_prices
from remaining_price_sources import reviewed_table, treatment_prices, PLAN_LIST
import requests

DOSES=('2.5','5','7.5','10','12.5','15')
UB_HOST='ubclinic-online.netlify.app'

def ub_prices(html,url):
    """Validate both the four-pen drug-only amount and 12-pen total minus shipping."""
    if urlsplit(url).hostname!=UB_HOST or not urlsplit(url).path.startswith('/ko'):
        return None
    text=unicodedata.normalize('NFKC',' '.join(BeautifulSoup(html,'html.parser').stripped_strings))
    text=re.sub(r'\s+',' ',text)
    date=re.search(r'(20\d{2})년\s*(\d{1,2})월\s*(\d{1,2})일\s*신규\s*예약분부터',text)
    if not date:return None
    effective=f'{int(date[1]):04d}-{int(date[2]):02d}-{int(date[3]):02d}'
    prices={};proof={}
    for d in DOSES:
        pat=(r'4\s*개\s*/\s*'+re.escape(d)+r'\s*mg\s*[×x]\s*4\s*¥\s*([\d,]+)'
             r'\s*약\s*¥\s*([\d,]+)\s*\+\s*배송료\s*¥\s*([\d,]+)')
        matches=list(re.finditer(pat,text,re.I))
        if len(matches)!=1:return None
        m=matches[0]; total,drug,shipping=[int(x.replace(',','')) for x in m.groups()]
        if total!=drug+shipping or drug<=0 or shipping<=0:return None
        p=re.search(r'12\s*개\s*/\s*'+re.escape(d)+r'\s*mg\s*[×x]\s*12\s*¥\s*([\d,]+)',text[m.end():m.end()+1200],re.I)
        if not p or int(p[1].replace(',',''))!=3*drug+shipping:return None
        prices[d]=3*drug
        proof[d]={'dose':d,'raw_yen':drug,'pens':4,'equivalent_12':3*drug,
                  'quote':m[0],'tax':'税込','source_url':url,'source_type':'4펜 약값',
                  'unit_label':'4펜 약값','method':'4펜 약값과 12펜 배송포함 총액 교차검증'}
    return prices,proof,effective


def mirai_fukuoka_prices(html,url):
    """Explicit Korean in-clinic 4-pen rows; do not mix online plans or fees."""
    u=urlsplit(url)
    if u.hostname!='miraimedical.com' or u.path.rstrip('/')!='/treatment/online/diet/kr':return None
    soup=BeautifulSoup(html,'html.parser')
    candidates=[]
    for table in soup.select('table'):
        text=unicodedata.normalize('NFKC',' '.join(table.stripped_strings))
        if not re.search(r'VAT\s*포함|税込',text,re.I):continue
        prices={};proof={}
        for tr in table.select('tr'):
            cells=[unicodedata.normalize('NFKC',' '.join(cell.stripped_strings)).strip() for cell in tr.find_all(['td','th'],recursive=False)]
            if len(cells)!=2:continue
            m=re.fullmatch(r'마운자로\s*(2\.5|5|7\.5|10|12\.5|15)\s*mg\s*4\s*펜\s*\(\s*1\s*개월분\s*\)',cells[0],re.I)
            if not m:continue
            v=re.fullmatch(r'([\d,]+)\s*(?:円|엔)',cells[1])
            if not v:return None
            d=m[1];p=int(v[1].replace(',',''))
            if d in prices or p<=0:return None
            prices[d]=3*p
            proof[d]={'dose':d,'raw_yen':p,'pens':4,'equivalent_12':3*p,'quote':' | '.join(cells),'source_url':url,'source_type':'4펜(1개월분)','unit_label':'4펜 약값','method':'공식 한국어 원내 처방표 × 3','tax':'VAT 포함'}
        if prices:candidates.append((prices,proof))
    if len(candidates)!=1:return None
    prices,proof=candidates[0]
    if not set(DOSES[:5])<=set(prices):return None
    return prices,proof

# Discovery provenance is not price-source provenance. These clinic websites
# were independently checked for identity, not inferred from SNS captions.
REVIEWED_OFFICIAL_SOURCES={
    'yamamoto':('yamamotoclinic.or.jp','/beauty/m-diet/'),
    'sdh':('sdh-clinic.com','/treatment/medical-diet/'),
    'origami':('origami-clinic.com','/'),
}
def verified_official_price_source(c,url):
    if c.get('discovery') in ('prior_web','korean_official'):
        return True
    source=REVIEWED_OFFICIAL_SOURCES.get(c.get('id'))
    u=urlsplit(url)
    return bool(source and u.scheme=='https' and (u.hostname or '').removeprefix('www.')==source[0]
                and u.path.rstrip('/')==source[1].rstrip('/'))


JOY_HOST='nagoya-joy-clinic.com'
JOY_FAQ='https://'+JOY_HOST+'/ko/faq-ko/'
def joy_totals(html,url,faq=False):
    """Accept only explicit 12-pen totals from the clinic's own pages."""
    from price_engine_v2 import norm
    if urlsplit(url).hostname!=JOY_HOST:return {},{}
    soup=BeautifulSoup(html,'html.parser')
    page=norm(soup.get_text(' ',strip=True))
    if faq:
        if not ('마운자로' in page and '진료비' in page and '배송비' in page and '모두 포함' in page):return {},{}
    elif not ('マンジャロ' in page and '送料込み' in page and '総額' in page and '初診' in page):return {},{}
    options=[]
    for table in soup.select('table'):
        rows=[[norm(c.get_text(' ',strip=True)) for c in tr.find_all(['th','td'],recursive=False)] for tr in table.select('tr')]
        rows=[r for r in rows if r]
        if not rows:continue
        header=rows[0]
        idx=[j for j,x in enumerate(header) if re.search(r'3\s*(?:ヶ月|ヵ月|개월)\s*(?:분|分)?',x) and re.search(r'12\s*(?:本|개|펜)',x)]
        if len(idx)!=1:continue
        j=idx[0];prices={};proof={};bad=False
        for row in rows[1:]:
            if len(row)<=j:continue
            d=re.fullmatch(r'(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)\s*mg',row[0],re.I)
            m=re.fullmatch(r'\s*(?:¥\s*)?([\d,]+)\s*(?:円|엔)?\s*',row[j])
            if not d or not m:continue
            k=d[1].removesuffix('.0');raw=int(m[1].replace(',',''))
            if k in prices or raw<=0:bad=True;break
            prices[k]=raw
            proof[k]={'dose':k,'raw_yen':raw,'pens':12,'equivalent_12':raw,'quote':' | '.join([row[0],header[j],row[j]]),'source_url':url,'source_type':'진료·배송·세금 포함 공식 총액','unit_label':'12펜 총액','method':'공식 12펜 총액; 최신 공지와 한국어 FAQ 교차검증','tax':'세금 포함'}
        if not bad and set(prices)==set(DOSES[:4]):options.append((prices,proof))
    if not options or any(a[0]!=options[0][0] for a in options):return {},{}
    return options[0]

def joy_current_prices(at):
    """Discover the latest applicable revision, never resurrect the August price."""
    from urllib.parse import urljoin
    from datetime import date
    from price_engine_v2 import norm
    def fetch(url):
        r=requests.get(url,timeout=(5,15));r.raise_for_status()
        if urlsplit(r.url).hostname!=JOY_HOST:raise ValueError('unexpected host')
        return r
    try:
        listing=fetch('https://'+JOY_HOST+'/news/')
        links=set()
        for a in BeautifulSoup(listing.content,'html.parser').select('a[href]'):
            u=urljoin(listing.url,a['href'])
            if urlsplit(u).hostname==JOY_HOST and re.fullmatch(r'/news/mounjaro-price-revision-[^/]+/?',urlsplit(u).path):links.add(u)
        revisions=[]
        for u in sorted(links):
            r=fetch(u)
            t=norm(BeautifulSoup(r.content,'html.parser').get_text(' ',strip=True))
            d=re.search(r'(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日(?:\s*\([^)]*\))?\s*処方分より',t)
            if not d:return None
            day=date(*map(int,d.groups()))
            if day<=date.fromisoformat(at[:10]):revisions.append((day,r))
        if not revisions:return None
        day,r=max(revisions,key=lambda x:x[0])
        prices,proof=joy_totals(r.content,r.url)
        faq=fetch(JOY_FAQ)
        second,_=joy_totals(faq.content,faq.url,True)
        if not prices or second!=prices:return None
        for e in proof.values():e['corroboration_url']=faq.url
        return prices,proof,day.isoformat(),r.url
    except Exception:return None

def month_column_contains(label, months=3):
    """A period label, not a pack size or a monthly subscription rate."""
    label=unicodedata.normalize('NFKC',re.sub(r'\s+','',label))
    m=re.fullmatch(r'(\d+)(?:[ヶヵかカ]?月分?)?[〜～~–−-](\d+)[ヶヵかカ]?月分?',label)
    if m:return 1<=int(m[1])<=months<=int(m[2])<=24
    m=re.fullmatch(r'(\d+)[ヶヵかカ]?月分?',label)
    return bool(m and int(m[1])==months)

def silk_prices(html,url,clinic):
    """Two independently scoped route tables with exactly one monthly-rate column covering month three."""
    u=urlsplit(url)
    if u.hostname!='tokyosilkclinic.com' or u.path.rstrip('/')!='/menu/909':return {},{}
    from remaining_price_sources import grid
    from price_engine_v2 import norm
    soup=BeautifulSoup(html,'html.parser')
    clean=lambda t:re.sub(r'[\s\u2060\u200b]+','',norm(t))
    groups={}
    for table in soup.select('table'):
        # The table's own caption identifies its product/unit/route. If absent,
        # use the immediately preceding label in the same container only.
        caption=table.find('caption')
        own=clean(caption.get_text(' ',strip=True)) if caption else ''
        if not own:
            prev=table.find_previous_sibling()
            own=clean(prev.get_text(' ',strip=True)) if prev else ''
        if not re.search(r'1[ヶヵかカ]?月分(?:は|=)4本',own) or not re.search(r'1[ヶヵかカ]?月分あたり',own) or '税込' not in own:continue
        route='online' if 'オンライン処方' in own else 'visit'
        heading=table.find_previous(['h2','h3','h4'])
        if not heading or clean(heading.get_text(' ',strip=True))!='マンジャロ':continue
        rows=grid(table)
        if not rows:continue
        hh=[clean(x) for x in rows[0]]
        cols=[j for j,x in enumerate(hh) if month_column_contains(x,3)]
        if len(cols)!=1:continue
        j=cols[0];prices={};proof={};bad=False
        for row in rows[1:]:
            if len(row)<=j:continue
            m=re.fullmatch(r'(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)mg',clean(row[0]),re.I)
            v=re.fullmatch(r'(?:¥([\d,]+)|([\d,]+)円)',clean(row[j]))
            if not m or not v:continue
            d=m[1].removesuffix('.0');p=int((v[1] or v[2]).replace(',',''))
            if d in prices or p<=0:bad=True;break
            prices[d]=p*3
            proof[d]={'dose':d,'raw_yen':p,'pens':4,'equivalent_12':p*3,'quote':' | '.join([own,row[0],rows[0][j],row[j]]),'source_url':url,'source_type':'3개월 포함 기간의 4펜 월액','unit_label':'4펜 월액','method':'방문·온라인 구분된 표의 3개월 해당 열 × 3','period_label':rows[0][j],'tax':'세금 포함'}
        if bad:continue
        if route in groups:return {},{}
        groups[route]=(prices,proof)
    # Both independently scoped tables must be present, so that an unlabeled
    # or duplicated route cannot silently be assigned to the wrong record.
    # The online caption is explicit. The unmarked in-clinic table may
    # only be attributed when both route captions were identified.
    target='online' if clinic=='silk-online' else 'visit'
    if not {'visit','online'}<=set(groups):return {},{}
    return groups.get(target,({},{}))

def monline_four_pen_prices(html,url):
    """An explicit current single 4-pen table, scoped to Mounjaro.
    Never interpret a 4-only policy as an available 12-pen purchase."""
    u=urlsplit(url)
    if u.hostname not in ('www.m-onlineclinic.com','m-onlineclinic.com') or u.path.rstrip('/')!='/pricing':return {},{}
    soup=BeautifulSoup(html,'html.parser')
    from price_engine_v2 import norm
    compact=lambda x:re.sub(r'\s+','',norm(x))
    text=compact(soup.get_text(' ',strip=True))
    if not re.search(r'マンジャロの新規お申し込みは単回[（(]4本[）)]のみ',text):return {},{}
    if not re.search(r'定期便・まとめ買いの新規受付は現在行っておりません',text):return {},{}
    matches=[]
    for table in soup.select('table'):
        rows=[[compact(cell.get_text(' ',strip=True)) for cell in tr.find_all(['td','th'],recursive=False)] for tr in table.select('tr')]
        rows=[r for r in rows if r]
        if not rows:continue
        cols=[i for i,h in enumerate(rows[0]) if '単回' in h and '4本' in h and '税込' in h and '送料込み' in h]
        if len(cols)!=1:continue
        j=cols[0];amounts={};proof={};bad=False
        for row in rows[1:]:
            if len(row)<=j:continue
            m=re.search(r'^マンジャロ(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)mg',row[0])
            if not m:continue
            v=re.fullmatch(r'([\d,]+)円(?:4本・税込・送料込み)?',row[j])
            d=m[1].removesuffix('.0')
            if not v or d in amounts:bad=True;break
            n=int(v[1].replace(',',''))
            if not 1500<=n<=900000:bad=True;break
            amounts[d]=n
            proof[d]={'dose':d,'raw_yen':n,'pens':4,'quote':' | '.join((row[0],rows[0][j],row[j])),'source_url':url,'tax':'세금 포함','shipping':'배송 포함'}
        if amounts and not bad:matches.append((amounts,proof))
    if len(matches)!=1:return {},{}
    return matches[0]

def column_price_tables(html,url,clinic):
    """Verify explicit product-specific columns or dosage-specific package totals."""
    from price_engine_v2 import norm
    if urlsplit(url).hostname not in {'now':'now-clinic.com','sdh':'www.sdh-clinic.com'}.get(clinic,'').split(','):return {},{}
    soup=BeautifulSoup(html,'html.parser')
    clean=lambda x:re.sub(r'\s+','',norm(x))
    out={};bad=set()
    def add(d,p,q):
        if d in out and out[d]['raw_yen']!=p:bad.add(d)
        out[d]={'dose':d,'raw_yen':p,'pens':12,'equivalent_12':p,'quote':q,'source_url':url,'tax':'세금 포함','source_type':'12펜 직접가','unit_label':'12펜 직접가','method':'공식 표 제품·용량·총액 열 교차검증'}
    for table in soup.select('table'):
        rows=[[clean(c.get_text(' ',strip=True)) for c in tr.find_all(['th','td'],recursive=False)] for tr in table.select('tr')]
        rows=[r for r in rows if r]
        if not rows:continue
        if clinic=='now':
            section=table.find_previous('h2')
            heading=table.find_previous('h3')
            if not section or 'メディカルダイエット' not in clean(section.get_text()) or not heading:continue
            d=re.fullmatch(r'(2\.5|5|7\.5|10|12\.5|15)mg',clean(heading.get_text()))
            if not d:continue
            h=rows[0]
            if h!=['プラン','本数','総額(税込)','1ヶ月あたり(税込)']:continue
            for r in rows[1:]:
                if len(r)!=4 or r[:2]!=['3ヶ月分','12本']:continue
                m=re.fullmatch(r'([\d,]+)円',r[2]);month=re.fullmatch(r'([\d,]+)円/月',r[3])
                if m and month:
                    p=int(m[1].replace(',',''));v=int(month[1].replace(',',''))
                    if abs(p/3-v)<=1:add(d[1],p,f'{d[1]}mg | 12本 | 3ヶ月分 | {p:,}円(税込)')
        elif clinic=='sdh':
            for i,r in enumerate(rows):
                if not r or r[0]!='薬剤':continue
                for j,label in enumerate(r[1:],1):
                    d=re.fullmatch(r'マンジャロ皮下注(2\.5|5|7\.5|10|12\.5|15)mgアテオス',label)
                    if not d:continue
                    totals=[];months=[]
                    for row in rows[i+1:]:
                        if len(row)<=j:continue
                        m=re.fullmatch(r'([\d,]+)円\(税込\)(?:※送料無料)?',row[j])
                        if not m:continue
                        v=int(m[1].replace(',',''))
                        if row[0]=='3ヶ月分処方価格':totals.append(v)
                        if row[0]=='1ヶ月分処方価格':months.append(v)
                    if len(totals)==len(months)==1 and totals[0]==3*months[0]:
                        add(d[1],totals[0],f'{label} | 3ヶ月分 | {totals[0]:,}円(税込)')
    ev={d:e for d,e in out.items() if d not in bad}
    return {d:e['equivalent_12'] for d,e in ev.items()},ev

def curated(c):
    return c.get('discovery') not in ('national','auto') and c.get('status')!='candidate'

def refresh(c,html,url,at,shared=False):
    """Keep the old data privately when extraction is ambiguous; suppress public price."""
    old={d:v for d,v in c.get('prices',{}).items() if d in DOSES and isinstance(v,(int,float)) and v>0}
    def hold(reason='가격 원문 단위·조건 재확인 필요',code='parse_unconfirmed'):
        c['price_review_reason']=reason
        c['price_review_code']=code
        c['price_review_attempted_at']=at
        c['price_review_pending']=True
        c['last_checked_prices']={**c.get('last_checked_prices',{}),**old}
        c['source_refresh_status']='pending'
        return False
    if urlsplit(c.get('url','')).hostname!=urlsplit(url).hostname:return hold('공식 출처 도메인 변경 확인 필요','source_unconfirmed')
    if c.get('id') in ('silk-visit','silk-online'):
        prices,proof=silk_prices(html,url,c['id'])
        if not prices:return hold('실크 공식 방문·온라인 및 3개월 해당 월액 열 확인 실패','table_format_unconfirmed')
        effective=''
    elif c.get('id') in ('now','sdh'):
        prices,proof=column_price_tables(html,url,c['id'])
        if not prices:return hold('공식 용량별 총액 열 확인 실패','table_format_unconfirmed')
        effective=''
        c['partial_price_verification']=not set(old)<=set(prices)
        if c['id']=='now':
            c['price_total_inclusive']=True
            c['foreign']='no'
            c['fees']='공식 총액에 진찰·시스템·기본 배송·세금 포함; 일본 거주자만 진료'
    elif c.get('id')=='monline':
        limited,limited_proof=monline_four_pen_prices(html,url)
        if limited:
            if old:c['last_checked_prices']={**c.get('last_checked_prices',{}),**old}
            c['prices']={d:None for d in DOSES}
            c['limited_supply_prices']={d:{'pens':4,'amount':v,'source_url':url,'checked_at':at,'evidence':limited_proof[d]} for d,v in limited.items()}
            c['purchase_limit_pens']=4
            c['price_review_pending']=False
            c['price_review_code']='quantity_limit'
            c['price_review_reason']='신규 단회 4펜만 접수 · 정기배송 및 묶음 신규 접수 중단 · 12펜 일괄가 없음'
            c['price_review_attempted_at']=at
            c['source_refresh_status']='verified_limited'
            c['official_price_audited_at']=at
            c['price_source_verified_url']=url
            c['price_verified']=False
            c['partial_price_verification']=False
            c['price_evidence']={}
            c['basis']='공식 단회 4펜 가격 · 세금·배송 포함 · 12펜 일괄가 아님'
            c['notes']='공식 신규 단회 4펜 접수만 가능. 정기배송·묶음 신규 접수 중단. 쓰시마 신규 배송 중단. 외국인 진료 여부 미확인.'
            c['updated']=at[:10]
            return True
        # Existing restriction is not lifted merely because the parser fails.
        if c.get('purchase_limit_pens'):return hold('4펜 판매 제한 해제·현재 가격표 확인 필요','quantity_limit_unconfirmed')
        prices,proof=recovery(html,url)
        if not prices or set(prices)!=set(proof) or suspicious(prices):return hold()
        effective=''
    elif c.get('id')=='aurelia' and re.search(r'一部の診療サービスの新規受付を終了',BeautifulSoup(html,'html.parser').get_text(' ',strip=True)):
        return hold('공식 가격 페이지가 일부 진료 서비스 신규 접수 종료 공지로 변경됨. 대상 서비스 및 현재 가격 미확인','service_notice')
    elif c.get('id') in ('marugoto','lapis-tenjin'):
        prices,proof,day=reviewed_table(html,url,c['id'],at)
        if not prices:return hold('공식 개정일·명시 수량·현재 가격 열의 일치 확인 실패','table_format_unconfirmed')
        c['price_effective_from']=day
        c['price_effective_scope']='진료일 기준' if c['id']=='lapis-tenjin' else '개정 가격'
        c['price_total_inclusive']=c['id']=='marugoto'
        effective=''
    elif c.get('id') in PLAN_LIST:
        prices,proof=treatment_prices(c['id'])
        if not prices:return hold('공식 개별 진료 플랜 가격·수량 확인 실패 또는 접근 제한')
        effective=''
    elif c.get('id')=='koyomi' and c.get('status')=='paused':
        return hold('기존 처방 중단 기록; 재개 여부 미확인. 현재 비교 제외')
    elif c.get('id')=='kakuyasu':
        return hold('제휴 의료기관 진료 티켓 플랫폼; 실제 처방 의료기관·가격 단위 별도 검증 필요')
    elif c.get('id')=='geunal-osaka':
        return hold('공개 진료 안내 페이지에는 용량별 금액 미기재; 현재 가격표 별도 확인 필요')
    elif c.get('id')=='pique':
        return hold('제3자 예약 플랫폼 행사; 공식 일반가 미확인')
    elif c.get('id')=='nagoya-joy':
        result=joy_current_prices(at)
        if not result:return hold('최신 개정 공지·한국어 FAQ 12펜 총액 교차검증 실패')
        prices,proof,day,source=result
        c['price_effective_from']=day
        c['price_effective_scope']='처방분 · 진료·배송 포함 총액'
        c['price_total_inclusive']=True
        c['url']=source
        url=source
        c['foreign']='yes'
        c['partial_price_verification']=False
        effective=''
    elif c.get('id')=='mirai-medical':
        parsed=mirai_fukuoka_prices(html,url)
        if not parsed:return hold('공식 한국어 원내 처방 4펜 표의 제품·용량·수량·금액 확인 실패')
        prices,proof=parsed
        effective=''
    elif c.get('id')=='ckk':
        prices,proof=table_prices(html,url)
        if not prices:return hold('공식 일반 플랜 12펜 열 확인 실패')
        c['partial_price_verification']=not set(old)<=set(prices)
        if c['partial_price_verification']:c['last_checked_prices']={**c.get('last_checked_prices',{}),**old}
        effective=''
    elif c.get('id') in ('mirai-medical-tokyo','sururim-tenjin'):
        prices,proof=table_prices(html,url)
        article_date=''
        if set(prices)!=set(DOSES if c.get('id')=='sururim-tenjin' else DOSES[:4]):
            alt=('https://kr.slim-clinic.beauty/articles/mounjaro-price-period/' if c.get('id')=='sururim-tenjin' else 'https://md.mirai-medical.clinic/ko/tsushima/')
            try:
                r=requests.get(alt,timeout=(5,15));r.raise_for_status()
                if urlsplit(r.url).hostname==urlsplit(alt).hostname:
                    pp,ee,dd=official_article_prices(r.content,r.url,c['id'])
                    # Do not overwrite a conflicting current main page with a dated article.
                    if pp and all(pp.get(d)==v for d,v in prices.items()):
                        prices,proof,article_date=pp,ee,dd
            except Exception:pass
        if not prices:
            try:prices,proof=table_prices(rendered_html(url),url)
            except Exception:pass
        if article_date:
            c['price_source_date']=article_date
        else:
            c.pop('price_source_date',None)
        c['partial_price_verification']=set(prices)!=set(DOSES)
        if not prices:return hold('동적 요금표에서 용량별 12펜 금액을 확인하지 못함')
        if not set(old)<=set(prices):
            c['last_checked_prices']={**c.get('last_checked_prices',{}),**old}
            c['partial_price_verification']=True
        effective=''
    elif c.get('id') in ('light-visit','light-online','ehealth','mil','japan-net-clinic','modena','kichijoji'):
        prices,proof=scoped_structured_prices(html,url,c['id'],at)
        if c.get('id')=='modena' and not prices:
            alt='https://modena-clinic.com/menu/4430/'
            try:
                r=requests.get(alt,timeout=(5,15));r.raise_for_status()
                if urlsplit(r.url).hostname==urlsplit(alt).hostname:
                    prices,proof=scoped_structured_prices(r.content,r.url,c['id'],at)
                    if prices:c['url']=url=r.url
            except requests.RequestException:pass
        if not prices:return hold('공식 약값 열·판매 단위·현행 적용 조건을 확인하지 못함','table_format_unconfirmed')
        effective=''
        c['partial_price_verification']=not set(old)<=set(prices)
        if c['partial_price_verification']:c['last_checked_prices']={**c.get('last_checked_prices',{}),**old}
    elif c.get('id')=='ub-online':
        parsed=ub_prices(html,url)
        if not parsed:return hold()
        prices,proof,effective=parsed
    else:
        # SNS/comparison sources, route variants, and shared pages cannot
        # safely establish a single official price using a generic extractor.
        if not verified_official_price_source(c,url):
            return hold('공식 의료기관 가격 출처 미확인')
        if shared or c.get('price_variants'):
            return hold('동일 페이지의 방문·온라인·예약 경로별 가격 구분 필요')
        soup=BeautifulSoup(html,'html.parser')
        text=' '.join(soup.stripped_strings)
        # Effective-date notices and all-inclusive shipping require a
        # dedicated parser, not a guess from a generic table.
        # A notice about changed prices is not itself proof of the applicable date.
        if re.search(r'価格改定|料金改定|新料金|新価格|値上げ|가격\s*인상|신규\s*예약분|새로운\s*요금',text):
            return hold('가격 변경 공지의 적용일·현행 가격 확인 필요')
        # Included shipping is safe only when the page explicitly states it is free.
        if re.search(r'送料\s*込|配送料\s*込|배송비\s*포함|배송료\s*포함',text) and not re.search(r'送料無料|送料\s*0\s*円|配送費\s*0\s*円|무료\s*배송|배송비\s*무료',text):
            return hold('배송 포함가에서 약값 분리 필요')
        prices,proof=recovery(html,url)
        effective=''
        if not prices or set(prices)!=set(proof) or suspicious(prices):
            return hold('공식 가격표에서 제품·용량·단위·금액 일치 근거 부족')
        # Retain missing doses as historical only; confirmed doses can still be published.
        if not set(old)<=set(prices):
            c['last_checked_prices']={**c.get('last_checked_prices',{}),**old}
        c['partial_price_verification']=not set(old)<=set(prices)
        if any(re.search(r'送料|配送|배송|수수료|手数料',str(e.get('quote',''))) for e in proof.values()):
            return hold()
    if not prices or suspicious(prices):return hold()
    if old!=prices:
        c['previous_prices']=old
        c['updated']=at[:10]
    c['prices']={d:prices.get(d) for d in DOSES}
    c['price_evidence']=proof
    c['price_source_kind']='official_website'
    c['price_source_verified_url']=url
    c['price_verified']=True
    c['price_review_pending']=False
    c.pop('price_review_code',None)
    c.pop('limited_supply_prices',None)
    c.pop('purchase_limit_pens',None)
    c['price_review_attempted_at']=at
    c.pop('price_review_reason',None)
    c['source_refresh_status']='verified'
    c['official_price_audited_at']=at
    if c.get('id') in ('silk-visit','silk-online'):
        c['basis']='공식 '+('온라인' if c['id']=='silk-online' else '원내')+' '+str(next(iter(proof.values())).get('period_label','3개월 해당 기간'))+' 4펜 월액 × 3; 실제 처방 여부 별도'
        c['price_total_inclusive']=c['id']=='silk-online'
        c['fees']='온라인 진찰료·일반 배송료 0엔; 오키나와·일부 도서지역 추가 배송비 가능' if c['id']=='silk-online' else '원내 처방 금액; 별도 진찰료 적용 여부 확인 필요'
        c['partial_price_verification']=set(prices)!=set(DOSES)
    elif c.get('id')=='marugoto':
        c['basis']='공식 12펜 진료·배송·세금 포함 총액; 12펜 열에 없는 용량은 미표시'
        c['fees']='진찰료·배송료·세금 포함'
    elif c.get('id')=='lapis-tenjin':
        c['basis']=c.get('price_effective_from','')+' 이후 진료일 적용 공식 4펜 가격 × 3; 12펜 일괄 처방 미확인'
        c['fees']='방일·해외 거주 초진 4,000엔, 국내 초진 2,000엔, 재진 무료, 증명서 3,000엔'
    elif c.get('id') in PLAN_LIST:
        c['basis']='공식 개별 치료 플랜 명시 수량·세금 포함 가격; 4펜 가격은 12펜 단순 환산이며 일괄 처방 보장 아님'
        if c['id']=='origami':c['reservation_status']='공식 안내: 정기 신규 접수 일시 중단; 일반 진료 여부 별도 확인'
    elif c.get('id')=='nagoya-joy':
        c['basis']='공식 12펜 총액 (약값·진료·냉장배송·세금 포함; 약값만 분리 불가). 초진·재진 동일; 처방 여부 의사 판단'
        c['fees']='진료비·냉장배송·세금 포함, 한국어 FAQ의 영문 증명서 무료'
        c['notes']='9/26 개정 및 한국어 FAQ 교차검증. 12.5·15mg 미취급. 대면 진료·직접 수령 불가. 실제 재고 및 처방 가능 여부 별도.'
    elif effective:
        c['price_effective_from']=effective
        c['price_effective_scope']='신규 예약분'
        c['basis']=effective+' 신규 예약분 공식 4펜 약값 × 3; 기존 예약은 별도 조건'
        c['fees']='진찰료·카드 수수료 없음; 배송료 지역별 별도'
        c['notes']='공식 안내: 11월 28일 현재 이미 예약한 환자는 기존 요금 적용. 가격표는 신규 예약 적용분.'
    elif c.get('id')=='mirai-medical':
        c['basis']='공식 한국어 원내 처방 4펜(1개월분) 약값 × 3; 12펜 일괄 처방 여부 별도'
        c['fees']='초회 상담료 1,650엔, 재진 990엔, 증명서 3,300엔 별도'
    elif c.get('id') in ('mirai-medical-tokyo','sururim-tenjin'):
        c['basis']='공식 3개월(12펜) 약값'+(' · 원문 기준 '+c['price_source_date']+' · 조회일 '+at[:10] if c.get('price_source_date') else ' · 메인 가격표 확인')
        if c.get('id')=='mirai-medical-tokyo':
            c['fees']='예약금 3,000엔 약값 충당 여부 공식 안내 간 불일치; 기본 배송 무료, 영문 증명서 5,000엔 선택'
            c['basis']+='; 12.5·15mg 금액 미확인' if c.get('partial_price_verification') else ''
        else:
            c['fees']='처방 시 진찰료 0엔, 미처방 5,500엔, 증명서 3,300엔 별도'
    elif c.get('id') in ('light-visit','light-online'):
        c['basis']='공식 12펜 약값; 방문·온라인 실제 총액 별도 확인'
        c['price_total_inclusive']=False
        extra={e['route_total_yen']-e['raw_yen'] for e in proof.values()}
        c['fees']=('방문 총액은 약값에 진찰료 별도' if c['id']=='light-visit' else '온라인 총액은 약값에 진찰료·배송료 별도; 도서지역 추가 배송료 가능')+(' · 일반 추가비용 '+str(next(iter(extra)))+'엔' if len(extra)==1 else ' · 용량별 총액은 상세 근거 확인')
    elif c.get('id') in ('ehealth','mil','japan-net-clinic','modena','kichijoji'):
        c['basis']='공식 약값 열의 단위별 가격 검증 · 12펜 직접가 또는 소량 약값 환산; 진찰·배송 별도'
        if c.get('id')=='ehealth':c['basis']+=' · 7.5/10mg는 4펜 단위 가격 환산'
    elif old!=prices:
        c['basis']='공식 페이지 용량·판매 단위·가격 재검증; 12펜 환산'
    if c.get('partial_price_verification'):
        c['price_review_code']='partial'
        missing=[d for d in DOSES if d in old and d not in prices]
        c['price_review_reason']='일부 용량 재확인 필요'+(': '+', '.join(missing)+'mg' if missing else '')
    return True

def self_test():
    h='<h2>メディカルダイエット</h2><h3>5 mg</h3><table><tr><th>プラン</th><th>本数</th><th>総額（税込）</th><th>１ヶ月あたり（税込）</th></tr><tr><td>3 ヶ月分</td><td>12 本</td><td>48,500 円</td><td>16,167 円 /月</td></tr></table><h2>スキンケア</h2><h3>10 mg</h3><table><tr><th>プラン</th><th>本数</th><th>総額（税込）</th><th>１ヶ月あたり（税込）</th></tr><tr><td>3ヶ月分</td><td>12本</td><td>14,000円</td><td>4,667円/月</td></tr></table>'
    assert column_price_tables(h,'https://now-clinic.com/price/','now')[0]=={'5':48500}
    h='<table><tr><td>薬剤</td><td>ﾏﾝｼﾞｬﾛ皮下注5mgｱﾃｵｽ</td><td>ｳｺﾞｰﾋﾞ0.5mg</td></tr><tr><td>3ヶ月分処方価格</td><td>52,500円（税込）※送料無料</td><td>111,000円（税込）</td></tr><tr><td>1ヶ月分処方価格</td><td>17,500円（税込）</td><td>37,000円（税込）</td></tr></table>'
    assert column_price_tables(h,'https://www.sdh-clinic.com/treatment/medical-diet/','sdh')[0]=={'5':52500}
    rows=[]
    for d,p in zip(DOSES,(9000,22000,29000,36000,43000,51000)):
        rows.append(f'4개 / {d}mg×4 ¥{p+1215:,} 약¥{p:,}＋배송료¥1,215 3개월 12개 / {d}mg×12 ¥{3*p+1215:,}')
    html='<h2>2026년 12월 1일 신규 예약분부터 새로운 요금</h2>'+' '.join(rows)
    url='https://'+UB_HOST+'/ko/'
    c={'id':'ub-online','discovery':'korean_official','url':url,'prices':{'10':87000}}
    assert refresh(c,html,url,'2026-11-30T12:00:00+09:00')
    assert c['prices']['10']==108000 and c['price_effective_from']=='2026-12-01'
    assert c['previous_prices']['10']==87000 and c['price_review_pending'] is False
    assert not refresh(c,html.replace('109,215','109,216'),url,'2026-11-30')
    assert c['price_review_pending'] and c['prices']['10']==108000
    assert not refresh({'id':'x','url':'https://example.com/','discovery':'sns'},html,'https://example.com/','2026-11-30')
    mirai_url='https://miraimedical.com/treatment/online/diet/kr/'
    mirai='<h2>병원 내 처방</h2><table><tr><th>메뉴</th><th>보통(VAT 포함)</th></tr>'+''.join(f'<tr><td>마운자로 {d}mg 4펜(1개월분)</td><td>{v:,}円</td></tr>' for d,v in zip(DOSES[:5],(12000,22000,30000,38000,46000)))+'</table>'
    m={'id':'mirai-medical','url':mirai_url,'discovery':'korean_official','prices':{'10':114000}}
    assert refresh(m,mirai,mirai_url,'2026-11-30')
    assert m['prices']['10']==114000 and m['price_evidence']['10']['pens']==4 and m['prices']['15'] is None
    assert not refresh(m,mirai.replace('4펜','1펜'),mirai_url,'2026-11-30')
    assert not refresh(m,mirai.replace('마운자로','젭바운드'),mirai_url,'2026-11-30')
    yurl='https://yamamotoclinic.or.jp/beauty/m-diet/'
    rows='<h3>メディカルダイエット</h3><table><tr><th>種類</th><th>備考</th><th colspan="2">料金</th></tr>'
    rows+=''.join(f'<tr><td>マンジャロ{d}mg</td><td>{"※受注発注のため、在庫状況はお問い合わせください。" if float(d)>=10 else ""}</td><td>1ヵ月分<br>4キット</td><td>{v:,}円</td></tr>' for d,v in zip(DOSES,(8000,14000,24000,32000,38000,43000)))
    rows+='<tr><td>リベルサス3mg</td><td></td><td>30錠</td><td>6,000円</td></tr></table><p>※価格はすべて税込みです。</p>'
    y={'id':'yamamoto','url':yurl,'discovery':'sns','prices':{}}
    assert refresh(y,rows,yurl,'2026-11-30'),y.get('price_review_reason')
    assert y['prices']==dict(zip(DOSES,(24000,42000,72000,96000,114000,129000)))
    assert y['discovery']=='sns' and y['price_source_kind']=='official_website'
    assert y['price_evidence']['10']['pens']==4
    bad={'id':'yamamoto','url':'https://example.com/beauty/m-diet/','discovery':'sns','prices':{}}
    assert not refresh(bad,rows,bad['url'],'2026-11-30')
    assert not verified_official_price_source(y,'https://yamamotoclinic.or.jp/unrelated/')
    joy='<p>マンジャロ 送料込み 総額 初診</p><table><tr><th>用量</th><th>2ヶ月分 8本</th><th>3ヶ月分 12本</th></tr>'+''.join(f'<tr><td>{d}mg</td><td>1,000円</td><td>{v:,}円</td></tr>' for d,v in zip(DOSES[:4],(31980,62880,89880,105980)))+'</table>'
    assert joy_totals(joy,'https://'+JOY_HOST+'/news/mounjaro-price-revision-0926/')[0]['10']==105980
    assert not joy_totals(joy.replace('12本','4本'),'https://'+JOY_HOST+'/news/mounjaro-price-revision-0926/')[0]
    assert not joy_totals(joy,'https://example.com/')[0]
    su='https://tokyosilkclinic.com/menu/909/'
    sh='<h3>マンジャロ</h3>'
    for online in (False,True):
        sh+='<table><caption>用量×処方する期間（1ヶ月分あたりの料金・税込・'+('オンライン処方・' if online else '')+'1ヶ月分は4本）</caption><tr><th>用量</th><th>1ヶ月分</th><th>2〜5ヶ月分</th><th>6ヶ月分〜</th></tr>'
        sh+=''.join(f'<tr><td>{d}mg</td><td>¥{p+1000:,}</td><td>¥{p+(1000 if online else 0):,}</td><td>¥{p-1000:,}</td></tr>' for d,p in zip(DOSES,(7500,13500,21500,27000,33000,41000)))+'</table>'
    for ident,p in [('silk-visit',81000),('silk-online',84000)]:
        c={'id':ident,'discovery':'prior_web','url':su,'prices':{}}
        assert refresh(c,sh,su,'2026-12-01',shared=True),c
        assert c['prices']['10']==p and c['price_evidence']['10']['pens']==4
    assert not silk_prices(sh.replace('オンライン処方・',''),su,'silk-online')[0]
    assert not silk_prices(sh.replace('2〜5ヶ月分','6ヶ月分'),su,'silk-visit')[0]
    for label in ('3〜5ヶ月分','2〜4ヶ月分','3ヶ月分','3～5か月分'):
        assert month_column_contains(label)
        assert silk_prices(sh.replace('2〜5ヶ月分',label),su,'silk-visit')[0]['10']==81000
    for label in ('1〜2ヶ月分','4〜5ヶ月分','6ヶ月分〜','3ヶ月分/月','3ヶ月無料'):
        assert not month_column_contains(label)
    assert not silk_prices(sh.replace('1ヶ月分</th>','3ヶ月分</th>'),su,'silk-visit')[0]
    mu='https://www.m-onlineclinic.com/pricing'
    mh='<p>マンジャロの新規お申し込みは単回（4本）のみでの受付となります（定期便・まとめ買いの新規受付は現在行っておりません）。</p><table><tr><th>お薬</th><th>単回（4本・税込・送料込み）</th></tr><tr><td>マンジャロ10mg（月4本 / 週1回）注射薬</td><td>38,500円4本・税込・送料込み</td></tr></table>'
    mc={'id':'monline','url':mu,'prices':{'10':88770}}
    assert refresh(mc,mh,mu,'2026-12-03')
    assert mc['limited_supply_prices']['10']['amount']==38500 and mc['prices']['10'] is None and mc['last_checked_prices']['10']==88770
    assert not monline_four_pen_prices(mh.replace('4本・税込','8本・税込'),mu)[0]
    print('Curated refresh tests passed: explicit dosage/units, separate shipping, effective date, fail-closed')
if __name__=='__main__':self_test()
