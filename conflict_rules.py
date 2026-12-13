"""Normalize verified offers using local headings, pack arithmetic and explicit revisions."""
import re
from datetime import date
from observations import source_day
from linked_tariffs import HEADINGS,STRENGTH,SINGLE,grid,text,dose,safe
from price_layouts import evidence,yen


def external_review(doc):
    title=text(doc.title)
    if not re.search('マンジャロ|マウンジャロ',title):return False
    body=text(doc)
    return (body.count('クリニック名')>=2 and 'おすすめクリニック' in body or
            '口コミ' in title and '評判' in title and 'おすすめクリニック' in body)


def clear(d,prices,proof,diag):
    prices.pop(d,None)
    proof.pop(d,None)
    for key in ('conflict_prices','conflict_evidence'):
        diag.get(key,{}).pop(d,None)
    if d in diag.get('conflicts',[]):diag['conflicts'].remove(d)


def total(m,n,raw,quote,url,note,day=''):
    e=evidence(dose(m),n,raw,quote,url,tax='원문 확인')
    e.update(review_note=note,method=note)
    if day:e['effective_day']=day
    return e


def exact_rows(doc,url,at,body):
    tax_header=None
    for t in doc.select('table'):
        if not safe(t) or t.find('table') or t.find_parent('table'):continue
        h=t.find_previous(HEADINGS)
        title=text(h)
        rows=grid(t)
        if not rows:continue
        head=rows[0]
        if title=='マンジャロ' and head[1:]==['本数','税別','税込']:
            tax_header=h
        if tax_header is not None and h is tax_header:
            for row in rows:
                if len(row)!=4 or not (m:=STRENGTH.fullmatch(row[0])):continue
                if not re.fullmatch(r'1[ヶかカ]月分\(4本\)',row[1]):continue
                pre,inc=map(yen,row[2:])
                if pre and inc and abs(pre*11-inc*10)<=10:
                    yield total(m,4,inc,' | '.join([title,*row[:2],'税込',row[3]]),url,'세금 포함 4펜 기준')
        if head[-2:]==['新しい料金','値下げ額'] and '今の料金' in head and len(head)==4:
            interval=re.search(r'適用期間\s*(20\d\d年\d+月\d+日).{0,10}?[〜~]\s*(20\d\d年\d+月\d+日)',body)
            for row in rows[1:]:
                if len(row)!=4 or not (m:=re.fullmatch(SINGLE.pattern+r'\s*4本/4週間分',row[0],re.I)):continue
                old,new=map(yen,row[1:3])
                delta=re.match(r'[−-]([\d,]+円)',row[3])
                if not delta or not old or not new or old-new!=yen(delta[1]):continue
                if not interval or not source_day(interval[1]) or not source_day(interval[1])<=at[:10]<=source_day(interval[2]):continue
                yield total(m,4,new,' | '.join([row[0],head[2],row[2]]),url,'기간 내 개정가 · 차액 대조',source_day(interval[1]))
        if head==['용량','1펜','4펜','8펜 2개월분','12펜 3개월분'] and '마운자로' in text(t.caption):
            caption=text(t.caption)
            day=source_day(caption)
            if not day or day>=at[:10] or '새 요금표' not in caption or '세금 포함' not in caption:continue
            for row in rows[1:]:
                if len(row)!=5 or not (m:=STRENGTH.fullmatch(row[0])):continue
                pair=re.fullmatch(r'([\d,]+)엔 1펜당 ([\d,]+)엔',row[4])
                regular=re.fullmatch(r'([\d,]+)엔',row[2])
                if not pair or not regular:continue
                raw,unit,four=[yen(x,True) for x in (*pair.groups(),regular[1])]
                if raw and unit and four and raw==unit*12<=four*3:
                    note='12펜 세트'
                    if re.search(r'12펜 세트.{0,32}현금만',body):note+=' · 엔화 현금 전용'
                    if '첫 처방은 2.5mg 최대 4펜' in body:note+=' · 첫 처방 제외'
                    yield total(m,12,raw,' | '.join([row[0],head[4],pair[1]+'엔']),url,note,day)
        for row in rows:
            if len(row)!=2 or row[0].count('マンジャロ')<2:continue
            label=re.compile(SINGLE.pattern+r'\s*4本\s*4週間分',re.I)
            matches=list(label.finditer(row[0]))
            cells=row[1].split()
            if label.sub('',row[0]).strip() or len(matches)!=len(cells) or not all(map(yen,cells)):continue
            if len({dose(m) for m in matches})!=len(matches):continue
            for m,cell in zip(matches,cells):
                yield total(m,4,yen(cell),re.sub(r'mg(?=4本)','mg ',m[0],flags=re.I)+' | '+cell,url,'용량·금액 병렬 순서 대조')
    # Require both explicit labels and a valid effective date on the same notice.
    for match in re.finditer(r'旧価格([^★]{1,220}?)新価格(.{1,220}?)変更実施日\s*:\s*R(\d+)年(\d+)月(\d+)日',body):
        try:day=date(2018+int(match[3]),int(match[4]),int(match[5])).isoformat()
        except ValueError:continue
        if day>at[:10]:continue
        for m in re.finditer(SINGLE.pattern+r'\(1本\):\s*(\d{1,3}[、,]\d{3}円)\(税込\)',match[2],re.I):
            if m[1]+'mg(1本)' not in match[1]:continue
            cell=m[2].replace('、',',')
            e=total(m,1,yen(cell),'新価格 | '+m[0].replace('、',','),url,'개정 후 세금 포함 단가',day)
            e['full_quote']=m[0]
            yield e


def note(e,body,title):
    q=e['quote']
    for pattern,label in [('定期便送料込み','정기배송 포함'),('通常送料込み|通常送料の合計','일반 배송 포함'),
                          ('薬剤費|薬剤代','약값'),('情報通信料','온라인 · 배송·통신료 포함'),
                          ('再診','재진'),('定期価格','정기구독'),('通常価格','일반가'),
                          ('ご紹介','소개 할인')]:
        if re.search(pattern,q):return label
    if '初診 用量' in body and '再診 用量' in body and e['pens']==12:
        for label,part in zip(('초진','재진'),body.split('初診 用量',1)[1].split('再診 用量',1)):
            if re.search(r'(?<![.\d])'+re.escape(e['dose'])+r'mg (?:—|[\d,]+) [\d,]+ '+format(e['raw_yen'],',')+r'(?!\d)',part[:205]):
                return label
    if 'マンジャロ体験キャンペーン' in body and 'OFF' in q:return '체험 행사'
    if 'オンライン診療' in title:return '온라인'
    if '4本処方 合計' in q and '再診料+検査料' in body:return '대면 · 검사 포함'
    if '対面診療' in body and 'オンライン診療との' not in title and '配送料' in body:return '일반 진료표'

    return ''


def refine(pages,parsed,at):
    """Reconcile only evidence reached by the official scanner, before cross-page ranking."""
    days={}
    for (url,_,doc),(prices,proof,diag) in zip(pages,parsed):
        if not (proof or diag.get('conflicts')):continue
        if diag.get('dynamic_status')=='verified':continue
        if external_review(doc):
            prices.clear()
            proof.clear()
            diag.clear()
            diag['reason']='external_clinic_comparison'
            continue
        body=text(doc)
        title=text(doc.title)
        offers=list(exact_rows(doc,url,at,body))
        for e in offers:
            d=e['dose']
            if sum(x['dose']==d for x in offers)!=1:continue
            if d not in proof and d not in diag.get('conflicts',[]):continue
            prior=proof.get(d)
            clear(d,prices,proof,diag)
            if (prior and prior['pens']==4 and '12펜 세트' in e['review_note']
                    and '신용카드는 세트 할인 없이 일반 가격으로 최대 12펜' in body
                    and '4펜' in prior['quote'] and '새 요금표' in prior['quote']
                    and prior['equivalent_12']>e['equivalent_12']):
                prior['review_note']='카드 일반가 · 4펜 기준 환산'
                diag.setdefault('conflicts',[]).append(d)
                diag.setdefault('conflict_prices',{})[d]=[e['equivalent_12'],prior['equivalent_12']]
                diag.setdefault('conflict_evidence',{})[d]=[e,prior]
                days[d]=e['effective_day']
                continue
            proof[d]=e
            prices[d]=e['equivalent_12']
        # A dated revision must apply to the same dose and amount.
        for d,e in list(proof.items()):
            q=e['quote']
            day=''
            if '3か月分・12本' in q:
                for t in doc.select('table'):
                    h=text(t.find_previous(HEADINGS))
                    if h.startswith('新料金表') and all(part.strip() in text(t) for part in q.split('|')):
                        day=source_day(h)
            if '1本' in q and 'mg)' in q:
                m=re.search(r'マンジャロ\('+re.escape(q)+r'.{0,210}?仕入れ値が下がったため、(20\d\d/\d+/\d+)より金額を下げました',body)
                if m:day=source_day(m[1])
            if '改定後のご料金' in body and 'マンジャロ' in q:
                m=re.search(r'(20\d\d)/\d+/\d+.{0,160}?マンジャロ.{0,25}?(\d+)月(\d+)日.{0,35}改定後のご料金(.{0,130})',body)
                if m and all(part.strip() in m[4] for part in q.split('|')):
                    day=source_day('/'.join(m.groups()[:3]))
            if day:
                if day>at[:10]:
                    clear(d,prices,proof,diag)
                    continue
                e.update(effective_day=day,review_note=day+' 개정가')
            if e.get('effective_day'):days[d]=max(days.get(d,''),e['effective_day'])
            if '税込' not in q and '¥' in q:
                # A short quote may have dropped the immediately following gross amount.
                for part in re.finditer(r'マンジャロ\s*※?'+re.escape(d)+r'(?:\.0)?mg\s*4本\s*(¥\s*[\d,]+)\(税込(¥\s*[\d,]+)\)',body):
                    net,gross=map(yen,part.groups())
                    if net==e['raw_yen'] and e['pens']==4 and gross and abs(gross*10-net*11)<=10:
                        e.update(raw_yen=gross,equivalent_12=gross*3,quote=part[0],tax='세금 포함',review_note='세금 포함')
                        prices[d]=gross*3
            if not e.get('review_note'):e['review_note']=note(e,body,title)
            if 'マンジャロ皮下注射' in q and '1本' in q and not e.get('review_note'):
                e['review_note']='공지 금액 · 적용일 확인 필요' if '●マンジャロ' in q else '진료 요금표'
        for d,items in list(diag.get('conflict_evidence',{}).items()):
            for e in items:e['review_note']=e.get('review_note') or note(e,body,title)
            # Exclude case histories only if the quoted amount is in an actual case breakdown.
            def case(e):
                q=e['quote']
                return ('4週間:' in q and any(q in m[0] for m in re.finditer(r'治療費用内訳.{0,240}?症例の詳しい経過',body)))
            remaining=[e for e in items if not case(e)]
            if items and not remaining:
                clear(d,prices,proof,diag)
            elif remaining and len(remaining)<len(items) and len({e['equivalent_12'] for e in remaining})==1:
                clear(d,prices,proof,diag)
                proof[d]=remaining[0]
                prices[d]=remaining[0]['equivalent_12']
        if proof and not diag.get('conflicts'):diag.pop('reason',None)
    if not days:return
    for (_,_,doc),(prices,proof,diag) in zip(pages,parsed):
        body=text(doc)
        for d,day in days.items():
            e=proof.get(d)
            if e and e.get('effective_day')==day:continue
            m=re.search(r'最終更新日:\s*(20\d\d年\d+月\d+日)',body)
            if (m and source_day(m[1])<day and '料金の目安' in body and 'ご紹介割引価格' in body):
                clear(d,prices,proof,diag)
            elif e and e.get('review_note') in ('','공식 요금표 수량·금액 대조') and not e.get('source_date') and not e.get('effective_day'):
                # Only undated ordinary list prices with the same pack can be superseded.
                if any(d in ev and ev[d].get('effective_day')==day and ev[d]['pens']==e['pens']
                       and ev[d]['review_note'].endswith('개정가') for _,ev,_ in parsed):
                    clear(d,prices,proof,diag)
