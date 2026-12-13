"""Project one official prescribing notice without modifying prices or historical facts."""
import re
import unicodedata
from datetime import date
from urllib.parse import unquote
from price_integrity import source_ok

DRUG = re.compile(r'マウ?ンジャロ|마운자로|만자로|mounjaro|チルゼパチド', re.I)
DATE = re.compile(r'(20\d\d)[./年-](\d\d?)[./月-](\d\d?)日?')
EXCLUDE = re.compile(r'無許可|転売|違法|中止して下|中止してください|自己判断|副作用|中止した場合|中止後|再開方法|再開するには|休薬|再開予定|再開未定|재개 예정|재개 미정|ゼップバウンド|위고비|オゼンピック')
STOP = re.compile(r'(処方|受付|予約|受注|販売|取扱い|取り扱い|供給|診療|처방|주문|접수|예약|공급)(?:を|の|は|が|을|를)?(?:一時的に|一時|일시)?(?:停止|中止|休止|中断|終了|制限|중단|중지|종료|제한)|処方を、[^。]{1,54}をもって終了')
RESUME = re.compile(r'(処方|受付|予約|供給|販売|受注|처방|접수|예약|공급)(を|の|が|을|를)?(再開|재개)|通常通り処方')
LIMIT = re.compile(r'まとめ買い|本数制限|数量制限|週[間]?分|曜日|時間帯|\d+時から|\d+:\d+|一部用量|一部の用量|수량|시간대|주분')
FOREIGN = re.compile(r'韓国|外国|海外旅行|訪日|観光客|한국|외국|여행객')
NEW = re.compile(r'新規|初診|신규|초진')


def day(value):
    try:
        return date.fromisoformat((value or '')[:10]).isoformat()
    except ValueError:
        return ''


def classify(text):
    t = re.sub(r'\s+', '', unicodedata.normalize('NFKC',text)).lower()
    drug = DRUG.search(t)
    if not drug or drug.start()>90 or EXCLUDE.search(t):
        return None
    action = STOP.search(t) or RESUME.search(t)
    if not action and not re.search(r'本数制限|数量制限|在庫切れ|품절',t):
        return None
    if action and (min(abs(action.start()-m.start()) for m in DRUG.finditer(t))>95 or
                   re.match(r'しない|していません|せず|する場合|する可能性|する予定|が必要|を検討|について解説|はありません|하지않',t[action.end():])):
        return None
    if RESUME.search(t) and STOP.search(t):
        return None
    scope=t[:action.end()] if action else t
    if RESUME.search(t):
        if '全用量' not in scope and re.search(r'\dmg|一部|限定',scope):
            return 'limited','일부 용량 재개'
        return 'active','예약 재개' if '予約' in scope or '예약' in scope else '처방 재개'
    if FOREIGN.search(scope):
        if re.search('韓国|한국',scope):
            return 'foreign_paused','한국인 여행객 처방 종료' if '終了' in scope and '旅行' in scope else '한국인 대상 제한'
        return 'foreign_paused','외국인 신규 접수 제한' if NEW.search(scope) and '処方・販売' not in scope else '외국인 처방 중단'
    if NEW.search(scope):
        return 'new_paused','신규 주문 중단' if '受注' in scope else '신규 접수 중단'
    if re.search(r'\dmg|在庫切れ|품절',scope):
        return 'limited','용량별 제한'
    if LIMIT.search(scope) or '制限' in scope or '제한' in scope:
        return 'limited','시간대 제한' if re.search('曜日|時間帯|시간대',scope) else '수량·공급 제한'
    if re.search('予約|受付|예약|접수',scope) and not re.search('処方|처방',scope):
        return 'limited','예약 중단'
    return 'paused','처방 중단'


def article_facts(soup,url,at):
    # A headline can omit the patient group. Keep the qualifying body sentence.
    updated=soup.select_one('meta[property="article:modified_time"]')
    stamp=day(updated.get('content')) if updated and soup.title and DRUG.search(soup.title.get_text()) else ''
    for node in soup.select('p,li,[role=alert],.notice, .announcement'):
        text=' '.join(node.stripped_strings)
        if not DRUG.search(text) or len(text)>900:
            continue
        for sentence in re.split(r'(?<=。)',text):
            sentence=sentence.strip()
            if len(sentence)>300 or not classify(sentence):
                continue
            yield dict(url=url,text=sentence,seen=at[:10],date=stamp,date_kind='수정일' if stamp else '',link_type='inline',
                       channel='공식 페이지',kind='처방 근거',anchor_text=sentence[:70])


def project(row,at):
    today=at[:10]
    old=row.pop('prescription_notice',None)
    current=row.get('current_conditions',{})
    supply=current.get('supply',{})
    records=list(row.get('notices',[]))
    for f in supply.get('sources',[]):
        records.append(dict(text=f['quote'],url=f['source_url'],date=f.get('source_date',''),
                            seen=f.get('last_seen') or f.get('checked_at'),link_type='inline'))
    options=[]
    for n in records:
        url=n.get('url','')
        if not url.startswith('https://') or not source_ok(row,url):
            continue
        text=n.get('text','').strip()
        if '取り扱いについて' in text[:48]:
            text=text.split('尚、')[0]
        dates=list(DATE.finditer(text))
        if len(dates)>1:
            continue
        published=day(n.get('date'))
        if n.get('date') and not published:
            continue
        if not published and dates and (dates[0].start()<15 or re.search('更新日|作成日',text[:dates[0].start()]) or
                                         re.match(r'^[【\[]?.{0,45}について\s*$',text[:dates[0].start()])):
            y,m,d=dates[0].groups()
            published=day(f'{y}-{int(m):02}-{int(d):02}')
        seen=day(n.get('seen'))
        if published>today or not (published or seen) or (not published and seen>today):
            continue
        result=classify(text[:200])
        if not result:
            continue
        state,label=result
        product=bool(re.search(r'[¥￥]\s*[\d,]+',text))
        if product:
            state,label='limited','상품별 처방 중단'
        entry=dict(date_kind=n.get('date_kind',''),text=text[:300],url=url,date=published,seen=seen,state=state,label=label,
                   link_type=n.get('link_type','inline'))
        if n.get('anchor_text'):
            entry['anchor_text']=n['anchor_text']
        options.append((entry,product,n.get('kind')=='처방 근거'))
    if options:
        # A collection of individual product cards does not establish a general stop.
        pool=[o for o in options if not o[1]] or options
        for item,_,body in pool:
            if not item['date']:
                item['date']=max((v['date'] for v,_,_ in pool if unquote(v['url'])==unquote(item['url']) and v['link_type']=='article' and (body or v['state']==item['state'])),default='')
        def score(opt):
            item,_,body=opt
            direct=bool(re.search('供給を停止|供給を再開|処方を再開',item['text']))
            return (bool(item['date']),item['date'] or item['seen'],body,direct,item['state'] in ('new_paused','foreign_paused'),
                    item['link_type']=='article',len(item['text']))
        chosen=max(pool,key=score)[0]
        # A dated article outranks navigation and duplicate snippets. A current
        # explicit all-dose reopening can supersede an earlier restriction.
        for item,_,_ in pool:
            if (not item['date'] and item['seen']>(chosen['date'] or chosen['seen'])
                    and item['state']=='active' and '全用量' in item['text']):
                chosen=item
        row['prescription_notice']=chosen
        row['prescribing_state']=chosen['state']
    elif old or supply:
        row['prescribing_state']='unknown'
    if supply and (row.get('prescribing_state') not in ('active','paused') or
                   not any(f.get('quote')==row.get('prescription_notice',{}).get('text') for f in supply.get('sources',[]))):
        current.pop('supply',None)
