"""Isolate regular purchases and effective revisions from conditional tariffs."""
import re
from linked_tariffs import (HEADINGS, NAME, SINGLE, STRENGTH, MONEY, bad,
                            consecutive, dose, grid, offer, safe, text, value)
from observations import source_day

MONTH = r'1[ヵヶかカ]月'
DATE = r'20\d\d年\d{1,2}月\d{1,2}日'
PRICE = r'(' + MONEY.pattern + r'(?:\s*\(税込み?\))?)'
EXCLUDED = re.compile(r'初回限定|会員限定|モニター限定|保険適用価格|先着|税別|税抜|旧料金|他院|期間限定|終了しました|販売停止')


def entry(match, pens, amount, quote, url, note, day=''):
    raw = value(amount, pens)
    if raw:
        item = offer(dose(match), pens, raw, quote, url, note)
        if day:
            item.update(source_date=day, review_note=day+' 적용 · '+note)
        yield item


def purchase_tables(doc, url):
    for table in doc.select('table'):
        if not re.search(r'定期|単回', text(table)) or not safe(table) or table.find_parent('table') or table.find('table'):
            continue
        rows = grid(table)
        title = text(table.find_previous(HEADINGS))
        before = text(table.find_previous_sibling())
        if len(rows)<2 or bad(title.replace('選べるプラン','')) or EXCLUDED.search(text(table.caption)+' '+before[:80]):
            continue
        head = [h.replace(' ','') for h in rows[0]]
        # Keep column indices from the expanded header, even for merged cells.
        if not EXCLUDED.search(title) and head.count('単回購入')==1 and '定期配送価格' in head and NAME.fullmatch(title):
            col = head.index('単回購入')
            if not col or len(rows[1])!=len(head) or not re.fullmatch(MONTH, rows[1][col]):
                continue
            if any('税抜' in field or '税別' in field for row in rows for field in row):continue
            for row in rows[2:]:
                m = SINGLE.fullmatch(row[0])
                if m and len(row)==len(head):
                    yield from entry(m,4,row[col],' | '.join([row[0],rows[0][col],rows[1][col],row[col]]),url,'단회 구매 · 초회 행사와 정기배송 제외')
        # Lists in one cell: an unqualified month must have distinct, explicitly
        # labelled subscription siblings. Never take the cheapest list item.
        for tr in table.select('tr'):
            cells = tr.find_all(['th','td'],recursive=False)
            if len(cells)!=2 or not (m:=SINGLE.fullmatch(text(cells[0]))):
                continue
            items = [text(li) for li in cells[1].select('li')]
            if ' '.join(items)!=text(cells[1]) or not any('定期配送' in x for x in items):
                continue
            regular = [x for x in items if '定期' not in x]
            if len(regular)==1 and (p:=re.fullmatch(MONTH+r'分\s+'+PRICE+r'/月',regular[0])):
                yield from entry(m,4,p[1],m[0]+' | '+regular[0],url,'일반 1개월 요금 · 정기배송 제외')
        if (m:=SINGLE.fullmatch(before)) and head[0]=='定期配送':
            for row in rows:
                if len(row)!=2 or not re.fullmatch(MONTH+r'\(4本\)',row[0]):
                    continue
                p = re.fullmatch(PRICE+r'\s*\('+PRICE+r'/本\)',row[1])
                if p and value(p[2],1) and value(p[1],4)==4*value(p[2],1):
                    yield from entry(m,4,p[1],' | '.join([before,row[0],p[1]]),url,'단회 구매 · 펜당 금액 대조')
        if head==['単位','価格']:
            brand = ''
            strength = None
            for row in rows[1:]:
                if len(row)!=2:
                    break
                if row[0]==row[1] or not row[1]:
                    strength = STRENGTH.fullmatch(row[0])
                    if not strength:
                        brand = 'マンジャロ' if row[0].startswith('マンジャロ ※1本から購入可能') and '年間定期' in row[0] else ''
                elif row[0]=='1本' and value(row[1],1):
                    continue
                elif brand and strength and row[0]=='4本セット':
                    p = re.fullmatch(PRICE+r'\s+定期:'+PRICE,row[1])
                    if p:
                        yield from entry(strength,4,p[1],' | '.join([brand,strength[0],row[0],p[1]]),url,'일반 세트 · 연간 정기배송 제외')
                    strength=None
                else:
                    brand=''
                    strength=None


def purchase_blocks(doc,url):
    for title in doc.find_all(HEADINGS):
        m = SINGLE.fullmatch(text(title))
        if not m or not safe(title):
            continue
        # The smallest card enclosing both prices has exactly one product.
        for card in list(title.parents)[:4]:
            line = text(card)
            if not MONEY.search(line):
                continue
            p = re.fullmatch(re.escape(m[0])+r' 1本 '+PRICE+r'/ (初回 )?4本 '+PRICE,line)
            if p and safe(card) and not bad(text(card.find_previous(HEADINGS))):
                if p[2]:
                    yield from entry(m,1,p[1],m[0]+' | 1本 '+p[1],url,'일반 단가 · 초회 4펜 행사 제외')
                else:
                    yield from entry(m,4,p[3],m[0]+' | 4本 '+p[3],url,'일반 4펜 세트')
            break
    for card in doc.select('li'):
        line = text(card)
        if '通常価格' not in line or not safe(card):
            continue
        m = SINGLE.match(line)
        if EXCLUDED.search(line) or not m or line.count('通常価格')!=1 or '今なら' not in line or len(STRENGTH.findall(line))!=1:
            continue
        regular = line.split('通常価格')[1].strip()
        p = re.fullmatch(r'1本あたり '+PRICE+' '+MONTH+r'分4本'+PRICE,regular)
        if p and value(p[1],1) and 4*value(p[1],1)==value(p[2],4):
            yield from entry(m,4,p[2],m[0]+' | 通常価格 | 4本 '+p[2],url,'일반가 · 기간 한정 행사 제외')
    for label in doc.find_all(string=re.compile('注射指導料')):
        title = label.parent
        while title.parent and text(title.parent)==text(title):
            title=title.parent
        if not safe(title) or bad(text(title.find_previous(HEADINGS))) or not re.fullmatch(r'費用\(税込み?、診察料・注射指導料込み\)',text(title)):
            continue
        for node in consecutive(title):
            line=text(node)
            m=SINGLE.match(line)
            if not m:
                break
            p=re.fullmatch(r'2本'+PRICE+r'\s*、\s*4本'+PRICE,line[m.end():].strip())
            if p:
                yield from entry(m,4,p[2],text(title)+' | '+m[0]+' | 4本 '+p[2],url,'진찰료·주사 지도료 포함')


def revisions(doc,url,at):
    for table in doc.select('table'):
        if '変更後' not in text(table) or not safe(table):
            continue
        rows=grid(table)
        if not rows or rows[0]!=['用量','変更前','変更後']:
            continue
        wrapper=table.parent if table.parent.name=='figure' else table
        title=wrapper.find_previous_sibling()
        label=text(title)
        if not title or not safe(title) or not re.fullmatch('■?マンジャロ'+MONTH+r' 新料金\(税込\)',label):
            continue
        notice=text(wrapper.parent)
        dates=re.findall('('+DATE+r')より[^。]{0,80}マンジャロ[^。]{0,24}価格を改定',notice)
        if len(dates)!=1 or EXCLUDED.search(notice) or not (day:=source_day(dates[0])) or day>at[:10]:
            continue
        for row in rows[1:]:
            if len(row)==3 and (m:=STRENGTH.fullmatch(row[0])) and value(row[1],4):
                yield from entry(m,4,row[2],' | '.join([label,row[0],'変更後',row[2]]),url,'개정 후 월 요금',day)
    for title in doc.select('p'):
        m=re.fullmatch(r'【新料金】\(('+DATE+r')~\)',text(title))
        if not m or not safe(title) or not (day:=source_day(m[1])) or day>at[:10]:
            continue
        if EXCLUDED.search(text(title.parent)):
            continue
        for node in consecutive(title):
            line=text(node)
            strength=SINGLE.match(line)
            if not strength:
                break
            p=re.fullmatch(r'4本:'+PRICE+r'\s*→\s*'+PRICE,line[strength.end():].strip())
            if p and value(p[1],4):
                yield from entry(strength,4,p[2],text(title)+' | '+strength[0]+' | 4本 '+p[2],url,'개정 후 4펜 요금',day)
    for block in doc.select('dd'):
        line=text(block)
        if 'マンジャロ' not in line or '→' not in line or not safe(block) or EXCLUDED.search(line):
            continue
        title=block.find_previous_sibling()
        if not title or title.name!='dt' or not safe(title) or 'マンジャロ' not in text(title) or EXCLUDED.search(text(title)):
            continue
        dates=re.findall('適用開始日:('+DATE+')',line)
        if len(dates)==1 and 'すべて診察料・税込' in line and (day:=source_day(dates[0])) and day<=at[:10]:
            for m in re.finditer(SINGLE.pattern+r'\(1セット/2本入り\):\(旧\)'+PRICE+r'\s*→\s*\(新\)'+PRICE+r'(?=\s|$)',line,re.I):
                if value(m[2],2):
                    yield from entry(m,2,m[3],m[0].split('(旧)')[0]+' (新)'+m[3],url,'개정 후 · 진찰료·세금 포함',day)
        # A publication date alone is insufficient. Require a completed
        # reduction and a current-as-of month in the very same notice.
        day=source_day(text(title))
        asof=re.search(r'(20\d\d)年(\d+)月時点',line)
        if (not day or day>at[:10] or not asof or day[:7]!=f'{asof[1]}-{int(asof[2]):02d}'
                or '下げました' not in text(title) or '(1か月4本分の費用)' not in line
                or re.search(r'適用開始|予定|キャンペーン|期間限定|\d+日より',line)):
            continue
        for m in re.finditer(SINGLE.pattern+r' '+PRICE+'→'+PRICE+r'(?=\s|$)',line.split('(1か月4本分の費用)')[1],re.I):
            if value(m[2],4) and value(m[3],4) and value(m[3],4)<value(m[2],4):
                yield from entry(m,4,m[3],'1か月4本分の費用 | '+m[0],url,day+' 인하 공지 기준')


def conditional_offers(doc,url,at):
    yield from purchase_tables(doc,url)
    yield from purchase_blocks(doc,url)
    yield from revisions(doc,url,at)
