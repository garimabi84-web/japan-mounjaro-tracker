"""Recover explicit multilingual pack columns without guessing table units."""
import re
from price_engine_v2 import BRAND, OTHER, INTRO, OLD, EXCLUSIVE, NON_PRICE
from price_layouts import clean, grid, evidence

BLOCK=re.compile(r'診察料|送料|配送料|手数料|保険|初回|定期|月額|毎月|円\s*/\s*月|配送|배송|진찰|수수료|보험|첫\s*구매|구독|monthly|subscription|consultation|shipping|delivery|insurance|first\s*(?:visit|month)|discount|deposit|tax\s*excluded|excluding\s*tax|税別|税抜|세금\s*별도|ozempic|wegovy|zepbound|rybelsus|saxenda',re.I)
PACK=re.compile(r'(1|2|4|8|12)\s*(?:本|ペン|キット|펜|개|pens?)',re.I)
LABEL=re.compile(r'(?:マンジャロ(?:皮下注)?|mounjaro|마운자로|만자로)?\s*(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)\s*mg(?:\s*アテオス)?',re.I)
TAX=re.compile(r'税込(?:み)?|VAT\s*포함|세금\s*포함|tax\s*included|incl\.?\s*tax',re.I)

def blocked(s):
    return any(p.search(s) for p in (OTHER,INTRO,OLD,EXCLUSIVE,NON_PRICE,BLOCK))

def unit(label):
    if blocked(label):return None
    label=TAX.sub('',label)
    label=re.sub(r'(?:料金|価格|薬代|가격|약값|price|total|cost|合計|総額|税込|[()：:])',' ',label,flags=re.I)
    label=clean(label)
    m=PACK.fullmatch(label)
    if m:return int(m[1])
    # A period alone is not a stated quantity. Require an explicit matching
    # pen count when the header also contains a month or week duration.
    m=re.fullmatch(r'(1|2|3)\s*(?:[ヶかヵカケ]?月(?:分)?|개월(?:분)?|months?)\s*'+PACK.pattern,label,re.I)
    if m and int(m[1])*4==int(m[2]):return int(m[2])
    m=re.fullmatch(PACK.pattern+r'\s*(1|2|3)\s*(?:[ヶかヵカケ]?月(?:分)?|개월(?:분)?|months?)',label,re.I)
    if m and int(m[1])==4*int(m[2]):return int(m[1])
    return None

def price(cell,header):
    if blocked(cell):return None
    val=clean(TAX.sub('',cell)).strip(' ()')
    m=re.fullmatch(r'(?:¥\s*|JPY\s*)([\d,]+)|([\d,]+)\s*(?:円|엔|JPY)',val,re.I)
    if not m:return None
    raw=m[1] or m[2]
    if not re.fullmatch(r'\d+|\d{1,3}(?:,\d{3})+',raw):return None
    p=int(raw.replace(',',''))
    return p if p>0 else None

def multilingual_pack_offers(soup,url):
    for table in soup.select('table'):
        if table.find_parent('table') or table.select_one('table'):continue
        if any(re.search(r'display\s*:\s*none|visibility\s*:\s*hidden',x.get('style',''),re.I) for x in [table,*table.parents] if hasattr(x,'get')):continue
        rows=grid(table)
        if len(rows)<2:continue
        caption=table.find('caption')
        heading=table.find_previous(['h1','h2','h3','h4','h5','h6'])
        context=clean(' '.join(x.get_text(' ',strip=True) for x in (heading,caption) if x))
        if blocked(context):continue
        # In mixed product tables a bare dose cannot identify the medicine.
        local=clean(table.get_text(' ',strip=True))
        bare_ok=bool(BRAND.search(context)) and not OTHER.search(local) and not re.search(r'ozempic|wegovy|zepbound|rybelsus|saxenda',local,re.I)
        header_count=0
        for row in rows:
            if any(LABEL.fullmatch(c) for c in row):break
            header_count+=1
        if not 1<=header_count<=3:continue
        for row in rows[header_count:]:
            matches=[(j,LABEL.fullmatch(c)) for j,c in enumerate(row) if LABEL.fullmatch(c)]
            if len(matches)!=1:continue
            i,m=matches[0]
            if blocked(' '.join(row)):continue
            if not (BRAND.search(row[i]) or bare_ok):continue
            d=m[1].removesuffix('.0')
            for j,cell in enumerate(row):
                if j==i:continue
                labels=list(dict.fromkeys(h[j] for h in rows[:header_count] if j<len(h) and h[j]))
                if not labels or any(blocked(s) for s in labels):continue
                combined=' '.join(labels)
                n=unit(combined)
                if not n:continue
                p=price(cell,combined)
                if not p:continue
                tax='세금 포함' if TAX.search(context+' '+combined+' '+cell) else '원문 확인'
                yield evidence(d,n,p,' | '.join([context,row[i],combined,cell]),url,tax=tax)
