"""Resolve local links between drug labels, amounts and separately printed units."""
import re
from bs4 import BeautifulSoup
from scoped_tariffs import (BRAND, OTHER, HEADINGS, MONEY, STRENGTH, RISK, OLD, INTRO,
                            hidden_block, units, value, grid, clean, pairs, offer, series, risky)

NAME=re.compile(r'^[・【]*(?:マンジャロ|Mounjaro)®?(?:注射|皮下注射?|注)?(?:料金|の価格|\(注射薬\))?】?$',re.I)
SINGLE=re.compile(r'(?:マンジャロ|Mounjaro)®?(?:注射|皮下注射?|注)?\s*[:：]?\s*'+STRENGTH.pattern,re.I)

def text(node):
    return clean(node.get_text(' ',strip=True)) if node else ''

def safe(node):
    return not hidden_block(node) and not any(hidden_block(x) for x in node.select('[style],[hidden],[aria-hidden=true]'))

def bad(title):
    return any(r.search(title) for r in (RISK,INTRO,OLD))

def dose(m):
    return m[1].removesuffix('.0')

def explicit(label,count,amount,url,method):
    m=STRENGTH.search(label)
    n=units(count)
    if not m or not n or risky(label) or not BRAND.search(label+' '+count):return
    raw=value(amount,n)
    if raw:
        yield offer(dose(m),n,raw,' | '.join([label,count,amount]),url,method)

def local_name(table):
    # Lift only through transparent wrappers, stopping at the first sibling.
    for node in (table,table.parent,table.parent.parent):
        if not node:break
        prev=node.find_previous_sibling()
        if prev:
            if safe(prev) and NAME.fullmatch(text(prev)):return text(prev)
            break
        if node.find_previous_sibling(string=lambda s:s.strip()):break
    return ''

def table_rows(table,url):
    if not safe(table) or table.find_parent('table') or table.select_one('table'):return
    rows=grid(table)
    if not rows or not MONEY.search(text(table)):return
    head=rows[0]
    title=text(table.find_previous(HEADINGS))
    if bad(title) or bad(text(table.caption)):return
    prev=table.find_previous_sibling()
    if prev and len(text(prev))<65 and not MONEY.search(text(prev)) and bad(text(prev)):return
    if any(c.get('colspan','1')!='1' and MONEY.search(text(c)) and not text(c).startswith('※') for c in table.select('td,th')):return
    if table.find('thead') and bad(text(table.thead)):
        if head==['お薬','容量','価格','1ヶ月分の 価格の目安','用量','備考'] and not table.caption:
            yield from estimate_rows(rows,url)
        return
    caption=text(table.caption)
    near=caption if NAME.fullmatch(caption) else local_name(table)
    if caption and not NAME.fullmatch(caption):return

    if OTHER.search(text(table)):near=''
    yield from detailed_rows(rows,near,url)
    # The preceding unit subheading must belong to a named product section.
    h=table.find_previous(HEADINGS)
    parent_title=text(h.find_previous(HEADINGS)) if h else ''
    if h and h.name in HEADINGS[1:] and STRENGTH.fullmatch(title):
        section=h.find_previous(HEADINGS[:HEADINGS.index(h.name)])
        if section and section.parent in table.parents and not OTHER.search(text(section.parent)):
            parent_title=text(section)
    # Cross-check a pack column against a separately labelled per-pen column.
    prev=table.parent.find_previous_sibling() if not table.find_previous_sibling() else None
    label=text(prev)
    if prev and safe(prev) and BRAND.match(label) and units(label) and len(head)==3 and units(head[2])==1:
        n=units(label)
        if head[0] in ('容量','用量') and head[1] in ('金額','料金','総額') and not OTHER.search(text(table)):
            for row in rows[1:]:
                if len(row)!=3 or not STRENGTH.fullmatch(row[0]):continue
                total,each=value(row[1],n),value(row[2],1)
                if total and each and total==n*each:
                    yield from explicit(row[0],label,row[1],url,'표 제목 수량과 펜 단가 산술 대조')
    if units(title) and NAME.fullmatch(parent_title) and not OTHER.search(text(table)) and not table.find_previous_sibling():
        if all(len(r)==2 and STRENGTH.fullmatch(r[0]) for r in rows):
            for label,cell in rows:
                yield from explicit(parent_title+' '+label,title,cell,url,'약명과 수량 소제목 대조')
    if STRENGTH.fullmatch(title) and NAME.fullmatch(parent_title) and len(rows)==2:
        if len(head)==len(rows[1]) and all(units(c) for c in head) and len(set(map(units,head)))==len(head):
            for count,price in zip(head,rows[1]):
                yield from explicit(parent_title+' '+title,count,price,url,'용량 소제목과 수량별 열 대조')
    if SINGLE.fullmatch(title) and head==['詳細','分割料金','通常料金']:
        for r in rows[1:]:
            if len(r)==3 and r[1] in ('','_','-','―'):
                yield from explicit(title,r[0],r[2],url,'용량별 일반 요금 열')
    if bad(' '.join(head)) and not MONEY.search(' '.join(head)):return
    if any(bad(text(row)) and not MONEY.search(text(row)) and not text(row).startswith('※') for row in table.select('tr')):return
    drug_cols=[j for j,c in enumerate(head) if NAME.fullmatch(c)]
    per_col=units(head[0]) if head else None
    for i,r in enumerate(rows):
        if len(r)<2 or r[0].startswith('※'):continue
        label=r[0]
        if len(r)!=len(head):continue
        strength=STRENGTH.fullmatch(label)
        if i and len(head)==len(r) and len(drug_cols)==1 and per_col and strength:
            j=drug_cols[0]
            yield from explicit(head[j]+' '+label,head[0],r[j],url,'약품별 열과 공통 판매 단위 대조')
        if i and len(head)==len(r)==2 and SINGLE.fullmatch(label):
            if re.fullmatch('内容|項目|品名|薬剤名|薬品名|用量',head[0]):
                unit=head[1]
                # A shared header may explicitly name each drug and its own quantity.
                specific=re.fullmatch(r'(\d+[ヶかヵ]月分)\([^/()]+錠/マンジャロ\s*(\d+本)\)',unit)
                if specific and units(specific[1])==units(specific[2]):unit=specific[2]
                yield from explicit(label,unit,r[1],url,'약명 행과 판매 단위 열 대조')
        if i and near and strength and len(r)==len(head)==3 and re.fullmatch('本数(?:\\(期間\\))?',head[1]) and head[2] in ('通常料金','料金','価格'):
            tax=re.fullmatch(r'(.+?)\s*\(税抜\)\s*(.+?)\s*\(税込\)',r[2])
            n=units(r[1])
            if tax and n:
                a,b=value(tax[1],n),value(tax[2],n)
                if a and b and abs(a*11-b*10)<=10:
                    yield offer(dose(strength),n,b,' | '.join([near,label,r[1],r[2]]),url,'세전·세후 병기 금액 대조')
        if len(r)==2 and NAME.fullmatch(label) and not risky(r[1]):
            yield from series(r[1],label,url)
        if len(r)==2 and SINGLE.match(label) and not risky(' '.join(r)):
            first=list(suffixes(label,url))
            second=list(pairs(SINGLE.match(label)[0]+' '+r[1],'',url))
            if len(first)==len(second)==1 and first[0]['equivalent_12']==second[0]['equivalent_12']:
                yield from first
                for entry in second:
                    yield dict(entry,method='같은 행의 포장별 환산액 일치',
                               matched_pack_quote=first[0]['quote'])
        if near and strength and not risky(' '.join(r)) and not any(units(c) for c in head) and not bad(' '.join(head)):
            yield from pairs(' '.join(r),near,url)
        # Explicit suffixes, e.g. amount/2 pens and amount/4 pens.
        line=' '.join(r)
        if near and strength:line=near+' '+line
        if not any(units(c) for c in head):yield from suffixes(line,url)

def suffixes(line,url):
    if risky(line):return
    m=SINGLE.match(line)
    if not m:return
    tail=line[m.end():].strip(' :')
    out={}
    while tail:
        price=MONEY.match(tail)
        if not price:return
        unit=re.match(r'\s*(?:\(税込\))?\s*/\s*((?:\d+)?本|\d+週|1[ヶヵか]月分\(注射4本\))',tail[price.end():])
        if not unit:return
        label=unit[1]
        n=1 if label=='本' else units(label+'分' if label.endswith('週') else label)
        if not n or n in out:return
        raw=value(price[0],n)
        if not raw:return
        end=price.end()+unit.end()
        out[n]=offer(dose(m),n,raw,m[0]+' | '+tail[:end],url,'금액 뒤의 판매 수량 확인')
        tail=tail[end:].strip()
    yield from out.values()

def blocks(doc,url):
    for node in doc.select('p,div,li,dd,article'):
        if node.find_parent(['nav','footer','table']):continue
        t=text(node)
        if len(t)>350 or not t or not (BRAND.search(t) or STRENGTH.search(t)):continue
        if not safe(node) or node.select_one('table'):continue
        heading=text(node.find_previous(HEADINGS))
        if bad(heading):continue
        prev=node.find_previous_sibling()
        title=text(prev) if prev and safe(prev) else ''
        if title and len(title)<45 and not MONEY.search(title) and bad(title):continue
        if SINGLE.fullmatch(t.strip('■ ')) and node.name=='p':
            following=node.find_next_sibling()
            if following and safe(following) and following.name in ('p','ul'):
                pack=text(following)
                if re.match(r'^\d+本',pack) and not STRENGTH.search(pack):
                    yield from pairs(t+' '+pack,'',url)
                if following.name=='ul' and not risky(pack):
                    for item in following.find_all('li',recursive=False):
                        line=re.sub(r'\bNEW\b','',text(item))
                        yield from pairs(t+' '+line,'',url)
        if not STRENGTH.search(t) or not MONEY.search(t):continue
        if node.name=='div' and not node.select_one('br,ul,dl') and len(node.find_all(recursive=False))>=2:
            if heading and BRAND.match(heading) and t.startswith(heading) and SINGLE.match(t[len(heading):].strip()):
                t=t[len(heading):].strip()
            if SINGLE.match(t) and len(list(STRENGTH.finditer(t)))==1:
                yield from pairs(t,'',url)
        if node.name in ('p','li') and SINGLE.match(t):
            yield from suffixes(t,url)
            # Additional pack sizes cannot be used as the 12-week basis unless supported.
            pieces=t.split('、')
            if len(pieces)>1 and not risky(t):
                start=SINGLE.match(t)
                pieces[0]=pieces[0][start.end():]
                counts=[]
                for piece in pieces:
                    m=re.fullmatch(r'\s*(\d+)本\s*([\d,]+円)\s*',piece)
                    if not m or not value(m[2],int(m[1])) or m[1] in counts:break
                    counts.append(m[1])
                else:
                    for piece in pieces:yield from pairs(start[0]+' '+piece,'',url)
            tax=re.fullmatch(r'(.+?mg)[: ]*([\d,]+円)\(税込\s*([\d,]+円)\)/(.+)',t)
            if tax and SINGLE.fullmatch(tax[1]):
                n=1 if tax[4]=='本' else units(tax[4])
                if not n:continue
                a,b=value(tax[2],n),value(tax[3],n)
                if a and b and abs(a*11-b*10)<=10:
                    yield offer(dose(SINGLE.fullmatch(tax[1])),n,b,t,url,'금액 뒤 단위와 세후 가격 대조')
        # Narrowly bounded grids with a product title followed by dose cards.
        if node.name=='div' and BRAND.match(t) and not risky(t):
            children=node.find_all(recursive=False)
            if len(children)<3:continue
            label=text(children[0])
            if not BRAND.match(label) or MONEY.search(label) or STRENGTH.search(label) or re.search(r'比較|他剤|併用|併売|期間|処方例',label):continue
            for child in children[1:]:
                line=text(child)
                if not STRENGTH.match(line):break
                yield from pairs(re.sub(r'(?<=mg)/本(?=\d+本)',' ',line),label,url)

def runs(doc,url):
    for node in doc.select('p,dd,li,div'):
        if node.find(['p','div','dl','table','li','section']) or not node.find('br'):continue
        if node.find_parent(['nav','footer','table']) or not safe(node):continue
        content=text(node)
        if not MONEY.search(content) or not STRENGTH.search(content) or len(content)>5000:continue
        title=text(node.find_previous(HEADINGS))
        lines=[clean(BeautifulSoup(s,'html.parser').get_text(' ',strip=True)) for s in re.split(r'<br\s*/?>',node.decode_contents(),flags=re.I)]
        # Reset scope at every non-tariff line, including competing drug sections.
        scope=title if BRAND.search(title) and not risky(title) else ''
        # A run of individually named rows can follow unrelated prose.
        named=[line for line in lines if SINGLE.match(line) and MONEY.search(line)]
        # A separate heading can qualify the rows with trial or promotional terms.
        if any(bad(line) for line in lines if line and len(line)<45 and not MONEY.search(line)):
            named=[]
        heading=re.sub(r'\d{4}年\d+月\d+日から(?=.{0,24}開始しました$)','',title)
        if len(named)>=2 and not bad(heading) and not any(risky(line) for line in named):
            for line in named:yield from pairs(line,'',url)
        for line in lines:
            if line in ('【料金表】','料金表','料金(税込)'):
                scope=line
                continue
            if not line:continue
            if not scope or risky(line) or not STRENGTH.search(line) or not MONEY.search(line):
                scope=''
                continue
            if SINGLE.match(line) or STRENGTH.match(line.strip('・ ')):
                yield from pairs(line,scope,url)
            else:scope=''
    for node in doc.select('p,h3,h4,div'):
        if node.find(['div','p','table','ul','dl']):continue
        t=text(node)
        if not t or len(t)>65 or not safe(node) or node.find_parent('table'):continue
        if bad(text(node.find_previous(HEADINGS))):continue
        listing=node.find_next_sibling()
        if units(t) and listing and listing.name in ('ul','ol') and safe(listing):
            for index,item in enumerate(listing.find_all('li',recursive=False),1):
                line=text(item)
                if line.startswith(str(index)):line=line[len(str(index)):].lstrip()
                if not SINGLE.match(line) or not MONEY.search(line):break
                yield from pairs(line,t,url)
        footer=re.fullmatch(r'※(?:表示)?価格は(\d+本(?:あたり|当たり))の価格です。?',t)
        if footer:
            for sibling in node.find_previous_siblings(limit=6):
                line=text(sibling)
                if not safe(sibling) or not SINGLE.match(line.lstrip('・')):break
                yield from pairs(line,footer[1],url)
        header=re.fullmatch(r'(?:月額)?料金\((\d+本)、税込\)',t)
        if header and ('月額' not in t or header[1]=='4本'):
            label=''
            for sibling in node.find_next_siblings(limit=6):
                line=text(sibling)
                if not safe(sibling) or risky(line):break
                if SINGLE.match(line):label=BRAND.match(line)[0]
                elif not label or not STRENGTH.match(line):break
                yield from pairs(line,label+' '+header[1]+' 税込',url)


# A heading supplies only the product and pack. Each price must still
# belong to one complete row, without crossing an intervening label.
PACK_TITLE=re.compile(r'(マンジャロ|Mounjaro)\s*(?:代)?\s*(\(?\s*(?:1[ヵかヶカ]月分[・ ]*)?\(?[124]本\)?(?:\(1[ヵかヶカ]月分\))?\)?)\s*:?$',re.I)
MONTH_TITLE=re.compile(r'(マンジャロ|Mounjaro)\(週1回\s*皮下注射\)/1[ヵかヶカ]月あたり',re.I)
ROW=re.compile(STRENGTH.pattern+r'\s*:?\s*('+MONEY.pattern+r'(?:\s*\(税込み?\))?)、?',re.I)


def consecutive(node):
    for sibling in node.next_siblings:
        if not sibling.name:
            if sibling.strip():break
            continue
        if not safe(sibling):break
        yield sibling


def shared_rows(label,lines,url):
    match=PACK_TITLE.fullmatch(label)
    count=units(match[2]) if match else 4 if MONTH_TITLE.fullmatch(label) else None
    if not count:return
    entries=[]
    for line in lines:
        m=ROW.fullmatch(line)
        if not m:
            if STRENGTH.match(line):return
            break
        price=value(m[2],count)
        if not price or dose(m) in {e['dose'] for e in entries}:return
        entries.append(offer(dose(m),count,price,label+' | '+line,url,'공통 판매 단위와 용량별 행'))
    if len(entries)>=2:yield from entries


def aligned(label,strengths,counts,amounts,url):
    if not 2<=len(strengths)<=6 or not len(strengths)==len(counts)==len(amounts):return
    out={}
    for strength,count,amount in zip(strengths,counts,amounts):
        m=STRENGTH.fullmatch(strength)
        n=units(count)
        if not m or not n or dose(m) in out or not MONEY.match(amount):return
        raw=value(amount,n)
        if not raw:return
        out[dose(m)]=offer(dose(m),n,raw,' | '.join([label,strength,count,amount]),url,'용량·수량·가격 열 대조')
    yield from out.values()


def card_rates(doc,url):
    for token in doc.find_all(string=BRAND):
        node=token.parent
        if len(token)>110 or not safe(node) or node.find_parent('table'):continue
        label=text(node)
        if len(label)>350 or bad(text(node.find_previous(HEADINGS))):continue
        previous=text(node.find_previous_sibling())
        if len(previous)<50 and bad(previous):continue
        if PACK_TITLE.fullmatch(label) or MONTH_TITLE.fullmatch(label):
            yield from shared_rows(label,(text(s) for s in consecutive(node)),url)
            sibling=next(consecutive(node),None)
            if sibling and label.endswith('(1本)'):
                single=text(sibling)
                if re.search(r'【購入は\s*1箱\(2本入\)単位\s*からとなります】$',single):
                    yield from shared_rows(label,single.split('【')[0].strip().split('/'),url)
        if node.name in ('li','p') and PACK_TITLE.fullmatch(clean(token)):
            yield from shared_rows(clean(token),(text(s) for s in consecutive(token)),url)
        if node.name in ('strong','b','span') and node.parent.name in ('p','li'):
            m=STRENGTH.search(label)
            if m and PACK_TITLE.fullmatch(label[:m.start()].strip()) and not node.find_previous_sibling():
                prefix=' '.join(str(x) for x in node.previous_siblings)
                if not prefix.strip():
                    yield from shared_rows(label[:m.start()].strip(),[label[m.start():]]+
                                           [text(s) for s in consecutive(node)],url)
        if not NAME.fullmatch(label):continue
        while node.parent and node.parent.name not in ('body','html','[document]') and text(node.parent)==label:
            node=node.parent
        nxt=next(consecutive(node),None)
        if not nxt:continue
        # A description between the title and a compact list is admissible
        # only within the same product card, with no competing prices or doses.
        container=node.parent
        if not node.find_previous_sibling() and len(text(container))<600 and safe(container) and not container.find(string=lambda s:s.strip() and s.parent==container):
            block=text(container)
            if not risky(block) and not re.search(r'ゼップバウンド|ウゴービ|リベルサス|オゼンピック',block):
                listing=next((s for s in consecutive(node) if MONEY.search(text(s)) or STRENGTH.search(text(s))),None)
                if listing:
                    lines=[text(p).lstrip('・') for p in listing.find_all(recursive=False)]
                    if len(lines)>=2 and all(re.fullmatch(STRENGTH.pattern+r'\s*\d+本\s*'+MONEY.pattern+r'(?:\(税込\))?',s,re.I) for s in lines):
                        for line in lines:yield from pairs(line,label,url)
        # Column-oriented cards have one div per column and one child per cell.
        if not text(nxt).startswith('用量') and nxt.name!='hr':continue
        for grid_node in [nxt,*nxt.select('div')]:
            if not grid_node.find(string=re.compile('用量')):continue
            columns=[s for s in grid_node.find_all(recursive=False) if text(s)]
            if len(columns)!=6 or [text(s) for s in columns[:3]]!=['用量','1ヶ月分の本数','料金(月額)']:continue
            if text(grid_node)!=text(nxt):continue
            data=[[text(c) for c in col.find_all(recursive=False)] for col in columns[3:]]
            if all(v=='4本' for v in data[1]):yield from aligned(label,*data,url)
        if nxt.name=='hr':
            wrapper=next(consecutive(nxt),None)
            table=wrapper.find('table') if wrapper else None
            if not table or table.find_previous(string=lambda x:x.strip()) is not token or table.find('caption'):continue
            rows=grid(table)
            if len(rows)==2 and not table.select_one('[colspan]') and len(rows[0])==len(rows[1]) and rows[0][0]==rows[1][0] and table.select_one('[rowspan="2"]'):
                rows[1]=rows[1][1:]
            if len(rows)==2 and len(rows[0])==len(rows[1])+1 and not table.select_one('[colspan]'):
                yield from aligned(label,rows[0][1:],[rows[0][0]]*len(rows[1]),rows[1],url)


def detailed_rows(rows,near,url):
    head=rows[0]
    if head in (['薬剤','内容','料金(税込)'],['薬剤','内容','料金']):
        for row in rows[1:]:
            if len(row)!=3:continue
            label,description,prices=row
            if not SINGLE.fullmatch(label) or risky(description) or STRENGTH.search(description) or MONEY.search(description):continue
            if re.fullmatch(r'(?:\s*\d+本\s*'+MONEY.pattern+r')+',prices):
                yield from pairs(label+' '+prices,head[-1],url)
    if near and len(head)==2 and '本数' in head[0] and head[1]=='価格':
        for row in rows[1:]:
            if len(row)!=2:continue
            m=re.fullmatch(STRENGTH.pattern+r'\s*[×x]\s*(\d+本)',row[0],re.I)
            tax=re.fullmatch('('+MONEY.pattern+r')/(週|月)\(税込('+MONEY.pattern+r')\)',row[1])
            if not m or not tax:continue
            n=units(m[2])
            if n!={'週':1,'月':4}[tax[2]]:continue
            raw=value(tax[1]+' (税込'+tax[3]+')',n)
            if raw:yield offer(dose(m),n,raw,' | '.join([near,*row]),url,'표시 기간·펜 수·세후 금액 대조')
    section=''
    for row in rows:
        if len(set(row))==1:
            section=row[0] if NAME.fullmatch(row[0]) else ''
        elif section:
            if len(row)!=2 or not re.fullmatch(STRENGTH.pattern+r'\s+\d[ヶかカヵ]月分',row[0],re.I):
                section=''
            else:
                yield from pairs(' '.join(row),section,url)


def estimate_rows(rows,url):
    # Use the explicit sale column, never the neighbouring monthly estimate.
    head=rows[0]
    if head==['お薬','容量','価格','1ヶ月分の 価格の目安','用量','備考']:
        for row in rows[1:]:
            if len(row)==6 and NAME.fullmatch(row[0]) and not risky(row[5]) and re.fullmatch(STRENGTH.pattern+r'\(1本\)',row[1],re.I):
                yield from pairs(row[1]+' '+row[2],row[0],url)


def checked_totals(doc,url):
    for cell in doc.select('td'):
        line=text(cell)
        if not line.startswith('・マンジャロ') or not safe(cell) or bad(text(cell.find_previous(HEADINGS))):continue
        if risky(line) or bad(text(cell.find_parent('table'))):continue
        for part in line.split('・')[1:]:
            m=re.fullmatch(SINGLE.pattern+r'\s*[x×](\d+本)\s*=\s*('+MONEY.pattern+r')\(税込み?\)\s*1本あたり('+MONEY.pattern+r')\(税込み?\)',re.sub(r'(?<=mg)x(?=\d)', '×',part.strip(),flags=re.I),re.I)
            if not m:continue
            n=units(m[2])
            raw=value(m[3],n)
            unit=value(m[4],1)
            if n and unit and raw==unit*n:
                yield dict(offer(dose(m),n,raw,m[0].split('1本あたり')[0].strip(),url,'총액과 펜당 금액 대조'),matched_pack_quote=part)
    for dt in doc.select('dt'):
        if not SINGLE.match(text(dt)) or not safe(dt.parent) or bad(text(dt.find_previous(HEADINGS))):continue
        if re.fullmatch(SINGLE.pattern+r'\(4本\)30日',text(dt),re.I):
            dd=next(consecutive(dt),None)
            if dd and dd.name=='dd':
                # Some sites leave dd open before the next dt. Retain all
                # text up to that boundary, including restrictions.
                chunks=[]
                for child in dd.children:
                    if child.name=='dt':break
                    chunks.append(text(child) if child.name else str(child))
                amount=clean(' '.join(chunks))
                if MONEY.fullmatch(amount) and value(amount,4):
                    yield offer(dose(SINGLE.match(text(dt))),4,value(amount,4),text(dt)+' | '+amount,url,'30일분 명시 펜 수')
        m=re.fullmatch(SINGLE.pattern+r'\s*\(1本('+MONEY.pattern+r')\)',text(dt),re.I)
        if not m:continue
        dd=next(consecutive(dt),None)
        if not dd or dd.name!='dd':continue
        p=re.fullmatch(r'(1[ヶかカヵ]月分\(4本\))\s*('+MONEY.pattern+r'(?:\(税込\))?)',text(dd))
        if p and value(m[2],1) and value(p[2],4)==4*value(m[2],1):
            yield dict(offer(dose(m),4,value(p[2],4),text(dt).split('(')[0]+' | '+text(dd),url,'월 총액과 펜당 금액 대조'),matched_pack_quote=text(dt.parent))



def labelled_lists(doc,url):
    for node in doc.select('p,li'):
        if not BRAND.search(node.get_text()) or not safe(node):continue
        label=text(node)
        heading=text(node.find_previous(HEADINGS))
        if node.name=='li' and node.contents and not node.contents[0].name:
            prefix=clean(node.contents[0])
            # A general section can discuss estimated treatment duration.
            # Require a separate exact drug-cost heading for the local list.
            if (PACK_TITLE.fullmatch(prefix) and text(node.parent.find_previous_sibling())=='お薬代(税込)'
                    and not bad(heading.replace('治療期間の目安',''))):
                yield from shared_rows(prefix,(text(s) for s in consecutive(node.contents[0])),url)
        if bad(heading):continue
        if NAME.fullmatch(label.lstrip('・')):
            for index,sibling in enumerate(consecutive(node)):
                line=text(sibling)
                if index>12 or sibling.name!='p':break
                if not line:continue
                if not MONEY.search(line) and re.match(r'※?\s*(用量|減量効果)',line) and not re.search(r'限定|初回|保険|割引|定期|税抜|税別',line):continue
                match=re.fullmatch(STRENGTH.pattern+r'\s*(\d+\s*本):('+MONEY.pattern+r'\(税込\))',line,re.I)
                if not match:break
                yield from explicit(label+' '+match[0][:match.start(2)].strip(),match[2],match[3],url,'판매 단위가 붙은 용량별 목록')
        if node.name=='p' and 'キット' in label and '税込' in heading:
            for part in label.split('・'):
                m=re.fullmatch(r'(マンジャロ皮下注\(週に\s*1\s*回、自己注射\))\s*(.+?)(?:\s*※\s*診察料、血液検査費用等が.*)?',part.strip())
                if not m:continue
                segments=re.split(r'(?=\s+(?:2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)\s*mg注)',m[2])
                for segment in segments:
                    strength=STRENGTH.match(segment.strip())
                    if not strength:continue
                    rest=segment.strip()[strength.end():]
                    if not re.fullmatch(r'注(?:\s*'+MONEY.pattern+r'\(\s*\d+\s*キット\))+',rest):continue
                    for price,count in re.findall('('+MONEY.pattern+r')\(\s*(\d+\s*キット)\)',rest):
                        yield from explicit(m[1]+' '+strength[0],count,price,url,'금액 뒤 키트 수량 대조')


def linked_offers(doc,url):
    seen=set()
    def candidates():
        for table in doc.select('table'):
            yield from table_rows(table,url)
        yield from blocks(doc,url)
        yield from runs(doc,url)
        yield from card_rates(doc,url)
        yield from labelled_lists(doc,url)
        yield from checked_totals(doc,url)
    for ev in candidates():
        key=ev['dose'],ev['pens'],ev['raw_yen'],ev['quote']
        if key not in seen:
            seen.add(key)
            yield ev


def isolate_verified_packs(doc,url,prices,proof):
    # The general reader can capture both packs in one quote. Only narrow
    # evidence for an identical price, dose and pack within that same quote.
    from price_integrity import trusted
    def valid(d,e):
        return trusted(dict(prices=prices,price_evidence={d:e},price_integrity='strict_v2'),d)
    pending={d for d,e in proof.items() if not valid(d,e)}
    if not pending:return
    compact=lambda s:re.sub(r'[\s|]+','',clean(s))
    def matched():
        from comparable_packs import pack_tables
        yield from pack_tables(doc,url)
        yield from checked_totals(doc,url)
        for table in doc.select('table'):
            yield from table_rows(table,url)
    for entry in matched():
        d=entry['dose']
        if d not in pending or not entry.get('matched_pack_quote'):continue
        old=proof[d]
        if any(old.get(k)!=entry[k] for k in ('raw_yen','pens','equivalent_12','source_url')):continue
        original=compact(old.get('quote',''))
        if entry['method']=='월 총액과 펜당 금액 대조':
            original=compact(old.get('full_quote') or old.get('quote',''))
        if compact(entry['matched_pack_quote']) not in original:continue
        if not all(compact(part) in original for part in entry['quote'].split('|')):continue
        narrow=dict(old,quote=entry['quote'],method=entry['method'],
                    matched_pack_quote=entry['matched_pack_quote'])
        if valid(d,narrow):
            proof[d]=narrow
            pending.remove(d)
