"""Reviewed official layouts, and public treatment-plan price descriptions.
No purchase, authentication, or prescribing actions. Only explicit prices/units."""
import re
import requests
from datetime import date
from urllib.parse import urlsplit, urljoin
from bs4 import BeautifulSoup
from price_engine_v2 import norm

DOSES=('2.5','5','7.5','10','12.5','15')
SOURCES={
 'national-3ba16144280470':'digital-clinic.life',
 'found-3d7887e35db2':'mulbell.online',
 'national-16f3ddca8e8c5b':'midoriclinic.jp',
 'national-26965c7e8c382c':'miyazaki-ichoclinic.com',
 'found-4b057da3a3c6':'s-brainheart.com',
 'national-98760a47e1c99f':'do-s.ne.jp',
 'marugoto':'marugotoclinic.jp','lapis-tenjin':'tenjin.lapis-clinic.com',
 'national-096abc24df2cd7':'felizmedicalclinic.com',
 'national-802b7e457b42e5':'furusato-naika.com',
 'national-e57fb163c9070e':'harmo.clinic',
 'national-41d451dfa000ec':'ginan-skin-clinic.jp',
 'national-3b454e7b60d5ab':'yamauchiclinic.com',
 'national-6e7bb19eb643bf':'kty-clinic.com',
 'national-36c2f40a94c1b5':'reira-clinic.com',
 'national-7cbdccfa47a859':'kugayama-medical.clinic',
 'national-c42ded090a3d64':'ysclinic.jp',
 'national-95b2e4a7ebdd3a':'hiroodc.com',
 'national-d1a629b7ff2653':'umeda1010.com',
 'national-9c9cc51beac113':'metropolitan-clinic.com',
}
def host(u):return (urlsplit(u).hostname or '').removeprefix('www.')
def clean(s):return re.sub(r'\s+',' ',re.sub(r'[\u200b\u200c\u200d\ufeff]','',norm(s))).strip()
def yen(s,allow_bare=False):
    m=re.fullmatch(r'(?:¥\s*)?([\d,]+)\s*(?:円|円\s*\(税込\)|\(\s*税込\s*\))?',clean(s))
    if not m or not (allow_bare or re.search(r'¥|円',s)):return None
    v=int(m[1].replace(',',''))
    return v if v>0 else None
def dose(s):
    m=re.fullmatch(r'(?:マンジャロ\s*)?(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)\s*mg(?:\s*\(1本あたり\))?',clean(s),re.I)
    return m[1].removesuffix('.0') if m else None
def evidence(d,n,p,q,url,tax='세금 포함',kind='명시된 펜 단위'):
    return {'dose':d,'raw_yen':p,'pens':n,'equivalent_12':round(p*12/n),
            'quote':q,'source_url':url,'source_type':kind,'unit_label':kind,'method':'공식 원문 명시 수량·가격 검증','tax':tax}
def grid(table):
    # Expand HTML rowspan/colspan; never assume physical cell index is column index.
    carry={};out=[]
    for tr in table.select('tr'):
        row={};nextcarry={}
        for k,(v,left) in carry.items():
            row[k]=v
            if left>1:nextcarry[k]=(v,left-1)
        j=0
        for cell in tr.find_all(['td','th'],recursive=False):
            while j in row:j+=1
            try:n=min(20,max(1,int(cell.get('colspan',1))));r=min(50,max(1,int(cell.get('rowspan',1))))
            except ValueError:return []
            v=clean(cell.get_text(' ',strip=True))
            for k in range(j,j+n):
                if k in row:return []
                row[k]=v
                if r>1:nextcarry[k]=(v,r-1)
            j+=n
        if row:out.append([row.get(k,'') for k in range(max(row)+1)])
        carry=nextcarry
    return out


def layout_prices(soup,url,clinic):
    """Current reviewed layouts. Scope every amount to the drug and explicit
    pack, reject ambiguous rows instead of using a nearby unrelated price."""
    from price_engine_v2 import DOSE, BRAND, OTHER
    out={};bad=set()
    page=clean(soup.get_text(' ',strip=True))
    def add(d,n,raw,q,tax='세금 포함 여부는 병원 안내 확인'):
        if not d or not raw or not (1500<=raw<=900000):return
        e=evidence(d,n,raw,q,url,tax)
        if tax=='세전 가격에 소비세 10% 가산':e['equivalent_12']=round(round(raw*1.1)*12/n)
        if d in out and out[d]['pens']>n:return
        if d in out and out[d]['pens']==n and out[d]['equivalent_12']!=e['equivalent_12']:bad.add(d)
        out[d]=e
    def key(t):
        h=DOSE.search(t)
        return h[1].removesuffix('.0') if h else None
    for table in soup.select('table'):
        head=table.find_previous(['h1','h2','h3','h4','h5','h6'])
        title=clean(head.get_text(' ',strip=True)) if head else ''
        rows=grid(table)
        if not rows:continue
        if clinic=='national-41d451dfa000ec':
            if not title.startswith('マンジャロ') or OTHER.search(title):continue
            for i,h in enumerate(rows):
                if '通常' not in h or 'お試し' not in h:continue
                j=h.index('通常');current=None
                for row in rows[i+1:]:
                    if len(row)<=j:continue
                    d=key(row[0])
                    if d:current=d
                    n=re.fullmatch(r'(1|2|12)本',row[j-2]) if j>=2 else None
                    if n and current:
                        p=yen(row[j]);add(current,int(n[1]),p,f'{current}mg | {n[1]}本 | 通常 | {row[j]}')
        elif clinic in ('national-3b454e7b60d5ab','national-6e7bb19eb643bf'):
            if clinic=='national-3b454e7b60d5ab':
                if 'マンジャロの本数別薬剤価格' not in title:continue
            elif not re.fullmatch(r'マンジャロ\s*\(個別\)',title):continue
            for i,h in enumerate(rows):
                if '用量' not in h:continue
                cols=[j for j,v in enumerate(h) if re.fullmatch(r'4本\s*\(\s*(?:4週(?:間)?|1[ヶヵかカ]?月)\s*\)',v)]
                if len(cols)!=1:continue
                j=cols[0]
                for row in rows[i+1:]:
                    if len(row)<=j or '初回' in row[0]:continue
                    d=key(row[0]);p=yen(row[j])
                    if d and len(list(DOSE.finditer(row[0])))==1 and (d!='2.5' or clinic!='national-3b454e7b60d5ab' or '2回目以降' in row[0]):
                        add(d,4,p,' | '.join([row[0],h[j],row[j]]))
        elif clinic=='national-36c2f40a94c1b5':
            if not BRAND.search(title) or OTHER.search(title):continue
            for row in rows:
                if len(row)!=2 or not BRAND.search(row[0]):continue
                m=re.fullmatch(r'1本\s*¥\s*([\d,]+)\s*\(2本[〜～~]購入可\)',row[1])
                if m:add(key(row[0]),1,int(m[1].replace(',','')),row[0]+' | 1本 ¥'+m[1])
        elif clinic=='national-7cbdccfa47a859':
            for row in rows:
                if len(row)!=2 or not BRAND.search(row[0]) or OTHER.search(row[0]):continue
                m=re.search(r'4本入り\)\s*([\d,]+)円\s*[〜～~]\s*12[ヶヵかカ]?月分\s*\([^)]*48本入り\)\s*([\d,]+)円',row[1])
                if m and int(m[1].replace(',',''))*12==int(m[2].replace(',','')):add(key(row[0]),4,int(m[1].replace(',','')),row[0]+' | 4本 '+m[1]+'円','세금 포함')
        elif clinic=='national-95b2e4a7ebdd3a':
            for row in rows:
                for cell in row:
                    for m in re.finditer(r'マンジャロ\s*(2\.5|5(?:\.0)?|7\.5|10|12\.5|15)\s*mg\s*\(\s*1[ヶヵかカ]?月分\s*4本[^)]*\)\s*([\d,]+)円\s*\(税込\)',cell):
                        add(m[1].removesuffix('.0'),4,int(m[2].replace(',','')),m[0],'세금 포함')
        elif clinic=='national-c42ded090a3d64':
            for row in rows:
                for cell in row:
                    for m in re.finditer(r'マンジャロ\s*(2\.5|5(?:\.0)?|7\.5|10|12\.5|15)\s*mg\s*4本\s*\(1[ヶヵかカ]?月分\)\s*([\d,]+)円',cell):
                        add(m[1].removesuffix('.0'),4,int(m[2].replace(',','')),m[0],'세금 포함' if '価格は全て税込' in page else '세금 포함 여부는 병원 안내 확인')
                if len(row)>=2:
                    m=re.fullmatch(r'マンジャロ\s*(2\.5|5(?:\.0)?|7\.5|10|12\.5|15)\s*mg\s*4本\s*\(1[ヶヵかカ]?月分\)',row[-2])
                    p=yen(row[-1])
                    if m and p:add(m[1].removesuffix('.0'),4,p,' | '.join(row[-2:]),'세금 포함' if '価格は全て税込' in page else '세금 포함 여부는 병원 안내 확인')
        elif clinic=='national-9c9cc51beac113':
            prev=table.find_previous(['p','h1','h2','h3','h4','h5','h6'])
            label=clean(prev.get_text(' ',strip=True)) if prev else ''
            if not label.startswith('マンジャロ') or OTHER.search(label):continue
            for row in rows:
                if len(row)!=2:continue
                m=re.fullmatch(r'1本\s*¥\s*([\d,]+)\s*\+\s*税',row[1])
                if m:add(dose(row[0]),1,int(m[1].replace(',','')),' | '.join(row),'세전 가격에 소비세 10% 가산')
    if clinic=='national-d1a629b7ff2653':
        for node in soup.select('li,dl,tr'):
            t=clean(node.get_text(' ',strip=True))
            m=re.fullmatch(r'マンジャロ\s*(2\.5|5(?:\.0)?|7\.5|10|12\.5|15)\s*mg\s*1本\s*[\d,]+円\s*\(税抜\)\s*4本\s*([\d,]+)円\s*\(税抜\)',t)
            if m:add(m[1].removesuffix('.0'),4,int(m[2].replace(',','')),m[1]+'mg | 4本 '+m[2]+'円(税抜)','세전 가격에 소비세 10% 가산')
    proof={d:e for d,e in out.items() if d not in bad}
    return {d:e['equivalent_12'] for d,e in proof.items()},proof,''


def rechecked_layout(soup,url,clinic):
    """Explicit current official fee layouts, including split cells and line breaks."""
    out={};bad=set()
    def add(d,n,raw,q,tax='세금 포함 여부는 병원 안내 확인'):
        d=d.removesuffix('.0')
        e=evidence(d,n,raw,q,url,tax)
        if tax=='세전 가격에 소비세 10% 가산':
            e['equivalent_12']=round(round(raw*1.1)*12/n)
        if d in out and out[d]['equivalent_12']!=e['equivalent_12']:bad.add(d)
        out[d]=e
    ds=r'(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)'
    page=clean(soup.get_text(' ',strip=True))
    if clinic=='found-4b057da3a3c6':
        for row in soup.select('tr'):
            t=clean(row.get_text(' ',strip=True))
            m=re.fullmatch(r'マンジャロ\s*'+ds+r'\s*mg\s*4本\s*4週間分\s*([\d,]+)円',t)
            if m:add(m[1],4,int(m[2].replace(',','')),f'{m[1]}mg | 4本 | {m[2]}円','세금 포함' if 'いずれも税込み' in page else '세금 포함 여부는 병원 안내 확인')
    elif clinic=='national-98760a47e1c99f':
        if 'マンジャロ' not in page:return {},{}
        for table in soup.select('table'):
            for row in grid(table):
                if len(row)!=3:continue
                d=re.match(ds+r'\s*mg(?:\s|$)',row[0])
                if not d:continue
                if not re.fullmatch(r'1本\s*\(約1週間分\)\s*4本\s*\(約1ヶ月分\)',row[1]):continue
                m=re.fullmatch(r'¥\s*([\d,]+)\s*¥\s*([\d,]+)',row[2])
                if m:add(d[1],4,int(m[2].replace(',','')),f'{d[1]}mg | 4本 | ¥{m[2]}')
    elif clinic=='national-d1a629b7ff2653':
        for m in re.finditer(r'マンジャロ\s*'+ds+r'\s*mg\s*1本\s*[\d,]+円\s*\(税抜\)\s*4本\s*([\d,]+)円\s*\(税抜\)',page):
            add(m[1],4,int(m[2].replace(',','')),f'{m[1]}mg | 4本 | {m[2]}円(税抜)','세전 가격에 소비세 10% 가산')
    elif clinic=='national-9c9cc51beac113':
        for block in re.finditer(r'マンジャロ\s*[・.]+\s*週1回自己注射\s*(.*?)(?=ウゴービ|ビクトーザ|リベルサス|$)',page):
            for m in re.finditer(ds+r'\s*mg\s*1本\s*¥\s*([\d,]+)\s*\+\s*税',block[1]):
                add(m[1],1,int(m[2].replace(',','')),m[0],'세전 가격에 소비세 10% 가산')
    elif clinic=='national-096abc24df2cd7':
        for m in re.finditer(r'マンジャロ\s*'+ds+r'\s*mg\s*1本\s*([\d,]+)円\s*\(週1回注射\)',page):
            add(m[1],1,int(m[2].replace(',','')),m[0])
    elif clinic in ('found-3d7887e35db2','national-16f3ddca8e8c5b','national-3ba16144280470','national-26965c7e8c382c'):
        for table in soup.select('table'):
            rows=grid(table)
            head=table.find_previous(['h1','h2','h3','h4','h5','h6'])
            title=clean(head.get_text(' ',strip=True)) if head else ''
            if clinic=='national-26965c7e8c382c':
                for row in rows:
                    if len(row)<2 or not row[0].startswith('マンジャロ'):continue
                    for m in re.finditer(ds+r'\s*mg\s*\(4週(?:間)?分\)\s*([\d,]+)円\s*\(税込\)',row[1]):
                        add(m[1],4,int(m[2].replace(',','')),m[0],'세금 포함')
                continue
            for i,h in enumerate(rows):
                if clinic=='found-3d7887e35db2':
                    cols=[j for j,v in enumerate(h) if re.fullmatch(r'12本\s*\(3ヶ月分\)',v)]
                    n=12
                elif clinic=='national-16f3ddca8e8c5b':
                    if title!='マンジャロ':continue
                    cols=[j for j,v in enumerate(h) if re.fullmatch(r'価格\s*\(1本あたり\)',v)]
                    n=1
                else:
                    if title!='マンジャロ':continue
                    cols=[j for j,v in enumerate(h) if v=='3ヶ月定期']
                    n=12
                if len(cols)!=1:continue
                j=cols[0]
                for row in rows[i+1:]:
                    if len(row)<=j or j==0:continue
                    label=row[0]
                    if clinic=='found-3d7887e35db2' and not label.startswith('マンジャロ'):continue
                    d=re.fullmatch(r'(?:マンジャロ\s*)?'+ds+r'\s*mg',label)
                    if not d:continue
                    if clinic=='national-3ba16144280470':
                        m=re.fullmatch(r'([\d,]+)円/月\s*\(税込([\d,]+)円/月\)\s*合計([\d,]+)円',row[j])
                        if not m:continue
                        pre,month,total=(int(x.replace(',','')) for x in m.groups())
                        if round(pre*1.1)!=month or month*3!=total:continue
                        add(d[1],12,total,f'{d[1]}mg | 3ヶ月定期 | 合計{total:,}円(税込)','세금 포함')
                    else:
                        m=re.fullmatch(r'([\d,]+)円\s*(?:\(\s*税込\s*([\d,]+)円\s*\)|([\d,]+)円\s*\(税込\))',row[j])
                        if not m:continue
                        pre=int(m[1].replace(',',''));total=int((m[2] or m[3]).replace(',',''))
                        if round(pre*1.1)!=total:continue
                        add(d[1],n,total,f'{d[1]}mg | {n}本 | {total:,}円(税込)','세금 포함')
    proof={d:e for d,e in out.items() if d not in bad}
    return {d:e['equivalent_12'] for d,e in proof.items()},proof

def reviewed_table(html,url,clinic,at):
    if host(url)!=SOURCES.get(clinic):return {},{},''
    soup=BeautifulSoup(html,'html.parser');page=clean(soup.get_text(' ',strip=True))
    if clinic in ('found-4b057da3a3c6','national-98760a47e1c99f','national-d1a629b7ff2653','national-9c9cc51beac113','national-096abc24df2cd7','national-3ba16144280470','found-3d7887e35db2','national-16f3ddca8e8c5b','national-26965c7e8c382c'):
        p,e=rechecked_layout(soup,url,clinic)
        if p:return p,e,''
    if clinic in ["national-41d451dfa000ec","national-3b454e7b60d5ab","national-6e7bb19eb643bf","national-36c2f40a94c1b5","national-7cbdccfa47a859","national-c42ded090a3d64","national-95b2e4a7ebdd3a","national-d1a629b7ff2653","national-9c9cc51beac113"]:return layout_prices(soup,url,clinic)
    found={};conflicts=set();effective=''
    def add(d,n,p,quote,tax='세금 포함',kind='명시된 펜 단위'):
        if not d or not p:return
        e=evidence(d,n,p,quote,url,tax,kind)
        if d in found:
            if found[d]['pens']>n:return
            if found[d]['pens']==n and found[d]['equivalent_12']!=e['equivalent_12']:conflicts.add(d)
        found[d]=e
    if clinic=='national-096abc24df2cd7':
        for node in soup.select('p,li'):
            t=clean(node.get_text(' ',strip=True))
            m=re.fullmatch(r'マンジャロ\s*(2\.5|5|7\.5|10|12\.5|15)\s*mg\s*1本\s*([\d,]+)円(?:\s*\(週1回注射\))?',t)
            if m:add(m[1],1,int(m[2].replace(',','')),t,'세금 포함 여부는 병원 안내 확인')
    if clinic=='lapis-tenjin':
        dm=re.search(r'(?:新料金適用日|料金改定日|新料金適用開始日)\s*[:：]?\s*(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日',page)
        unit=bool(re.search(r'4\s*本\s*(?:/|\()\s*4\s*週(?:間)?分\)?',page))
        if not dm or 'マンジャロ' not in page or '税込' not in page or not unit:return {},{},''
        day=date(*map(int,dm.groups()))
        if day>date.fromisoformat(at[:10]):return {},{},''
        effective=day.isoformat()
    if clinic=='marugoto':
        dm=re.search(r'マンジャロ料金表\s*\(\s*(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日改定\s*\)',page)
        if not dm or not re.search(r'全て診察料・送料・税込み',page) or '単位:円' not in page:return {},{},''
        day=date(*map(int,dm.groups()))
        if day>date.fromisoformat(at[:10]):return {},{},''
        effective=day.isoformat()
    for table in soup.select('table'):
        rows=grid(table)
        if not rows:continue
        if clinic=='marugoto':
            for i,h in enumerate(rows):
                ix=[j for j,v in enumerate(h) if re.fullmatch(r'3\s*ヶ?月\s*\(\s*12本\s*\)',v)]
                if len(ix)!=1:continue
                j=ix[0]
                for row in rows[i+1:]:
                    if len(row)<=j:continue
                    d=dose(row[0]);p=yen(row[j],True)
                    if d and p:add(d,12,p,' | '.join([row[0],h[j],row[j]+'円']),'세금 포함','진료·배송 포함 공식 총액')
        elif clinic=='lapis-tenjin':
            for i,h in enumerate(rows):
                ix=[j for j,v in enumerate(h) if v==f'{day.month}月{day.day}日以降']
                if not ix and not any(re.search(r'改定前|旧料金|旧価格',v) for v in h):
                    if not re.search(r'現在の料金|現行料金',page):continue
                    ix=[j for j,v in enumerate(h) if re.fullmatch(r'(?:料金|価格)\s*\(\s*税込\s*\)',v)]
                    if not any(v=='用量' for v in h):continue
                if len(ix)!=1:continue
                j=ix[0]
                for row in rows[i+1:]:
                    if len(row)>j:
                        d=dose(row[0]);p=yen(row[j])
                        if d and p:add(d,4,p,' | '.join([row[0],'4本/4週間分',h[j],row[j]]))
        elif clinic=='national-802b7e457b42e5':
            for i,h in enumerate(rows):
                if len(h)<3 or '1本あたりの価格' not in h[1] or not re.search(r'マンジャロ4本と診察料\s*1000円込',h[2]):continue
                for row in rows[i+1:]:
                    if len(row)<3:continue
                    d=dose(row[0]);m=re.fullmatch(r'1本\s*([\d,]+)円',row[1]);total=yen(row[2])
                    if d and m and total==4*int(m[1].replace(',',''))+1000:
                        add(d,1,int(m[1].replace(',','')),' | '.join(row[:2]))
        elif clinic=='national-e57fb163c9070e':
            # Explicit Mounjaro-only line and subsequent same-dose pack rows.
            # Combined Mounjaro/Wegovy rows are not independently attributable.
            current=None
            for row in rows:
                if len(row)<3:continue
                t=' | '.join(row)
                if re.search(r'ウゴービ|ゼップバウンド|リベルサス|オゼンピック',t):
                    current=None;continue
                for j,v in enumerate(row[:-1]):
                    m=re.fullmatch(r'(マンジャロ\s*)?(2\.5|5(?:\.0)?|7\.5|10|12\.5|15)\s*mg\s*/\s*(1|2|4)本',v)
                    if not m:continue
                    d=m[2].removesuffix('.0')
                    if m[1]:current=d
                    if current!=d:continue
                    p=yen(row[j+1]);n=int(m[3])
                    if p and n>1:
                        check=re.search(r'1本あたり\s*([\d,]+)円',t)
                        if not check or int(check[1].replace(',',''))*n!=p:continue
                    if p:add(d,n,p,'マンジャロ '+v.replace('マンジャロ','').strip()+' | '+row[j+1])
                if not re.search(r'mg\s*/\s*(?:1|2|4)本',t):current=None
    proof={d:e for d,e in found.items() if d not in conflicts}
    return {d:e['equivalent_12'] for d,e in proof.items()},proof,effective

PLAN_LIST={'origami':'https://origami-clinic.com/collections/mounjaro-zepbound',
           'mt-diet':'https://mt-diet-clinic.com/shop/products'}
def plan_page(html,url):
    soup=BeautifulSoup(html,'html.parser')
    headings=soup.select('h1')
    for h in headings:
        title=clean(h.get_text(' ',strip=True))
        m=re.fullmatch(r'マンジャロ\s*(3ヶ月分\s*)?[\[【〖]\s*(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)mg\s*[\]】〗]',title)
        if not m:continue
        d=m[2].removesuffix('.0');n=12 if m[1] else 4
        # Only read the bounded header-to-capacity region. Do not use later
        # subscription/optional-service rates or unrelated drug prices.
        tail=clean(soup.get_text(' ',strip=True)).split(title,1)[-1][:700]
        cap=re.search(r'容量について\s*([13])ヶ?月分\s*\(\s*(4|12)本\s*\)\s*のお値段となります',tail)
        if not cap or int(cap[2])!=n or int(cap[1])*4!=n:continue
        before=tail[:cap.start()]
        # A page title can appear in image alt text before the true H1; still
        # require exactly one tax-included price in the short region.
        raw=re.findall(r'¥\s*([\d,]+)\s*\(\s*税込\s*\)|\(\s*税込価格\s*¥\s*([\d,]+)\s*\)',before)
        values={int((a or b).replace(',','')) for a,b in raw}
        if len(values)!=1:continue
        p=next(iter(values))
        if p>0:return evidence(d,n,p,f'{title} | {n}本 | ¥{p:,} (税込)',url)
    return None

def treatment_prices(clinic):
    src=PLAN_LIST.get(clinic)
    if not src:return {},{}
    session=requests.Session()
    session.headers.update({'User-Agent':'Clinic price verification/1.0','Accept-Language':'ja'})
    found={};conflicts=set()
    try:
        r=session.get(src,timeout=(5,12));r.raise_for_status()
        if host(r.url)!=host(src):return {},{}
        links=set()
        if clinic=='mt-diet':
            links={urljoin(src,f'/shop/products/CM000{i}') for i in range(1,7)}
        else:
            for a in BeautifulSoup(r.content,'html.parser').select('a[href]'):
                u=urljoin(r.url,a['href'])
                if host(u)!=host(src) or not urlsplit(u).path.startswith('/products/'):continue
                label=clean(a.get_text(' ',strip=True))
                if re.fullmatch(r'マンジャロ\s*(?:3ヶ月分\s*)?[\[【〖]\s*(?:2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)mg\s*[\]】〗]',label):
                    links.add(u.split('?')[0])
        for u in sorted(links)[:12]:
            try:
                r=session.get(u,timeout=(4,10));r.raise_for_status()
                if host(r.url)!=host(src):continue
                ev=plan_page(r.content,r.url)
                if not ev:continue
                d=ev['dose']
                if d in found and found[d]['pens']>ev['pens']:continue
                if d in found and found[d]['pens']==ev['pens'] and found[d]['raw_yen']!=ev['raw_yen']:conflicts.add(d)
                found[d]=ev
            except requests.RequestException:continue
    except requests.RequestException:pass
    finally:session.close()
    proof={d:e for d,e in found.items() if d not in conflicts}
    return {d:e['equivalent_12'] for d,e in proof.items()},proof

def self_test():
    h='<h3>マンジャロ</h3><table><tr><th>用量</th><th>3ヶ月定期</th></tr><tr><td>5mg</td><td>47,310円/月<br>(税込52,041円/月)<br>合計156,123円</td></tr></table>'
    assert reviewed_table(h,'https://digital-clinic.life/online/diet/','national-3ba16144280470','2026-12-03')[0]=={'5':156123}
    assert not reviewed_table(h.replace('156,123','156,124'),'https://digital-clinic.life/online/diet/','national-3ba16144280470','2026-12-03')[0]
    h='<table><tr><th></th><th>4本(1ヶ月分)</th><th>12本(3ヶ月分)</th></tr><tr><td>マンジャロ<br>5mg</td><td>25,200円<br>27,720円(税込)</td><td>68,400円<br>75,240円(税込)</td></tr></table>'
    assert reviewed_table(h,'https://mulbell.online/medical-diet/mounjaro/','found-3d7887e35db2','2026-12-03')[0]=={'5':75240}
    h='<h4>マンジャロ</h4><table><tr><th></th><th>価格（1本あたり）</th></tr><tr><td>5.0mg</td><td>11,000円<br>（税込12,100円）</td></tr></table>'
    assert reviewed_table(h,'https://midoriclinic.jp/price/','national-16f3ddca8e8c5b','2026-12-03')[0]=={'5':145200}
    h='<table><tr><td>マンジャロ（GIP/GLP-1受容体作動薬）</td><td>2.5mg（4週分）15,000円（税込）<br>5mg（4週分）30,000円（税込）</td><td>説明</td></tr></table>'
    assert reviewed_table(h,'https://miyazaki-ichoclinic.com/other_menu/','national-26965c7e8c382c','2026-12-03')[0]=={'2.5':45000,'5':90000}
    h='<h3>医療ダイエット</h3><div>マンジャロ<br>5㎎<br>1本 9,000円（税抜）<br>4本 34,000円（税抜）</div>'
    assert reviewed_table(h,'https://umeda1010.com/items.html','national-d1a629b7ff2653','2026-12-03')[0]=={'5':112200}
    h='<p>マンジャロ・・・週1回自己注射</p><table><tr><td>5mg</td><td>1本￥9,600＋税</td></tr></table><p>ウゴービ</p><p>5mg 1本￥3,000＋税</p>'
    assert reviewed_table(h,'https://www.metropolitan-clinic.com/price/','national-9c9cc51beac113','2026-12-03')[0]=={'5':126720}
    h='<div>マンジャロ2.5mg 1本　9,900円（週1回注射）&#8203;</div>'
    assert reviewed_table(h,'https://www.felizmedicalclinic.com/general-8','national-096abc24df2cd7','2026-12-03')[0]=={'2.5':118800}
    h='<table><tr><td>マンジャロ5mg4本　4週間分</td><td>35000円</td></tr></table>'
    assert reviewed_table(h,'https://s-brainheart.com/マンジャロ','found-4b057da3a3c6','2026-12-03')[0]=={'5':105000}
    h='<h1>マンジャロ</h1><table><tr><td>5mg ※2.5mgを3ヶ月以上使用された方のみ処方可</td><td>1本（約1週間分）<br>4本（約1ヶ月分）</td><td>￥22,000<br>￥49,500</td></tr></table>'
    assert reviewed_table(h,'https://www.do-s.ne.jp/procedures/mounjaro/','national-98760a47e1c99f','2026-12-03')[0]=={'5':148500}
    g='<h3>ゼップバウンド（マンジャロと同成分）</h3><table><tr><td>2.5mg</td><td>12本</td><td>46,200円</td></tr></table><h3>マンジャロ（糖尿病治療薬）</h3><table><tr><th colspan="2"></th><th>お試し</th><th>通常</th></tr><tr><td rowspan="2">2.5mg</td><td>1本</td><td>3,700円</td><td>4,000円</td></tr><tr><td>12本</td><td>−</td><td>44,400円</td></tr></table>'
    assert reviewed_table(g,'https://ginan-skin-clinic.jp/price/','national-41d451dfa000ec','2026-12-03')[0]=={'2.5':44400}
    y='<h3>マンジャロの本数別薬剤価格</h3><table><tr><th>用量</th><th>4本（4週間）</th></tr><tr><td>2.5mg（初回）</td><td>13,800円</td></tr><tr><td>2.5mg（2回目以降）</td><td>15,800円</td></tr></table>'
    assert reviewed_table(y,'https://yamauchiclinic.com/mounjaro/','national-3b454e7b60d5ab','2026-12-03')[0]=={'2.5':47400}
    hagi='<h4>マンジャロ（個別）</h4><table><tr><th>用量</th><th>4本（1ヶ月）</th></tr><tr><td>5.0mg</td><td>33,000円</td></tr></table><h4>初診時パック料金</h4><p>マンジャロ5mg 4本 40,000円</p>'
    assert reviewed_table(hagi,'https://kty-clinic.com/price/','national-6e7bb19eb643bf','2026-12-03')[0]=={'5':99000}

    h='<h2>マンジャロ料金表</h2><p>(2026年8月1日改定) ※ 全て診察料・送料・税込みです。(単位：円／端数切り上げ)</p><table><tr><th></th><th>4本</th><th>3ヶ月(12本)</th></tr><tr><td rowspan="2">5mg (1本あたり)</td><td>18,500</td><td>51,500</td></tr><tr><td>(4,625)</td><td>(4,291)</td></tr></table>'
    assert reviewed_table(h,'https://marugotoclinic.jp/beauty.html','marugoto','2026-11-30')[0]=={'5':51500}
    assert not reviewed_table(h.replace('12本','4本'),'https://marugotoclinic.jp/beauty.html','marugoto','2026-11-30')[0]
    h='<p>新料金適用日 2026年9月1日 マンジャロ 表示価格はすべて税込・4本／4週間分です</p><table><tr><th>用量</th><th>改定前</th><th>9月1日以降</th></tr><tr><td>5 mg</td><td>22,000円</td><td>21,000円</td></tr></table>'
    assert reviewed_table(h,'https://tenjin.lapis-clinic.com/news/3665/','lapis-tenjin','2026-11-30')[0]=={'5':63000}
    assert not reviewed_table(h,'https://tenjin.lapis-clinic.com/news/3665/','lapis-tenjin','2026-08-30')[0]
    new='<p>料金改定日 2026年9月1日 現在の料金は、次のとおりです。表示価格はすべて税込で、4本（4週分）あたりの金額です。使う薬剤は、マンジャロです。</p><table><tr><th>用量</th><th>料金（税込）</th></tr><tr><td>5mg</td><td>21,000円</td></tr></table>'
    assert reviewed_table(new,'https://tenjin.lapis-clinic.com/news/medical-diet-price-revision-2026-09/','lapis-tenjin','2026-12-03')[0]=={'5':63000}
    assert not reviewed_table(new.replace('4本','1本'),'https://tenjin.lapis-clinic.com/news/3665/','lapis-tenjin','2026-12-03')[0]
    h='<h1>マンジャロ 〖5.0mg〗</h1><p>販売価格 ¥26,364 (税込価格¥29,000)</p><p>容量について 1ヶ月分（4本）のお値段となります。</p>'
    assert plan_page(h,'https://example.com')['equivalent_12']==87000
    assert not plan_page(h.replace('4本','12本'),'https://example.com')
    h='<h1>マンジャロ 3ヶ月分 〖5.0mg〗</h1><p>¥69,000 (税込)</p><p>容量について 3ヶ月分（12本）のお値段となります。</p>'
    assert plan_page(h,'https://example.com')['equivalent_12']==69000
    h='<table><tr><th>種類</th><th>1本あたりの価格（税込）</th><th>１月あたりの費用（マンジャロ4本と診察料1000円込）</th></tr><tr><td>マンジャロ 5mg</td><td>1本 5,750円</td><td>24,000円（税込）</td></tr></table>'
    assert reviewed_table(h,'https://furusato-naika.com/menu/diet.html','national-802b7e457b42e5','2026-11-30')[0]=={'5':69000}
if __name__=='__main__':self_test()
