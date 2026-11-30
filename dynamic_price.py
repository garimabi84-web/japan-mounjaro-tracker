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
if __name__=='__main__':self_test()
