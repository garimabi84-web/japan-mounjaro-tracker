"""Conservative recovery of explicitly cross-checked prices from official tables."""
import re
from bs4 import BeautifulSoup
from price_engine_v2 import norm, BRAND, OTHER, DOSE, YEN, INTRO, OLD, INCLUSIVE
from strict_price_parser import extract_with_evidence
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
                if amount<12000 or amount>1200000:continue
                proof={'dose':d,'raw_yen':raw,'pens':pens,'equivalent_12':amount,'quote':quote,'full_quote':joined[:800],'source_url':url,'source_type':kind,'unit_label':kind,'method':'월액·총액 또는 낱개·상자 교차검증','tax':'세금 포함 여부는 병원 안내 확인'}
                if d in found and found[d][0]!=amount:conflicts.add(d)
                found[d]=(amount,proof)
    return ({d:v[0] for d,v in found.items() if d not in conflicts},{d:v[1] for d,v in found.items() if d not in conflicts})

def recovery(html,url):
    diagnostics={}
    prices,proof=extract_with_evidence(html,url,diagnostics)
    pairs,ev=paired_prices(html,url)
    # Explicit independent cross-check outranks a single-price interpretation;
    # never merge disagreements into a different route/plan.
    for d,p in pairs.items():
        if d in diagnostics.get('conflicts',[]):continue
        if d not in prices:
            prices[d]=p;proof[d]=ev[d]
        elif prices[d]!=p:
            prices.pop(d,None);proof.pop(d,None)
    return prices,proof


def scoped_structured_prices(html,url,clinic,at):
    """Official clinic-specific layouts; all values are read live, never seeded."""
    from urllib.parse import urlsplit
    from datetime import date
    u=urlsplit(url)
    hosts={'light-visit':'light-clinic.com','light-online':'light-clinic.com','ehealth':'ehealthclinic.jp','mil':'milc.info','japan-net-clinic':'japannetclinic.com','modena':'modena-clinic.com','kichijoji':'kichijojiclinic.com'}
    if hosts.get(clinic)!=u.hostname:return {},{}
    soup=BeautifulSoup(html,'html.parser')
    text=norm(soup.get_text(' ',strip=True))
    if not BRAND.search(text):return {},{}
    if clinic=='ehealth':
        dm=re.search(r'(20\d{2})年(\d{1,2})月(\d{1,2})日より料金を改定',text)
        if not dm or date(*map(int,dm.groups()))>date.fromisoformat(at[:10]):return {},{}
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
    if clinic=='kichijoji':
        # Explicitly branded single-line entries in the current fee section.
        for m in re.finditer(r'マンジャロ\s*(2\.5|5(?:\.0)?|7\.5|10|12\.5|15)\s*mg\s*\(\s*4本\s*[=＝]\s*4週間分\s*\)\s*([\d,]+)\s*円',text):
            add(m[1].removesuffix('.0'),4,int(m[2].replace(',','')),m[0],'세금 포함 여부는 병원 안내 확인')
    if clinic=='modena':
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
            for j,cell in enumerate(row[1:],1):
                if j>=len(header):continue
                lab=header[j]; n=0; raw=None
                if clinic.startswith('light-') and re.fullmatch(r'お薬代\s*\(12本\)',lab):
                    m=re.fullmatch(r'(?:お薬代\s*\(12本\)\s*)?([\d,]+)円',cell)
                    unit=re.search(r'セット価格\s*:\s*1本\s*([\d,]+)円',row[0])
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
                        add(d,n,raw,' | '.join([row[0],lab,cell,header[header.index('来院')]+': '+row[header.index('来院')],header[header.index('オンライン')]+': '+row[header.index('オンライン')]]))
                        found[d][1].update({'visit_total_yen':visit,'online_total_yen':online,'route_total_yen':online if clinic=='light-online' else visit})
                        continue
                elif clinic=='ehealth' and lab=='改定後':
                    pack=re.fullmatch(r'(?:1ヶ月\s*\(4本\)|3ヶ月\s*\(12本\))',heading)
                    if pack:
                        n=4 if heading.startswith('1') else 12
                        raw=yen(cell)
                        if not raw and n==12:
                            m=re.fullmatch(r'([\d,]+)円\s*\(1ヶ月あたり\s*([\d,]+)円\)',cell)
                            if m and int(m[1].replace(',',''))==3*int(m[2].replace(',','')):raw=int(m[1].replace(',',''))
                elif clinic=='mil' and re.search(r'6箱セット\s*\(12本\)',lab):
                    m=re.fullmatch(r'¥\s*([\d,]+)\s*¥\s*([\d,]+)\s*/\s*本',cell)
                    if m:
                        total=int(m[1].replace(',','')); unit=int(m[2].replace(',',''))
                        if abs(total/12-unit)<1.01:n=12;raw=total
                elif clinic=='japan-net-clinic' and lab=='3개월 약값' and len(header)>=4 and '배송 포함 총액' in header:
                    raw=yen(cell)
                    if raw and len(row)>=4 and yen(row[2])==raw+11000 and yen(row[3])==raw+14300:n=12
                    else:raw=None
                if raw and n:
                    quote=f'{d}mg | {n}本 | {raw:,}円 (약값; {lab})'
                    add(d,n,raw,quote)
    if clinic in ('light-visit','light-online','ehealth','mil','japan-net-clinic','modena','kichijoji'):
        required={'light-visit':3,'light-online':3,'ehealth':4,'mil':6,'japan-net-clinic':6,'modena':6,'kichijoji':6}[clinic]
        if len([v for v,e in found.values() if v])<required:return {},{}
    return ({d:v for d,(v,e) in found.items() if v},{d:e for d,(v,e) in found.items() if v})

def self_test():
    h='<h2>マンジャロ</h2><table><tr><td>マンジャロ5mg</td><td>1本 6,000円（2本1箱 12,000円）</td></tr></table>'
    assert paired_prices(h,'https://example.com')[0]=={'5':72000}
    assert not paired_prices(h.replace('12,000','12,001'),'https://example.com')[0]
    h='<h2>マンジャロ</h2><table><tr><th>お薬</th><th>3ヶ月まとめ買い</th><th>6ヶ月まとめ買い</th></tr><tr><td>マンジャロ5mg（月4本 / 週1回）</td><td>16,170円/月（税込）総額48,510円</td><td>15,570円/月（税込）総額93,420円</td></tr></table>'
    assert paired_prices(h,'https://example.com')[0]=={'5':48510}
    assert not paired_prices(h.replace('48,510','48,511'),'https://example.com')[0]
    h='<h2>마운자로 가격</h2><table><tr><th>용량</th><th>4펜 가격(VAT 포함)</th></tr><tr><td>5mg</td><td>22,000엔</td></tr></table>'
    assert recovery(h,'https://example.com')[0]=={'5':66000}
    h='<h2>マンジャロ</h2><table><tr><th>用量</th><th>お薬代（12本）</th><th>来院</th><th>オンライン</th></tr>'+''.join(f'<tr><td>{d}mg セット価格：1本 {p:,}円</td><td>お薬代（12本） {p*12:,}円</td><td>{p*12+1100:,}円</td><td>{p*12+2200:,}円</td></tr>' for d,p in [('2.5',1900),('5',3800),('7.5',5700)])+'</table>'
    assert scoped_structured_prices(h,'https://light-clinic.com/price','light-visit','2026-11-30')[0]['5']==45600
    assert not scoped_structured_prices(h.replace('45,600','45,601'),'https://light-clinic.com/price','light-visit','2026-11-30')[0]
if __name__=='__main__':self_test()
