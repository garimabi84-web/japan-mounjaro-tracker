"""Evidence for one-off packs and explicit three-month totals on official pages."""
import re
from datetime import date
from observations import source_day
from linked_tariffs import (HEADINGS, MONEY, SINGLE, STRENGTH, bad, consecutive,
                            dose, grid, offer, safe, text, value)

YEN = '('+MONEY.pattern+')'
BRAND_ONLY = re.compile(r'^マンジャロ(?:[|(\s]|$)')
BLOCKED = re.compile(r'キャンペーン|初回限定|定期限定|他院|会員限定|旧価格|受付停止|税抜|税別')


def quote(m, n, cell, context, url, note):
    raw = value(cell,n)
    if raw:
        yield offer(dose(m),n,raw,' | '.join([context,m[0],cell]),url,note)


def totals(table,rows,url):
    head=rows[0]
    if head[0]=='購入プラン' and len(head)>1:
        strengths=[STRENGTH.fullmatch(label) for label in head[1:]]
        if not all(strengths) or len(set(map(dose,strengths)))!=len(strengths):return
        for index,row in enumerate(rows):
            if index<2 or len(row)!=len(head) or not re.fullmatch(r'まとめ買い\s*6箱セット\s*\(12本入\)',row[0]):continue
            single=rows[index-1]
            if set(rows[index-2])!={'単回購入'} or len(single)!=len(head) or not re.fullmatch(r'単回購入\s*1箱\s*\(2本入\)',single[0]):continue
            for m,small,cell in zip(strengths,single[1:],row[1:]):
                box=value(small,2)
                total=value(cell,12)
                if box and total and box<=total<=6*box:
                    yield from quote(m,12,cell,'単回購入 | '+row[0],url,'단회 구매 6상자 총액 · 정기배송 제외')
    if head in (['容量','1ヶ月分','2ヶ月分','3ヶ月分'],['用量','1ヶ月分','2ヶ月分','3ヶ月分']):
        context=text(table.parent.parent)
        rounded='百円単位で切り上げ' in context
        included='診察料込みの税込価格' in context
        for row in rows[1:]:
            if len(row)!=4 or not (m:=STRENGTH.fullmatch(row[0])):continue
            parts=re.fullmatch(YEN+r'\s*\(1[かヶカヵ]月あたり'+YEN+r'\)',row[3])
            if not parts:continue
            total,monthly=value(parts[1],12),value(parts[2],4)
            if not total or not monthly:continue
            if total!=monthly*3 and not (rounded and ((total+299)//300)*100==monthly):continue
            note='3개월 총액 · 월평균 대조'+(' · 진찰료·세금 포함' if included else '')
            for e in quote(m,12,parts[1],'マンジャロ | '+head[3],url,note):
                yield dict(e,full_quote=' | '.join([row[0],head[3],row[3]]))


def pack_tables(doc,url):
    title=text(doc.title)
    dedicated=BRAND_ONLY.match(title) and not BLOCKED.search(title) and not re.search('ウゴービ|ゼップバウンド|比較',title)
    for t in doc.select('table'):
        if not safe(t) or t.find_parent('table') or t.find('table') or not MONEY.search(text(t)):continue
        heading=text(t.find_previous(HEADINGS))
        if bad(heading.replace('料金プラン','料金')) or BLOCKED.search(text(t.caption)):continue
        rows=grid(t)
        if not rows:continue
        head=rows[0]
        if dedicated and not BLOCKED.search(text(t)):
            yield from totals(t,rows,url)
            for row in rows:
                if len(row)!=3 or not (m:=STRENGTH.fullmatch(row[0])):continue
                if not re.fullmatch(r'1本\(約1週間分\) 4本\(約1ヶ月分\)',row[1]):continue
                p=re.fullmatch(YEN+' '+YEN,row[2])
                if p and value(p[1],1) and value(p[2],4) and value(p[1],1)<=value(p[2],4)<=4*value(p[1],1):
                    yield from quote(m,4,p[2],'マンジャロ | 4本(約1ヶ月分)',url,'병렬 수량과 금액 순서 대조')
        if head==['施術内容/回数','1回'] and not BLOCKED.search(text(t)):
            for row in rows[1:]:
                if len(row)!=2 or not re.fullmatch(SINGLE.pattern+r'\(4週間分\)',row[0],re.I):continue
                yield from quote(SINGLE.match(row[0]),4,row[1],'4週間分',url,'4주분 요금 · 2주분 제외')
        if head==['薬品名','料金','備考']:
            for row in rows[1:]:
                if len(row)!=3 or not (m:=SINGLE.fullmatch(row[0])):continue
                pen=re.fullmatch('1本 '+YEN,row[1])
                pair=re.fullmatch(r'※\s*2本 1セット\('+YEN+r'\)[~〜]',row[2])
                if pen and pair and value(pen[1],1) and value(pair[1],2)==2*value(pen[1],1):
                    for e in quote(m,2,pair[1],'2本 1セット',url,'최소 2펜 세트 · 펜당 단가 대조'):
                        yield dict(e,matched_pack_quote=row[2])
        if re.fullmatch(r'マンジャロGLP-1\(メディカルダイエット\)',heading) and not BLOCKED.search(text(t)):
            for row in rows:
                if len(row)!=4 or row[0]!=row[1] or row[2]!=row[3]:continue
                if not re.fullmatch('GLP-1 '+STRENGTH.pattern+r'\(4本\)',row[0],re.I):continue
                if '税込' in row[2]:
                    yield from quote(STRENGTH.search(row[0]),4,row[2],heading+' | 4本',url,'4펜 세금 포함 금액')
        prev=t.find_previous_sibling()
        if prev and text(prev).startswith('※') and text(prev.find_previous_sibling()).startswith('マンジャロ (皮下注射'):
            if '診察料、税込' in text(t.parent) and safe(prev) and safe(prev.find_previous_sibling()):
                for row in rows:
                    if len(row)==2 and re.fullmatch(STRENGTH.pattern+'皮下注',row[0],re.I):
                        p=re.fullmatch('1本 '+YEN,row[1])
                        if p:yield from quote(STRENGTH.match(row[0]),1,p[1],'マンジャロ | 1本',url,'진찰료·세금 포함 · 주문 조건 행 제외')
        section=t.find_parent('section')
        if section and heading=='薬剤の費用・詳細':
            prior=section.find_previous_sibling()
            if prior and safe(prior) and re.match(r'当院の治療薬\s*💉?\s*マンジャロ',text(prior)) and not re.search('ゼップバウンド|ウゴービ|オゼンピック',text(prior)):
                for row in rows:
                    if len(row)!=2 or row[0]!='費用(税込) 【自費診療】 診察料込' or not row[1].endswith('(4週分)'):continue
                    pairs=list(re.finditer(STRENGTH.pattern+r'\s*:\s*'+YEN,row[1],re.I))
                    if ' '.join(p[0] for p in pairs)!=row[1][:-5].strip():continue
                    for p in pairs:
                        yield from quote(STRENGTH.match(p[0]),4,p[2],'マンジャロ | '+row[0]+' | (4週分)',url,'진찰료 포함 4주분')
        if head==['注射','価格(税込)']:
            page=text(doc)
            if '注射型GIP/GLP-1薬「マンジャロ」' not in page or '1キットは1週間分' not in page or re.search('ゼップバウンド|ウゴービ|オゼンピック',page):continue
            for row in rows[1:]:
                if len(row)==2 and re.fullmatch(STRENGTH.pattern+' 1キット',row[0],re.I):
                    yield from quote(STRENGTH.match(row[0]),1,row[1],'注射型GIP/GLP-1薬「マンジャロ」 | 1キット',url,'주사제 1키트 · 1주분')


def block_offers(doc,url,at):
    for node in doc.select('ul'):
        prev=node.find_previous_sibling()
        if not prev or not safe(prev) or not safe(node):continue
        heading=text(node.find_previous(HEADINGS))
        if heading=='マンジャロ(週1回皮下注射)' and re.fullmatch('費用\\(診察・カウンセリング料が別途[0-9,]+円かかります\\)',text(prev)):
            for li in node.find_all('li',recursive=False):
                p=re.fullmatch(STRENGTH.pattern+' 4本:'+YEN,text(li),re.I)
                if p:yield from quote(STRENGTH.match(p[0]),4,p[2],heading+' | 4本',url,'4펜 약값 · 진찰·상담료 별도')
        if re.fullmatch(r'🔹?ダイエット注射料金 1本あたり',text(prev)):
            p=re.fullmatch(SINGLE.pattern+' '+YEN+r'\(税込\) 糖尿病適応薬剤',text(node),re.I)
            if p:yield from quote(SINGLE.match(p[0]),1,p[2]+'(税込)',text(prev),url,'1펜 요금 · 진찰료 별도')
    for token in doc.find_all(string=re.compile('マンジャロ')):
        node=token.parent
        if len(token)>180 or not safe(node) or node.find_parent('table'):continue
        line=text(node)
        if len(line)>200:continue
        if line=='マンジャロ (1本あたり) (4本あたり)':
            while node.parent and text(node.parent)==line:node=node.parent
            published=source_day(text(node.parent.find_previous_sibling()))
            notice=text(node.parent)
            starts=re.findall(r'(\d{1,2})月(\d{1,2})日処方分 よりマンジャロの価格',notice)
            if not published or len(starts)!=1 or BLOCKED.search(notice):continue
            try:
                begins=date(int(published[:4]),*map(int,starts[0])).isoformat()
            except ValueError:
                continue
            if not published<=begins<=at[:10]:continue
        elif bad(text(node.find_previous(HEADINGS))):continue
        estimate=re.fullmatch(SINGLE.pattern+r':1本 '+YEN+r'\(4週間分の目安 '+YEN+r'\)',line,re.I)
        if estimate and value(estimate[2],1) and value(estimate[2],1)*4==value(estimate[3],4):
            yield from quote(SINGLE.match(line),1,estimate[2],'1本',url,'1펜 판매가 · 4주 추정액 대조')
        p=re.fullmatch(SINGLE.pattern+' 2回分1箱'+YEN,line,re.I)
        if p:yield from quote(SINGLE.match(line),2,p[2],'2回分1箱',url,'2회분 1상자')
        if line=='マンジャロ (1本あたり) (4本あたり)':
            for sibling in consecutive(node):
                p=re.fullmatch(STRENGTH.pattern+' '+YEN+' '+YEN,text(sibling),re.I)
                if not p or not value(p[2],1) or 4*value(p[2],1)!=value(p[3],4):break
                for e in quote(STRENGTH.match(p[0]),4,p[3],'マンジャロ | 4本あたり',url,begins+' 적용 · 방문 4펜 약값'):
                    yield dict(e,source_date=begins)
    for token in doc.find_all(string=re.compile('再診料')):
        line=' '.join(str(token).split())
        if len(line)>180 or not safe(token.parent):continue
        p=re.fullmatch(r'※再診料\('+YEN+r'\)\+'+SINGLE.pattern+r' 2キット\('+YEN+r'\) or 4キット\('+YEN+r'\)='+YEN+' or '+YEN,line,re.I)
        if p:
            amounts=[value(p[j],1) for j in (1,3,4,5,6)]
            if all(amounts) and amounts[0]+amounts[1]==amounts[3] and amounts[0]+amounts[2]==amounts[4]:
                yield from quote(SINGLE.search(line),4,p[4],'4キット',url,'4키트 약값 · 재진료 포함 합계 대조')
    for node in doc.select('span'):
        line=text(node)
        if '1キット(1週間分)' not in line or not safe(node):continue
        p=re.fullmatch(STRENGTH.pattern+r' 1キット\(1週間分\) '+YEN,line,re.I)
        if not p:continue
        context=text(node.parent).split(line)[0][-550:]
        if re.search(r'マンジャロ.{0,300}用量 内容 料金',context) and not re.search('ゼップバウンド|ウゴービ|オゼンピック|初回限定',context.split('マンジャロ')[-1]):
            yield from quote(STRENGTH.match(line),1,p[2],'マンジャロ | 1キット(1週間分)',url,'1키트 · 1주분')


def comparable_offers(doc,url,at):
    yield from pack_tables(doc,url)
    yield from block_offers(doc,url,at)
    yield from checked_units(doc,url)


def reconcile_week_rows(doc,url,prices,proof,diag):
    """Correct only conflicts explained entirely by a visit-count column."""
    if 'ambiguous_quantity' not in diag.get('layout_issues',[]):return
    for t in doc.select('table'):
        if not safe(t) or bad(text(t.find_previous(HEADINGS))) or t.find('table') or BLOCKED.search(text(t)):continue
        rows=grid(t)
        if not rows or rows[0]!=['施術内容/回数','1回']:continue
        for d in diag.get('raw_conflicts',{}):
            if d in proof or d in prices:continue
            by_week={}
            for row in rows[1:]:
                if len(row)!=2:continue
                m=re.fullmatch(SINGLE.pattern+r'\(([24])週間分\)',row[0],re.I)
                if m and dose(m)==d and value(row[1],int(m[2])):
                    by_week.setdefault(m[2],[]).append(row)
            if sorted(by_week)!=['2','4'] or any(len(v)!=1 for v in by_week.values()):continue
            amounts={value(v[0][1],int(w))*12 for w,v in by_week.items()}
            if len(amounts)!=2 or set(diag['raw_conflicts'][d])!=amounts:continue
            if d in diag.get('conflicts',[]) and set(diag.get('conflict_prices',{}).get(d,[]))!=amounts:continue
            if diag.get('conflict_evidence',{}).get(d):continue
            label,cell=by_week['4'][0]
            proof[d]=offer(d,4,value(cell,4),label+' | '+cell,url,'4주분 요금 · 1회 열은 방문 횟수')
            prices[d]=proof[d]['equivalent_12']
            if d in diag.get('conflicts',[]):diag['conflicts'].remove(d)
            diag.get('conflict_prices',{}).pop(d,None)
            if not diag.get('conflicts') and diag.get('reason')=='price_evidence_unresolved':diag.pop('reason')

def pretax(m,n,cell,source,url):
    raw=value(cell,n)
    if raw:
        note='세전 약값 · 소비세 10% 가산 추정'
        yield dict(offer(dose(m),n,raw,source,url,note),tax='세전 가격에 소비세 10% 가산',
                   equivalent_12=round(round(raw*1.1)*12/n))


def checked_units(doc,url):
    for dl in doc.select('dl'):
        if not dl.dt or not dl.dd or not safe(dl) or bad(text(dl.find_previous(HEADINGS))):continue
        label,details=text(dl.dt),text(dl.dd)
        m=SINGLE.fullmatch(label)
        if not m or text(dl)!=label+' '+details:continue
        pair=re.fullmatch(r'1本\s*'+YEN+r'\(税抜\)\s*4本\s*'+YEN+r'\(税抜\)',details)
        if pair and value(pair[1],1) and value(pair[2],4) and value(pair[1],1)<=value(pair[2],4)<=4*value(pair[1],1):
            yield from pretax(m,4,pair[2],label+' | '+details[details.index('4本'):],url)

    for t in doc.select('table'):
        if t.find('table') or t.find_parent('table') or not safe(t) or t.caption:continue
        h=t.find_previous(HEADINGS)
        title=text(h)
        rows=grid(t)
        if not rows:continue
        if re.fullmatch(r'(?:料金|価格)\(税(?:抜|別)\)',title) and rows[0] in (['用量','料金(1本あたり)'],['容量','価格(1本あたり)']):
            section=h.find_previous(HEADINGS[:HEADINGS.index(h.name)])
            product=text(section)
            minimum=text(t.find_previous_sibling())
            if not product.startswith('マンジャロ') or bad(product) or not safe(section):continue
            if not re.fullmatch(r'※?2本単位(?:での販売(?:となります|です)?)?。?',minimum):continue
            if not text(t.parent).startswith(title+' '+minimum+' '+text(t)+' ※マンジャロは'):continue
            for row in rows[1:]:
                if len(row)!=2 or not (m:=STRENGTH.fullmatch(row[0])) or not MONEY.fullmatch(row[1]):continue
                yield from pretax(m,1,row[1],' | '.join([product,title,minimum,rows[0][1],*row]),url)
        if not re.fullmatch(r'(?:価格|費用|料金)\((?:全て)?税込(?:価格)?\)',title):continue
        for row in rows:
            if len(row)!=2 or not (m:=SINGLE.fullmatch(row[0])):continue
            # Only use a separately labelled four-pen endpoint if the annual unit price agrees.
            pair=re.fullmatch(r'(?:1か月分){1,2}\((?:1週間に1度皮下注射 )?4本入り\) '+YEN+
                              r'\s*[〜~]\s*12ヶ月分\((?:1週間に1度皮下注射 )?48本入り\) '+YEN,row[1])
            if pair and value(pair[1],4) and value(pair[2],48)==12*value(pair[1],4):
                source=' | '.join([title,row[0],row[1][:pair.end(1)]])
                yield dict(offer(dose(m),4,value(pair[1],4),source,url,'4펜 약값 · 연간 48펜 단가 대조'),
                           full_quote=' | '.join(row))

    for p in doc.select('p'):
        if '(マンジャロ)' not in text(p) or not safe(p) or bad(text(p.find_previous(HEADINGS))):continue
        # A misplaced thousands separator is never used as the source amount.
        lines=text(p).split('(マンジャロ)')
        if len(lines)!=2 or not lines[0].endswith('GLP-1皮下注射') or bad(text(p).replace('※別途自己注射の指導料あり','')):continue
        parts=lines[1].split('※別途自己注射の指導料あり')
        if len(parts)<2 or parts[-1]:continue
        for line in parts[:-1]:
            m=re.fullmatch(STRENGTH.pattern+r'\s*1本\s*'+YEN+r'\(税込\)1か月(\d+,\d{3,4})円',line.strip(),re.I)
            if not m:break
            raw=value(m[2],1)
            if raw and int(m[3].replace(',',''))==4*raw:
                source='(マンジャロ) | '+m[0][:m.end(2)]+'(税込) | ※別途自己注射の指導料あり'
                yield offer(dose(m),1,raw,source,url,'1펜 약값 · 주사 지도료 별도')
