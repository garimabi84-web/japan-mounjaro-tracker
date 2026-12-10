"""Conservative recovery of explicitly cross-checked prices from official tables."""
import re
from bs4 import BeautifulSoup
from price_engine_v2 import norm, BRAND, OTHER, DOSE, YEN, INTRO, OLD, INCLUSIVE
DOSES=('2.5','5','7.5','10','12.5','15')

def paired_prices(html,url):
    found={}
    conflicts=set()
    soup=BeautifulSoup(html,'html.parser')
    for table in soup.select('table'):
        header=table.find_previous(['h1','h2','h3','h4'])
        heading=norm(header.get_text(' ',strip=True)) if header else ''
        rows=[[norm(c.get_text(' ',strip=True)) for c in tr.find_all(['th','td'],recursive=False)] for tr in table.select('tr')]
        rows=[r for r in rows if r]
        if not rows:continue
        labels=rows[0]
        for cells in rows:
            joined=' | '.join(cells)
            if not BRAND.search(joined+' '+heading) or OTHER.search(joined) or INTRO.search(joined) or OLD.search(joined):continue
            doses=list(DOSE.finditer(joined))
            if len(doses)!=1:continue
            d=str(float(doses[0][1])).removesuffix('.0')
            for j,cell in enumerate(cells):
                label=labels[j] if j<len(labels) and cells!=labels else ''
                # Monthly + total must explicitly agree within the 3-month column.
                if re.search(r'3\s*(?:ヶ月|か月|カ月|개월)\s*(?:まとめ買い|分|総額|총액)?',label) and not re.search(r'6\s*ヶ月|12\s*ヶ月|初回|初月',label):
                    m=re.fullmatch(r'\s*([\d,]+)\s*円\s*/\s*月\s*(?:\(税込\))?\s*総額\s*([\d,]+)\s*円\s*',cell)
                    if m and int(m[2].replace(',',''))==3*int(m[1].replace(',','')) and re.search(r'月\s*4\s*本',joined):
                        raw=int(m[2].replace(',','')); pens=12
                    else:continue
                    quote=' | '.join([cells[0],label,cell])
                    # Use an explicit monthly evidence field, not a contradictory 4+12 quantity fragment.
                    quote=f'{d}mg | {label} | {cell}'
                    raw=int(m[1].replace(',','')); kind='3개월 계약 월액'; amount=3*raw
                else:
                    # Unit pair with a 2-pen box total: never choose one amount without cross-check.
                    m=re.fullmatch(r'\s*1\s*本\s*([\d,]+)\s*円\s*\(\s*2\s*本\s*1\s*箱\s*([\d,]+)\s*円\s*\)\s*(?:BMI\s*[\d.]+\s*以上の方のみ)?\s*',cell)
                    if not m or int(m[2].replace(',',''))!=2*int(m[1].replace(',','')):continue
                    raw=int(m[1].replace(',',''));pens=1;kind='명시된 펜·주수/기간';amount=raw*12
                    quote=f'{d}mg | 1本 {raw:,}円'
                if amount<=0:continue
                proof={'dose':d,'raw_yen':raw,'pens':pens,'equivalent_12':amount,'quote':quote,'full_quote':joined[:800],'source_url':url,'source_type':kind,'unit_label':kind,'method':'월액·총액 또는 낱개·상자 교차검증','tax':'세금 포함 여부는 병원 안내 확인'}
                if d in found and found[d][0]!=amount:conflicts.add(d)
                found[d]=(amount,proof)
    return ({d:v[0] for d,v in found.items() if d not in conflicts},{d:v[1] for d,v in found.items() if d not in conflicts})

