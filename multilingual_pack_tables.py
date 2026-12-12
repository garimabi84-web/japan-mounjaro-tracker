"""Recover explicit multilingual pack columns without guessing table units."""
import re
from price_engine_v2 import BRAND, OTHER, INTRO, OLD, EXCLUSIVE, NON_PRICE
from price_layouts import clean, grid, evidence

BLOCK=re.compile(r'診察料|送料|配送料|手数料|保険|初回|定期|月額|毎月|円\s*/\s*月|配送|배송|진찰|수수료|보험|첫\s*구매|구독|monthly|subscription|consultation|shipping|delivery|insurance|first\s*(?:visit|month)|discount|deposit|tax\s*excluded|excluding\s*tax|税別|税抜|세금\s*별도|ozempic|wegovy|zepbound|rybelsus|saxenda',re.I)
PACK=re.compile(r'(1|2|4|8|12)\s*(?:本|ペン|キット|펜|개(?!월)|pens?)',re.I)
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

def adjacent_offers(soup,url):
    """Use only complete branded rows, or a unit and drug note bracketing one table."""
    for table in soup.select('table'):
        if table.find_parent('table') or table.select_one('table'):continue
        if hidden_block(table):continue
        rows=grid(table)
        if len(rows)<2:continue
        heading=table.find_previous(['h1','h2','h3','h4','h5','h6'])
        title=clean(heading.get_text(' ',strip=True)) if heading else ''
        if blocked(title):continue
        header=' '.join(rows[0])
        if not re.search(r'\d\s*mg',header,re.I) and blocked(header):continue
        yield from compact_month_rows(table,rows,title,url)
        if rows[0][:2]==['種類','備考'] and rows[0][2:]==['料金','料金']:
            for row in rows[1:]:
                if len(row)!=4 or blocked(' '.join(row)) or not BRAND.search(row[0]):continue
                m=LABEL.fullmatch(row[0])
                n=unit(row[2])
                raw=price(row[3],'')
                if m and n and raw and not re.search(r'円|¥|本あたり|旧料金',row[1]):
                    yield evidence(m[1].removesuffix('.0'),n,raw,' | '.join(row),url,tax='원문 확인')
        if rows[0]!=['用量','料金(税込)']:continue
        before,after=table.find_previous_sibling(),table.find_next_sibling()
        if not before or not after or before.name!='p' or after.name!='p':continue
        if hidden_block(before) or hidden_block(after):continue
        note=clean(before.get_text(' ',strip=True))
        foot=clean(after.get_text(' ',strip=True))
        if not re.fullmatch(r'表示価格はすべて税込(?:み)?で、4本\s*\(4週分\)あたりの金額です。?',note):continue
        drug=re.search(r'使う薬剤は、?マンジャロ(?:\([^)]*\))?です',foot)
        if not drug or OTHER.search(foot) or INTRO.search(foot):continue
        for row in rows[1:]:
            if len(row)!=2:continue
            m=LABEL.fullmatch(row[0])
            raw=price(row[1],'')
            if m and raw:
                yield evidence(m[1].removesuffix('.0'),4,raw,' | '.join([note,*row,drug[0]]),url)

def hidden_block(node):
    return any(re.search(r'display\s*:\s*none|visibility\s*:\s*hidden',x.get('style',''),re.I)
               for x in [node,*node.parents])

def list_offers(soup,url):
    """A list of pack totals under a dose heading, never a per-pen comparison."""
    for group in soup.select('ul,ol'):
        article=group.find_parent('article')
        if not article or hidden_block(group):continue
        title=article.find('h1')
        section=group.find_previous(['h2','h3','h4'])
        if not title or not section or section.find_parent('article') is not article:continue
        heading=clean(title.get_text(' ',strip=True))
        label=clean(section.get_text(' ',strip=True))
        if not BRAND.search(heading) or blocked(heading+' '+label):continue
        if not re.fullmatch(r'용량별\s*가격\s*\(4개·8개·12개\)',label):continue
        for li in group.find_all('li',recursive=False):
            if hidden_block(li):continue
            line=clean(li.get_text(' ',strip=True))
            prefix,sep,tail=line.partition(':')
            m=LABEL.fullmatch(prefix.strip())
            parts=tail.split('/')
            if not m or not sep or len(parts)!=3:continue
            offers=[]
            for n,part in zip((4,8,12),parts):
                pair=re.fullmatch(str(n)+r'\s*개\s+([\d,]+\s*엔)',part.strip())
                if not pair or not (raw:=price(pair[1],'')):break
                offers.append(evidence(m[1].removesuffix('.0'),n,raw,
                    ' | '.join([BRAND.search(heading)[0],prefix,part.strip()]),url,tax='원문 확인'))
            if len(offers)==3:yield from offers

# Full row matches keep the amount attached to the named drug even when
# other products appear in adjacent rows. Weekly frequency isn't a pack.
FOUR_ROW=re.compile(
    r'(マンジャロ\s+)?(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)\s*mg\s*'
    r'(?:1[ヶかヵ]月分\s*\(4本\)|\(1[ヶかヵ]月分\s*4本\s*:\s*週1回注射\)|[×x]\s*4本\s*1[ヶかヵ]月分)'
    r'\s*((?:¥\s*[\d,]+|[\d,]+円)\s*\(税込\))',re.I)

def compact_month_rows(table,rows,title,url):
    named=bool(re.fullmatch(r'マンジャロ(?:費用|料金|価格)(?:表)?',title))
    if table.find('caption') and blocked(clean(table.caption.get_text(' ',strip=True))):return
    for row in rows:
        if len(row)!=2:continue
        line=' '.join(row)
        m=FOUR_ROW.fullmatch(line)
        if not m or (not m[1] and not named):continue
        raw=price(m[3],'')
        if raw:
            yield evidence(m[2].removesuffix('.0'),4,raw,line if m[1] else title+' | '+line,url)
