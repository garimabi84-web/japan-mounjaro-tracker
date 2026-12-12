"""Price layouts with explicit product, pack, and amount labels."""
import re
import unicodedata
from bs4 import BeautifulSoup
from price_engine_v2 import norm, BRAND, OTHER, DOSE
from price_integrity import DOSES

def clean(s):return re.sub(r'\s+',' ',re.sub(r'[\u200b\u200c\u200d\ufeff]','',norm(s))).strip()
def yen(s,allow_bare=False):
    m=re.fullmatch(r'(?:¥\s*)?([\d,]+)\s*(?:円|円\s*\(税込\)|\(\s*税込\s*\))?',clean(s))
    if not m or not (allow_bare or re.search(r'¥|円',s)):return None
    if not re.fullmatch(r'\d+|\d{1,3}(?:,\d{3})+',m[1]):return None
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


def month_column_contains(label, months=3):
    """A period label, not a pack size or a monthly subscription rate."""
    label=unicodedata.normalize('NFKC',re.sub(r'\s+','',label))
    m=re.fullmatch(r'(\d+)(?:[ヶヵかカ]?月分?)?[〜～~–−-](\d+)[ヶヵかカ]?月分?',label)
    if m:return 1<=int(m[1])<=months<=int(m[2])<=24
    m=re.fullmatch(r'(\d+)[ヶヵかカ]?月分?',label)
    return bool(m and int(m[1])==months)

def route_prices(html,url,mode):
    """Two independently scoped route tables with exactly one monthly-rate column covering month three."""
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
    target={'온라인':'online','방문':'visit'}.get(mode)
    if not {'visit','online'}<=set(groups):return {},{}
    return groups.get(target,({},{}))


def shipping_breakdown(html,url):
    """Validate both the four-pen drug-only amount and 12-pen total minus shipping."""
    text=unicodedata.normalize('NFKC',' '.join(BeautifulSoup(html,'html.parser').stripped_strings))
    text=re.sub(r'\s+',' ',text)
    date=re.search(r'(20\d{2})년\s*(\d{1,2})월\s*(\d{1,2})일\s*신규\s*예약분부터',text)
    effective=f'{int(date[1]):04d}-{int(date[2]):02d}-{int(date[3]):02d}' if date else ''
    prices={};proof={}
    for d in DOSES:
        pat=(r'4\s*개\s*/\s*'+re.escape(d)+r'\s*mg\s*[×x]\s*4\s*¥\s*([\d,]+)'
             r'\s*약\s*¥\s*([\d,]+)\s*\+\s*배송료\s*¥\s*([\d,]+)')
        matches=list(re.finditer(pat,text,re.I))
        if not matches:continue
        if len(matches)!=1:return None
        m=matches[0]; total,drug,shipping=[int(x.replace(',','')) for x in m.groups()]
        if total!=drug+shipping or drug<=0 or shipping<0:return None
        p=re.search(r'12\s*개\s*/\s*'+re.escape(d)+r'\s*mg\s*[×x]\s*12\s*¥\s*([\d,]+)',text[m.end():m.end()+1200],re.I)
        if not p or int(p[1].replace(',',''))!=3*drug+shipping:return None
        prices[d]=3*drug
        proof[d]={'dose':d,'raw_yen':drug,'pens':4,'equivalent_12':3*drug,
                  'quote':m[0],'tax':'税込','source_url':url,'source_type':'4펜 약값',
                  'unit_label':'4펜 약값','method':'4펜 약값과 12펜 배송포함 총액 교차검증'}
    return prices,proof,effective


def branded_pack_rows(html,url):
    """Explicit Korean in-clinic 4-pen rows; do not mix online plans or fees."""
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
    return prices,proof


def column_price_tables(html,url):
    """Verify explicit product-specific columns or dosage-specific package totals."""
    from price_engine_v2 import norm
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
        if rows[0]==['プラン','本数','総額(税込)','1ヶ月あたり(税込)']:
            section=table.find_previous('h2')
            heading=table.find_previous('h3')
            if not section or not heading:continue
            container=section.parent
            if not BRAND.search(clean(container.get_text(' ',strip=True))) and not any(re.search(r'mounjaro|manjaro',img.get('src','')+' '+img.get('alt',''),re.I) for img in (table.parent.parent or table.parent).select('img')):continue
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
        else:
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


def scoped_structured_prices(html,url,mode,at):
    """Read labelled package totals, per-pen cross-checks and route-specific charges."""
    from urllib.parse import urlsplit
    from datetime import date
    soup=BeautifulSoup(html,'html.parser')
    text=norm(soup.get_text(' ',strip=True))
    if not BRAND.search(text):return {},{}
    dm=re.search(r'(20\d{2})年(\d{1,2})月(\d{1,2})日より料金を改定',text)
    if dm and date(*map(int,dm.groups()))>date.fromisoformat(at[:10]):return {},{}
    found={}
    def add(d,n,p,quote,tax='세금 포함'):
        if p<=0:return
        v=round(12*p/n)
        ev={'dose':d,'raw_yen':p,'pens':n,'equivalent_12':v,'quote':quote,'source_url':url,'source_type':f'{n}펜 약값','unit_label':f'{n}펜 약값','method':'명시된 약값 열·수량 확인','tax':tax}
        # Prefer directly available 12-pen plan to smaller-package extrapolation.
        if d not in found or n>found[d][1]['pens']:found[d]=(v,ev)
        elif n==found[d][1]['pens'] and v!=found[d][0]:found[d]=(None,ev)
    def yen(s):
        m=re.fullmatch(r'\s*(?:¥\s*)?([\d,]+)\s*(?:円|엔)?\s*(?:\(税込\))?\s*',s)
        return int(m[1].replace(',','')) if m and re.search(r'¥|円|엔',s) else None
    # Explicitly branded single-line entries in the current fee section.
    for m in re.finditer(r'マンジャロ\s*(2\.5|5(?:\.0)?|7\.5|10|12\.5|15)\s*mg\s*\(\s*4本\s*[=＝]\s*4週間分\s*\)\s*([\d,]+)\s*円',text):
        add(m[1].removesuffix('.0'),4,int(m[2].replace(',','')),m[0],'세금 포함 여부는 병원 안내 확인')
    # Two price lines are in the same dosage block, with explicit 1/4-pen labels.
    for m in re.finditer(r'マンジャロ\s*(2\.5|5|7\.5|10|12\.5|15)\s*mg\s*1本\s*4本\s*\(1月分\)\s*([\d,]+)円\s*\(税込\)\s*([\d,]+)円\s*\(税込\)',text):
        add(m[1],4,int(m[3].replace(',','')),f'マンジャロ {m[1]}mg | 4本(1月分) | {m[3]}円(税込)')
    for table in soup.select('table'):
        rows=[[norm(c.get_text(' ',strip=True)) for c in tr.find_all(['th','td'],recursive=False)] for tr in table.select('tr')]
        rows=[r for r in rows if r]
        if not rows:continue
        header=rows[0]
        before=table.find_previous(['h1','h2','h3','h4','h5'])
        heading=norm(before.get_text(' ',strip=True)) if before else ''
        for row in rows[1:]:
            matches=list(DOSE.finditer(row[0]))
            if len(matches)!=1:continue
            d=str(float(matches[0][1])).removesuffix('.0')
            if OTHER.search(row[0]) or not (BRAND.search(row[0]+' '+heading) or
                (mode in ('방문','온라인') and BRAND.search(clean(soup.title.get_text()) if soup.title else '')) or
                (dm and BRAND.search(clean(soup.h1.get_text()) if soup.h1 else ''))):
                continue
            for j,cell in enumerate(row[1:],1):
                if j>=len(header):continue
                lab=header[j]; n=0; raw=None
                if re.fullmatch(r'お薬代\s*\(12本\)',lab):
                    m=re.fullmatch(r'(?:お薬代\s*\(12本\)\s*)?([\d,]+)円',cell)
                    unit=re.search(r'1本\s*([\d,]+)円',row[0])
                    if m and unit and int(m[1].replace(',',''))==12*int(unit[1].replace(',','')):
                        n=12;raw=int(m[1].replace(',',''))
                        # Verify route-specific payment columns against the same drug-only amount.
                        def route_amount(label):
                            if header.count(label)!=1:return None
                            k=header.index(label)
                            if k>=len(row):return None
                            v=re.fullmatch(re.escape(label)+r'\s*([\d,]+)円|([\d,]+)円',row[k])
                            return int((v[1] or v[2]).replace(',','')) if v else None
                        visit,online=route_amount('来院'),route_amount('オンライン')
                        if visit is None or online is None or not raw<=visit<=online:
                            continue
                        add(d,n,raw,' | '.join([d+'mg',lab,cell]))
                        found[d][1]['full_quote']=' | '.join(row)
                        found[d][1].update({'visit_total_yen':visit,'online_total_yen':online,'route_total_yen':online if mode=='온라인' else visit})
                        continue
                elif lab=='改定後':
                    pack=re.fullmatch(r'(?:1ヶ月\s*\(4本\)|3ヶ月\s*\(12本\))',heading)
                    if pack:
                        n=4 if heading.startswith('1') else 12
                        raw=yen(cell)
                        if not raw and n==12:
                            m=re.fullmatch(r'([\d,]+)円\s*\(1ヶ月あたり\s*([\d,]+)円\)',cell)
                            if m and int(m[1].replace(',',''))==3*int(m[2].replace(',','')):raw=int(m[1].replace(',',''))
                elif re.search(r'6箱セット\s*\(12本\)',lab):
                    m=re.fullmatch(r'¥\s*([\d,]+)\s*¥\s*([\d,]+)\s*/\s*本',cell)
                    if m:
                        total=int(m[1].replace(',','')); unit=int(m[2].replace(',',''))
                        if abs(total/12-unit)<1.01:n=12;raw=total
                elif lab=='3개월 약값' and len(header)>=4 and '배송 포함 총액' in header:
                    raw=yen(cell)
                    if raw and BRAND.search(row[0]) and not OTHER.search(row[0]) and all(yen(v) and yen(v)>=raw for v in row[2:4]):n=12
                    else:raw=None
                if raw and n:
                    quote=f'{d}mg | {n}本 | {raw:,}円 (약값; {lab})'
                    add(d,n,raw,quote)
    return ({d:v for d,(v,e) in found.items() if v},{d:e for d,(v,e) in found.items() if v})

