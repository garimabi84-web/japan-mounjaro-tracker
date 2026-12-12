"""Recover explicit multilingual pack columns without guessing table units."""
import re
from price_engine_v2 import BRAND, OTHER, INTRO, OLD, EXCLUSIVE, NON_PRICE
from price_layouts import clean, grid, evidence
from price_engine_v2 import PER_MONTH, ORDER_ONLY, PRICE_PER_PEN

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
        if hidden_block(table):continue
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


# Identify facts independently of label order. A duration checks an explicit
# quantity. It never supplies a missing pen count in these readers.
COUNT = re.compile(r'(?<![\d.])(\d+)\s*(?:本|ペン|キット|펜|개(?!월)|pens?\b)', re.I)
PERIOD = re.compile(r'(?<![\d.])(\d+)\s*([ヶかヵカケ]?月|개월|months?|週|주|weeks?)', re.I)
MONEY = re.compile(r'(?<![\d.,])(?:¥\s*|JPY\s*)[\d,]+|(?<![\d.,])[\d,]+\s*(?:円|엔|JPY)', re.I)
STRENGTH = re.compile(r'(?<![\d.])(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)\s*mg(?![a-z\d])', re.I)
COST = re.compile(r'価格|費用|金額|料金|薬代|税込|総額|合計|가격|금액|요금|총액|약값|price|total|cost',re.I)
UNSAFE = re.compile(
    r'対象外|除く|以外|제외|별도구매|별도 구매|제휴|개당|펜당|단가|당\s*가격|월\s*(?:납부|결제|가격)|/\s*월|정기|회당|개별|단품|할인|한정|'
    r'per\s+(?:pen|month)|/\s*(?:pen|month|本|펜|개)|単価|定額|お試し|[~〜→]|旧料金|'
    r'モニター|プリペイド|会員|特典|体験|お値引|初めて|初回|初月|キャンペーン|保険|割引|월납|회원|체험|첫달|첫회|예약금|적립|면세|診療費|検査代|採血|注射料|目安|最低|参考|約\s*[¥\d]|から|以上|別途|割引|初診|セット割|比較|税込前|税抜|税別',re.I)
OTHER_DRUG = re.compile(r'wegovy|ozempic|zepbound|rybelsus|saxenda|위고비|리벨서스|오젬픽|젭바운드',re.I)
HEADINGS = ['h1','h2','h3','h4','h5','h6']


def hidden_block(node):
    return any(x.has_attr('hidden') or x.get('aria-hidden')=='true' or
               re.search(r'display\s*:\s*none|visibility\s*:\s*hidden',x.get('style',''),re.I)
               for x in [node,*node.parents])


def unsafe(text):
    return blocked(text) or any(p.search(text) for p in (PER_MONTH,PRICE_PER_PEN,UNSAFE))


def visible_text(node):
    return clean(node.get_text(' ',strip=True)) if node and not hidden_block(node) else ''


def quantity_in(text):
    counts=list(COUNT.finditer(text))
    if len(counts)!=1 or len(counts[0][1])>2 or ORDER_ONLY.match(text[counts[0].end():]):
        return None
    n=int(counts[0][1])
    if n not in (1,2,4,8,12):
        return None
    for value,period in PERIOD.findall(text):
        factor=1 if re.search(r'週|주|week',period,re.I) else 4
        if len(value)>2 or int(value)*factor!=n:
            return None
    return n


def amount_in(text):
    amounts=MONEY.findall(text)
    if len(amounts)==1 and len(amounts[0])<20 and not re.search(r'[-−]\s*(?:¥|JPY|[\d,]+\s*(?:円|엔))',text):
        return price(amounts[0],'')
    return None


def proof(d,n,raw,parts,url,role,tax_context=''):
    quote=' | '.join(part for part in parts if part)
    tax='세금 포함' if TAX.search(quote+' '+tax_context) else '원문 확인'
    ev=evidence(d,n,raw,quote,url,tax=tax)
    ev['method']=role
    return ev


def nearby(table):
    # Do not cross a second table, a section boundary or navigation.
    for node in (table.find_previous_sibling(), table.find_next_sibling()):
        if not node or node.name not in ('p','small','div','aside','span') or node.select_one('table,ul,ol,form,h1,h2,h3,h4'):
            continue
        text=visible_text(node)
        if len(text)<=320:
            yield from (v.strip() for v in re.split(r'[。!！※\n]',text) if v.strip())


def table_rows(table,url,issues):
    if any(hidden_block(node) for node in table.select('[style],[hidden],[aria-hidden]')):
        return
    rows=grid(table)
    if not rows:
        return
    title=visible_text(table.find_previous(HEADINGS))
    caption=visible_text(table.find('caption'))
    context=' '.join([title,caption])
    if unsafe(context) or OTHER_DRUG.search(context):
        return
    first=next((i for i,r in enumerate(rows)
                if STRENGTH.search(' '.join(r)) or MONEY.search(' '.join(r))),len(rows))
    if first==len(rows):
        return
    header=' '.join(dict.fromkeys(c for r in rows[:first] for c in r))
    if unsafe(header) or MONEY.search(header) or (COUNT.search(header) and not quantity_in(header)):
        return
    notes=list(nearby(table))
    yield from strength_columns(rows[first:],context,url)
    local=clean(table.get_text(' ',strip=True))
    mixed=bool(OTHER.search(local) or OTHER_DRUG.search(local))
    # Bare strengths require an unambiguous drug heading or a note attached
    # to a price table. Never inherit a drug name from another product row.
    drug=''
    if not mixed:
        if BRAND.search(context):
            drug=caption if BRAND.search(caption) else title
        elif COST.search(header) and not any(OTHER.search(x) or OTHER_DRUG.search(x) for x in notes):
            names=[x for x in notes if BRAND.search(x) and not unsafe(x) and
                   not MONEY.search(x) and not STRENGTH.search(x) and
                   not re.search(r'対象外|除く|以外|ではない|제외|중단|販売終了',x)]
            if len(names)==1:
                drug=names[0]
    scope=[s for s in [caption,title,header,*notes] if COUNT.search(s) and COST.search(s)]
    shared=scope[0] if len(scope)==1 and not mixed and not unsafe(scope[0]) and not MONEY.search(scope[0]) else ''
    for row in rows[first:]:
        line=' '.join(row)
        strengths=STRENGTH.findall(line)
        if len(strengths)!=1 or not MONEY.search(line) or len(line)>320:
            continue
        named=bool(BRAND.search(line))
        if not named and not drug:
            continue
        if unsafe(line) or OTHER_DRUG.search(line) or (not named and not any(LABEL.fullmatch(c) for c in row)
                            and not re.match(r'^\s*\d+(?:\.\d+)?\s*mg',line,re.I)):
            continue
        raw=amount_in(line)
        if not raw:
            issues.add('ambiguous_amount')
            continue
        unit_note='' if COUNT.search(line) else shared
        combined=' '.join([line,unit_note])
        n=quantity_in(combined)
        if not n or (COUNT.search(header) and quantity_in(header)!=n) or (
                shared and COUNT.search(line) and quantity_in(shared)!=n):
            issues.add('ambiguous_quantity')
            continue
        # Reject unexplained numbers (additional doses, package sizes or
        # charges). A weekly frequency is not a separately priced injection.
        residue=re.sub(r'\(\s*\d{1,2}\s*%引き\s*\)$','',line)
        residue=re.sub(r'週\s*1\s*回|주\s*1\s*회','',residue)
        for pattern in (STRENGTH, MONEY, COUNT, PERIOD):
            residue=pattern.sub(' ',residue)
        if re.search(r'\d',residue):
            continue
        parts=['' if named else drug,unit_note,*row]
        yield proof(strengths[0].removesuffix('.0'),n,raw,parts,url,
                    '공식 표의 행·열 및 인접 주석 대조',context+' '+header)


def list_rows(group,url,issues):
    section=group.find_previous(HEADINGS)
    if not section:
        return
    label=visible_text(section)
    if not COST.search(label) or unsafe(label) or hidden_block(section):
        return
    container=group.find_parent(['article','section','main']) or group.parent
    heading=visible_text(container.find('h1'))
    if not any(p is container for p in section.parents) or blocked(heading) or OTHER_DRUG.search(heading):
        return
    name=BRAND.search(label) or BRAND.search(heading)
    if not name:
        return
    expected=COUNT.findall(label)
    if any(len(v)>2 for v in expected):return
    for item in group.find_all('li',recursive=False):
        line=visible_text(item)
        if len(line)>450 or unsafe(line) or item.find(['ul','ol']) or any(hidden_block(n) for n in item.select('[style]')):
            continue
        dose=STRENGTH.match(line)
        if not dose or len(STRENGTH.findall(line))!=1:
            continue
        parts=re.split(r'\s*(?:[/|;·、]|,\s+)\s*',line[dose.end():].strip(' :-'))
        if len(parts)<2:
            continue
        offers={}
        for part in parts:
            n=quantity_in(part)
            raw=amount_in(part)
            if not n or n in offers or not raw:
                break
            residue=MONEY.sub('',COUNT.sub('',TAX.sub('',part))).strip(' :=()-')
            if residue:
                break
            offers[n]=proof(dose[1].removesuffix('.0'),n,raw,[name[0],dose[0],part],url,
                            '공식 수량별 가격 목록 대조',label)
        else:
            if expected and sorted(map(int,expected))!=sorted(offers):
                issues.add('ambiguous_quantity')
                continue
            yield from offers.values()


def structured_offers(soup,url,diag):
    issues=set()
    for table in soup.select('table'):
        if not table.find_parent('table') and not table.find('table') and not hidden_block(table):
            yield from table_rows(table,url,issues)
    for group in soup.select('ul,ol'):
        if not hidden_block(group):
            yield from list_rows(group,url,issues)
    for paragraph in soup.select('p'):
        if paragraph.find('br') and not hidden_block(paragraph):
            yield from statement_rows(paragraph,url)
    if issues:
        diag['layout_issues']=sorted(issues)


def strength_columns(rows,context,url):
    """A dose and a pack in one column label identify the price below it."""
    if len(rows)<2 or not any(STRENGTH.search(c) for c in rows[0]):
        return
    for row in rows[1:]:
        if len(row)!=len(rows[0]) or unsafe(' '.join(row)):
            continue
        if not BRAND.search(row[0]) or STRENGTH.search(row[0]) or COUNT.search(row[0]):
            continue
        for label,cell in zip(rows[0][1:],row[1:]):
            doses=STRENGTH.findall(label)
            n=quantity_in(label)
            raw=price(cell,'')
            if len(doses)!=1 or not n or not raw or unsafe(label) or MONEY.search(label):
                continue
            if re.search(r'[^\s():・×/]',STRENGTH.sub('',COUNT.sub('',label))):
                continue
            yield proof(doses[0].removesuffix('.0'),n,raw,[row[0],label,cell],url,
                        '공식 표의 용량별 열과 약품 행 대조',context)


def statement_rows(paragraph,url):
    """Keep independent, fully named offers on different lines separate."""
    heading=visible_text(paragraph.find_previous(HEADINGS))
    if unsafe(heading) or paragraph.find_parent('table'):
        return
    lines=[[]]
    for child in paragraph.children:
        if child.name=='br':
            lines.append([])
        elif not child.name or not hidden_block(child):
            lines[-1].append(child.get_text(' ',strip=True) if child.name else str(child))
    for parts in lines:
        text=clean(' '.join(parts))
        if not BRAND.search(text) or unsafe(text) or len(text)>120:
            continue
        doses=STRENGTH.findall(text)
        raw=amount_in(text)
        n=quantity_in(text)
        if len(doses)!=1 or not raw or not n:
            continue
        # Accept only actual field values and punctuation, not surrounding
        # prose, conditions or a different medicine from another line.
        rest=text
        for pattern in (BRAND,STRENGTH,COUNT,MONEY,PERIOD,TAX):
            rest=pattern.sub(' ',rest)
        rest=re.sub(r'皮下注射?|アテオス|です|분|週分|分','',rest)
        if not re.search(r'\w',rest):
            yield proof(doses[0].removesuffix('.0'),n,raw,[text],url,'공식 문단의 약품별 가격 행')
