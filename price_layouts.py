"""Price layouts with explicit product, pack, and amount labels."""
import re
import unicodedata
from bs4 import BeautifulSoup
from price_engine_v2 import norm, BRAND, OTHER
from price_integrity import DOSES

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
    if not date:return None
    effective=f'{int(date[1]):04d}-{int(date[2]):02d}-{int(date[3]):02d}'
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

