"""Additional explicit package layouts; retain the excerpt used at extraction."""
import re
from bs4 import BeautifulSoup
from price_layouts import clean, grid, yen, dose, evidence
from price_engine_v2 import BRAND, OTHER

D=r'(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)'
MONEY=r'([\d,]+)'
def quoted(d,n,amount,text,url,tax='원문 확인'):
    d=d.removesuffix('.0')
    raw=int(str(amount).replace(',',''))
    ev=evidence(d,n,raw,f'{d}mg | {n}本 | {raw:,}円',url,tax=tax)
    ev['full_quote']=text
    if tax=='세전 가격에 소비세 10% 가산':
        ev['equivalent_12']=round(round(raw*1.1)*12/n)
    return ev

def explicit_rows(soup,url):
    page=clean(soup.get_text(' ',strip=True))
    # Short, explicitly branded statements inside a single block.
    for node in soup.select('p,div,li,tr,dd'):
        text=clean(node.get_text(' ',strip=True))
        if len(text)>400 or not BRAND.search(text) or OTHER.search(text):
            continue
        for pattern,qty,tax in [
            (r'マンジャロ\s*'+D+r'\s*mg\s*1本\s*[\d,]+円\s*\(税抜\)\s*4本\s*'+MONEY+r'円\s*\(税抜\)',4,'세전 가격에 소비세 10% 가산'),
            (r'マンジャロ\s*'+D+r'\s*mg\s*1本\s*'+MONEY+r'円\s*\(週1回注射\)',1,'원문 확인'),
            (r'マンジャロ\s*'+D+r'\s*mg\s*4本\s*4週間分\s*'+MONEY+r'円',4,'원문 확인')]:
            for match in re.finditer(pattern,text):
                yield quoted(match[1],qty,match[2],match[0],url,tax)
    for table in soup.select('table'):
        rows=grid(table)
        title=table.find_previous(['h1','h2','h3','h4','p'])
        heading=clean(title.get_text(' ',strip=True)) if title else ''
        if OTHER.search(heading):
            continue
        for i,row in enumerate(rows):
            if not row or OTHER.search(' '.join(row)):
                continue
            text=' | '.join(row)
            if len(row)>=2 and BRAND.match(row[0]):
                for m in re.finditer(D+r'\s*mg\s*\(4週(?:間)?分\)\s*'+MONEY+r'円\s*\(税込\)',row[1]):
                    yield quoted(m[1],4,m[2],text,url,'세금 포함')
            if not BRAND.search(heading):
                continue
            if len(row)==2 and dose(row[0]):
                m=re.fullmatch(r'1本\s*¥\s*'+MONEY+r'\s*\+\s*税',row[1])
                if m:
                    yield quoted(dose(row[0]),1,m[1],text,url,'세전 가격에 소비세 10% 가산')
            if len(row)==3:
                d=re.match(D+r'\s*mg(?:\s|$)',row[0])
                amounts=re.fullmatch(r'¥\s*[\d,]+\s*¥\s*'+MONEY,row[2])
                if d and amounts and re.fullmatch(r'1本\s*\(約1週間分\)\s*4本\s*\(約1ヶ月分\)',row[1]):
                    yield quoted(d[1],4,amounts[1],text,url)
            if '通常' in row and 'お試し' in row:
                col=row.index('通常')
                for values in rows[i+1:]:
                    if len(values)<=col or col<2:
                        continue
                    unit=re.fullmatch(r'(1|2|4|8|12)本',values[col-2])
                    raw=yen(values[col])
                    if unit and raw and dose(values[0]):
                        yield quoted(dose(values[0]),int(unit[1]),raw,' | '.join(values),url)

def prepare(soup):
    # An introductory pack remains in the original response and notice history.
    for heading in soup.select('h1,h2,h3,h4,h5,h6'):
        if re.search(r'初診時パック料金|初回限定価格|旧料金表',heading.get_text(' ',strip=True)):
            for sibling in list(heading.next_siblings):
                if getattr(sibling,'name',None) in ('h1','h2','h3','h4','h5','h6'):
                    break
                sibling.extract()
    # Inconsistent month/pen labels invalidate the table's pack alignment.
    for table in soup.select('table'):
        rows=grid(table)
        if rows and '通常' in rows[0] and 'お試し' in rows[0]:
            # Expand row spans before dropping the trial column. Otherwise the
            # next dose inherits the preceding row's unit.
            remove=rows[0].index('お試し')
            doc=BeautifulSoup('', 'html.parser')
            table.clear()
            for i,row in enumerate(rows):
                tr=doc.new_tag('tr')
                for j,value in enumerate(row):
                    if j!=remove:
                        cell=doc.new_tag('th' if i==0 else 'td')
                        cell.string=value
                        tr.append(cell)
                table.append(tr)
        for cell in table.select('th'):
            m=re.fullmatch(r'([123])[ヶか]?月\s*\(\s*(\d+)\s*本\s*\)',clean(cell.get_text(' ',strip=True)))
            if m and int(m[1])*4!=int(m[2]):
                table.decompose()
                break
