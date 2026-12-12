"""Read bounded, visible tariff rows with explicit dose, sale unit and yen amounts."""
import re
from bs4 import BeautifulSoup
from multilingual_pack_tables import hidden_block, HEADINGS, OTHER_DRUG
from price_engine_v2 import BRAND, OTHER, OLD, INTRO
from price_layouts import clean, grid, evidence

STRENGTH=re.compile(r'(?<![.\d])(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)\s*mg(?![a-z])',re.I)
MONEY=re.compile(r'(?<![.\d,])(?:¥\s*(?:\d{1,3}(?:,\d{3})+|\d+)\s*円?|(?:\d{1,3}(?:,\d{3})+|\d+)\s*円)(?![\d.,])')
UNITS=re.compile(r'(?<![.\d])(\d{1,2})\s*(本|キット|ペン|週(?:間)?分?|[ヶかヵカケ]月分?)')
RISK=re.compile(r'処方例|保険|(?<!全額自己)負担|薬価|定期|月額|毎月|条件|限定|割引|初診|再診|別途|会員|初回|目安|最安|モニター|キャンペーン|比較|中止|終了|中断|特別|診察料|手数料|送料|変更|改定|以降|[~〜→]|から|まで|以上|以下|値引|税抜|税別|他院|お試し|クーポン|通常より|無料|セット|プラン|先着|期間中|\d+%|subscription|discount|보험|한정|진료비',re.I)
PAD='= :・、/×()[]【】■●'
def risky(s):
    return any(p.search(s) for p in (RISK,INTRO,OLD,OTHER,OTHER_DRUG))

def units(label):
    t=clean(label)
    if risky(t) or MONEY.search(t) or STRENGTH.search(t):return None
    values=set()
    for m in UNITS.finditer(t):
        if '月' in m[2] and not m[2].endswith('分') and '本' not in t:return None
        if m[2].startswith('週') and not m[2].endswith('分') and '本' not in t:return None
        values.add(int(m[1])*(4 if '月' in m[2] else 1))
    if len(values)!=1:return None
    n=values.pop()
    if n not in (1,2,4,8,12):return None
    # Strip only known unit annotations. Reject unknown terms, minimums and fees.
    rest=UNITS.sub('',BRAND.sub('',t))
    rest=re.sub(r'週に?1回(?:の)?(?:皮下注射)?|\d+箱|(?:7|14|28)日分|(?:注射)?薬剤(?:費|料)|1回分、週1回使用|薬代|料金表?|費用|金額|価格|税込み?|注射|皮下注射?|あたり|当たり|全て|約(?=\))|®|入(?:り)?|通常|同時購入|容量|用量|本数|の|分|です。','',rest)
    return n if not rest.strip(PAD) else None


def value(cell,n):
    t=clean(cell)
    if risky(t):return None
    hits=list(MONEY.finditer(t))
    if not 1<=len(hits)<=2:return None
    def number(m):return int(re.sub(r'\D','',m[0]))
    raw=number(hits[0])
    if raw<=0 or t[:hits[0].start()].strip(PAD) not in ('','税込','税込価格'):return None
    if len(hits)==2:
        second=number(hits[1])
        between=t[hits[0].end():hits[1].start()].strip(PAD)
        end=t[hits[1].end():].strip(PAD)
        if between=='税込' and not end and abs(second*10-raw*11)<=10:return second
        if ((between in ('1本あたり','1本当たり') and not end) or
            (not between and end=='本' and '/本' in t)) and second*n==raw:return raw
        return None
    if t[hits[0].end():].strip(PAD) not in ('','税込','税込み'):return None
    return raw


def offer(d,n,amount,quote,url,method):
    return dict(evidence(d,n,amount,quote,url,tax='세금 포함' if '税込' in quote else '원문 확인'),
                method=method,review_note=method)


def pairs(line,scope,url):
    # A single dose may have several consecutive quantity/price pairs.
    if STRENGTH.search(scope) or MONEY.search(scope):return
    if len(line)>250 or risky(line) or risky(scope):return
    strengths=list(STRENGTH.finditer(line))
    if len(strengths)!=1 or not BRAND.search(scope+' '+line):return
    m=strengths[0]
    d=m[1].removesuffix('.0')
    left=BRAND.sub('',line[:m.start()])
    left=re.sub(r'皮下注射?|注射薬?|薬剤料|®|週1注射','',left).strip(PAD)
    right=line[m.end():].strip(' :・、')
    if left and not units(left):return
    matches=list(MONEY.finditer(right))
    if not matches:return
    label=clean(left+' '+right[:matches[0].start()]).strip(PAD)
    n=units(label) if label else units(scope)
    if not n:return
    if UNITS.search(scope) and n!=units(scope):return
    cell=right[matches[0].start():]
    raw=value(cell,n)
    if raw:
        # A per-pen cross-check is not part of the total's unit label.
        if len(matches)==2 and '税込' not in cell:cell=matches[0][0]
        quote=' | '.join(x for x in (scope,line[:m.end()],right[:matches[0].start()],cell) if x)
        yield offer(d,n,raw,quote,url,'공식 요금표 수량·금액 대조')
        return
    if len(matches)<2 or left or units(scope):return
    out={};pos=0
    for i,price in enumerate(matches):
        if price.start()<pos:continue
        unit=right[pos:price.start()].strip(PAD)
        count=units(unit)
        if not count or count in out:return
        pos=price.end()
        if i+1<len(matches) and right[pos:matches[i+1].start()].strip(PAD)=='税込':
            pos=matches[i+1].end()
        cell=right[price.start():pos]
        amount=value(cell,count)
        if not amount:return
        quote=' | '.join(x for x in (scope,line[:m.end()],unit,cell) if x)
        out[count]=offer(d,count,amount,quote,url,'동일 용량의 포장별 가격')
    if not right[pos:].strip(PAD):yield from out.values()


def scope_for(table):
    context=[]
    dd=table.find_parent('dd')
    term=dd.find_previous_sibling() if dd else None
    for node in (table.find('caption'),table.find_previous_sibling(),term,table.find_previous(HEADINGS)):
        if not node or node.name in ('table','tr') or hidden_block(node) or node.select_one('table'):continue
        t=clean(node.get_text(' ',strip=True))
        if not t or len(t)>100 or t in context:continue
        if risky(t) and not MONEY.search(t):return t
        if BRAND.search(t) or OTHER.search(t) or units(t) or node.name in HEADINGS:
            context.append(t)
        if BRAND.search(t) or OTHER.search(t):break
    return ' '.join(context)


def tables(doc,url):
    for table in doc.select('table'):
        if hidden_block(table) or table.find_parent('table') or table.select_one('table,[hidden],[aria-hidden=true],[style*="display: none"],[style*="display:none"]'):continue
        if any(hidden_block(c) for c in table.select('[style]')):continue
        if any(c.get('colspan','1')!='1' and MONEY.search(clean(c.text)) for c in table.select('td,th')):continue
        rows=grid(table)
        if not rows:continue
        ctx=scope_for(table)
        text=clean(table.get_text(' ',strip=True))
        if not BRAND.search(ctx+' '+text) or not STRENGTH.search(text):continue
        header=rows[0]
        head=' '.join(header) if not STRENGTH.search(' '.join(header)) and not MONEY.search(' '.join(header)) else ''
        if risky(head) or risky(ctx) or MONEY.search(ctx):continue
        if UNITS.search(ctx) and not units(ctx):continue
        mixed=OTHER.search(text) or OTHER_DRUG.search(text)
        drug=ctx if BRAND.search(ctx) else ''
        if BRAND.search(head):drug=head
        # Strengths across columns with explicit pen counts and a single price row.
        if len(rows)==2 and len(rows[1])==len(header) and re.fullmatch(r'(料金|価格)(?:\(税込み?\))?',rows[1][0]):
            for label,amount in zip(header[1:],rows[1][1:]):
                if not mixed:yield from pairs(label+' '+amount,drug,url)
        for row in rows[1 if head else 0:]:
            line=' '.join(c for c in row if c)
            if len(row)==2 and BRAND.search(row[0]) and units(row[0]) and not mixed:
                yield from series(row[1],row[0],url)
            if not line or risky(line) or (mixed and not BRAND.search(line)):continue
            if len(row)==len(header) and head and STRENGTH.fullmatch(row[0]) and drug and not mixed:
                for h,cell in zip(header[1:],row[1:]):
                    n=units(h)
                    if not n or (units(ctx) and n!=units(ctx)):continue
                    raw=value(cell,n)
                    if raw:
                        prefix=header[0] if BRAND.search(header[0]) else ctx
                        if not BRAND.search(prefix):continue
                        price=cell if '税込' in cell else MONEY.search(cell)[0]
                        yield offer(STRENGTH.fullmatch(row[0])[1].removesuffix('.0'),n,raw,
                                    ' | '.join([prefix,row[0],h,price]),url,'수량별 열과 묶음 총액 대조')
            if head and UNITS.search(head) and not units(head):continue
            scope=drug if not BRAND.search(line) else ''
            if not scope and units(ctx):scope=ctx
            if not units(scope) and units(head) and not mixed:scope=clean(scope+' '+head)
            yield from pairs(line,scope,url)


def series(text,title,url):
    text=re.split(r'\s*\(処方例\)',text,1)[0]
    if risky(text) or risky(title) or not BRAND.search(title) or STRENGTH.search(title):return
    starts=[m.start() for m in STRENGTH.finditer(text)]
    if not starts or text[:starts[0]].strip(PAD):return
    for start,end in zip(starts,starts[1:]+[len(text)]):
        yield from pairs(text[start:end].strip(PAD),title,url)


def definitions(doc,url):
    for term in doc.select('dt'):
        if hidden_block(term):continue
        label=clean(term.get_text(' ',strip=True))
        if not label or len(label)>90 or risky(label):continue
        node=term.find_next_sibling()
        cells=[]
        while node and node.name=='dd':
            if hidden_block(node) or node.select_one('table,dl,[hidden],[aria-hidden=true],[style]'):break
            cells.append(clean(node.get_text(' ',strip=True)))
            node=node.find_next_sibling()
        if not cells:continue
        heading=term.find_previous(HEADINGS)
        title=clean(heading.get_text(' ',strip=True)) if heading else ''
        if risky(title):continue
        if BRAND.search(label) and not STRENGTH.search(label):
            for cell in cells:
                yield from series(cell,label,url)
        elif STRENGTH.search(label):
            scope='' if BRAND.search(label) and not UNITS.search(title) else title
            if len(scope)<=60:yield from pairs(' '.join([label,*cells]),scope,url)


def tariff_offers(doc,url):
    yield from tables(doc,url)
    yield from definitions(doc,url)
    for node in doc.select('p,li,dd,div,section,td'):
        if node.find(['table','p','li','div','section','dd','dt']):continue
        text=clean(node.get_text(' ',strip=True))
        if len(text)>900 or not STRENGTH.search(text) or not MONEY.search(text):continue
        if hidden_block(node) or node.find_parent(['nav','footer']):continue
        if node.select_one('[hidden],[aria-hidden=true],[style]'):continue
        heading=node.find_previous(HEADINGS)
        title=clean(heading.get_text(' ',strip=True)) if heading else ''
        if risky(title):continue
        if node.find_parent('table'):
            if node.name!='td' or not node.find('br'):continue
            siblings=' '.join(clean(c.text) for c in node.parent.find_all(['td','th']) if c is not node)
            if risky(siblings) or UNITS.search(siblings) or MONEY.search(siblings):continue
            context=scope_for(node.find_parent('table'))
            if risky(context) or UNITS.search(context):continue
        if BRAND.search(text):
            if node.find('br') and not RISK.search(text):
                for line in re.split(r'<br\s*/?>',node.decode_contents(),flags=re.I):
                    yield from pairs(clean(BeautifulSoup(line,'html.parser').get_text(' ',strip=True)),'',url)
            else:yield from pairs(text,title if UNITS.search(title) else '',url)
        elif node.name in ('li','dd'):
            prev=node.parent.find_previous_sibling() if node.name=='li' else None
            if prev and (risky(clean(prev.get_text())) or hidden_block(prev)):continue
            if prev and BRAND.search(prev.get_text()):
                title=clean(prev.get_text(' ',strip=True))
            if BRAND.search(title) and len(title)<=50:yield from pairs(text,title,url)
