#!/usr/bin/env python3
"""Read rendered tables when official price pages use client-side rendering."""
import re,unicodedata
from bs4 import BeautifulSoup
DOSES=('2.5','5','7.5','10','12.5','15')
def norm(x):return unicodedata.normalize('NFKC',' '.join(str(x).split()))
def table_prices(html,url):
    # Only one-dose rows and an explicitly labelled 12-pen/3-month column.
    candidates=[]
    for table in BeautifulSoup(html,'html.parser').select('table'):
        rows=[[norm(cell.get_text(' ',strip=True)) for cell in tr.select('th,td')] for tr in table.select('tr')]
        for i,row in enumerate(rows):
            cols=[j for j,x in enumerate(row) if re.search(r'12\s*(?:本|펜|개)|3\s*(?:ヶ?月|か月|개월)',x) and not re.search(r'各|씩|월액|月額|/月|월\s*요금',x)]
            if len(cols)!=1:continue
            j=cols[0]; prices={};proof={}
            for rr in rows[i+1:]:
                if len(rr)<=j:continue
                m=re.fullmatch(r'(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)\s*mg',rr[0],re.I)
                if not m:continue
                d=m[1].removesuffix('.0')
                value=re.fullmatch(r'(?:[¥￥]\s*)?([\d,]+)\s*(?:円|엔)?',rr[j])
                if not value or not re.search(r'[¥￥円엔]',rr[j]):continue
                p=int(value[1].replace(',',''))
                if p<=0 or d in prices:continue
                prices[d]=p;proof[d]={'dose':d,'raw_yen':p,'pens':12,'equivalent_12':p,'quote':rr[0]+' | '+row[j]+' | '+rr[j],'source_url':url,'source_type':'공식 12펜','unit_label':'공식 12펜','method':'명시된 3개월 열','tax':'공식 페이지 확인'}
            if prices:candidates.append((prices,proof))
    # Multiple conflicting tables must not be merged.
    if not candidates:return {},{}
    if any(p!=candidates[0][0] for p,e in candidates):return {},{}
    return candidates[0]

def official_article_prices(html,url,clinic):
    """Read only the same clinic's explicit 3-month totals; never infer from a monthly column."""
    soup=BeautifulSoup(html,'html.parser')
    text=norm(soup.get_text(' ',strip=True))
    expected=set(DOSES if clinic=='sururim-tenjin' else DOSES[:4])
    if clinic=='sururim-tenjin':
        if not ('약값만' in text and '세금 포함' in text and '4펜' in text):return {},{},''
        dm=re.search(r'업데이트\s*(20\d{2}-\d{2}-\d{2})',text)
    else:
        if not ('미라이 메디컬 클리닉' in text and '12개' in text and ('여행자' in text or '대마도' in text)):return {},{},''
        dm=re.search(r'(20\d{2})년\s*(\d{1,2})월\s*(\d{1,2})일\s*공식\s*사이트\s*기준',text)
    if not dm:return {},{},''
    date=dm[1] if clinic=='sururim-tenjin' else f'{int(dm[1]):04d}-{int(dm[2]):02d}-{int(dm[3]):02d}'
    matches=[]
    for table in soup.select('table'):
        rows=[[norm(cell.get_text(' ',strip=True)) for cell in tr.select('th,td')] for tr in table.select('tr')]
        for i,row in enumerate(rows):
            cols=[j for j,x in enumerate(row) if re.search(r'3\s*개월\s*(?:총액|\(\s*12\s*(?:개|펜)\s*\))',x)]
            if len(cols)!=1:continue
            j=cols[0];prices={};proof={}
            for rr in rows[i+1:]:
                if len(rr)<=j or not re.fullmatch(r'(?:2\.5|5|7\.5|10|12\.5|15)\s*mg',rr[0],re.I):continue
                dose=rr[0].lower().replace('mg','').strip()
                m=re.fullmatch(r'(?:¥\s*)?([\d,]+)\s*엔(?:\s*1개월당\s*([\d,]+)\s*엔)?',rr[j])
                if not m:continue
                p=int(m[1].replace(',',''))
                if p<=0 or dose in prices or (m[2] and p!=3*int(m[2].replace(',',''))):return {},{},''
                prices[dose]=p
                proof[dose]={'dose':dose,'raw_yen':p,'pens':12,'equivalent_12':p,'quote':rr[0]+' | '+row[j]+' | '+rr[j],'source_url':url,'source_type':'공식 3개월 총액','unit_label':'12펜','method':'공식 보조 가격표','tax':'세금 포함','source_date':date}
            if set(prices)==expected:matches.append((prices,proof))
    if not matches or any(p!=matches[0][0] for p,e in matches):return {},{},''
    prices,proof=matches[0]
    if clinic=='sururim-tenjin':
        # Independently cross-check the 2–5 month monthly rate against the total.
        monthly={}
        for table in soup.select('table'):
            rows=[[norm(cell.get_text(' ',strip=True)) for cell in tr.select('th,td')] for tr in table.select('tr')]
            for i,row in enumerate(rows):
                cols=[j for j,x in enumerate(row) if re.fullmatch(r'2\s*[~〜～–-]\s*5\s*개월',x)]
                if len(cols)!=1:continue
                j=cols[0]
                for rr in rows[i+1:]:
                    if len(rr)<=j:continue
                    dm=re.fullmatch(r'(2\.5|5|7\.5|10|12\.5|15)\s*mg',rr[0])
                    m=re.fullmatch(r'([\d,]+)\s*엔',rr[j])
                    if dm and m:monthly[dm[1]]=int(m[1].replace(',',''))
        if set(monthly)!=expected or any(prices[d]!=3*monthly[d] for d in expected):return {},{},''
    return prices,proof,date

def rendered_html(url):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=['--no-sandbox'])
        try:
            page=browser.new_page()
            page.goto(url,wait_until='domcontentloaded',timeout=20000)
            page.wait_for_timeout(2500)
            for label in ['전체 가격표 보기','요금 보기']:
                try:
                    loc=page.get_by_text(label,exact=True)
                    if loc.count()==1 and loc.is_visible():loc.click(timeout=1500)
                except Exception:pass
            page.wait_for_timeout(1200)
            return page.content()
        finally:browser.close()
def self_test():
    s='<table><tr><th>용량</th><th>1개월</th><th>3개월 (12펜)</th></tr><tr><td>5.0mg</td><td>¥20,000</td><td>¥60,000</td></tr><tr><td>2.5mg + 5mg</td><td>¥10,000</td><td>¥40,000</td></tr></table>'
    assert table_prices(s,'https://example.com')[0]=={'5':60000}
    mirai='<p>미라이 메디컬 클리닉 여행자 2026년 11월 19일 공식 사이트 기준 12개</p><table><tr><th>용량</th><th>1개월 (4개)</th><th>3개월 (12개)</th></tr>'+''.join(f'<tr><td>{d}mg</td><td>10,000엔</td><td>{p:,}엔</td></tr>' for d,p in zip(DOSES[:4],(27000,51000,69000,87000)))+'</table>'
    p,e,date=official_article_prices(mirai,'https://md.mirai-medical.clinic/ko/tsushima/','mirai-medical-tokyo')
    assert p['10']==87000 and date=='2026-11-19' and e['10']['pens']==12
    slim='<p>업데이트 2026-11-20 약값만 세금 포함 4펜</p><table><tr><th>용량</th><th>2~5개월</th></tr>'+''.join(f'<tr><td>{d}mg</td><td>{p:,}엔</td></tr>' for d,p in zip(DOSES,(9800,17400,24400,34400,49400,59400)))+'</table><table><tr><th>용량</th><th>3개월 총액</th></tr>'+''.join(f'<tr><td>{d}mg</td><td>{p:,}엔</td></tr>' for d,p in zip(DOSES,(29400,52200,73200,103200,148200,178200)))+'</table>'
    assert official_article_prices(slim,'https://kr.slim-clinic.beauty/articles/mounjaro-price-period/','sururim-tenjin')[0]['15']==178200
    assert not official_article_prices(slim.replace('178,200','178,201'),'https://kr.slim-clinic.beauty/articles/mounjaro-price-period/','sururim-tenjin')[0]
if __name__=='__main__':self_test()
