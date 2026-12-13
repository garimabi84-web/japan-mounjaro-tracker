#!/usr/bin/env python3
"""Collect separately from price evidence; never infer availability from missing notices."""
import json,re,datetime as dt,concurrent.futures
from urllib.parse import urlsplit,urljoin
from bs4 import BeautifulSoup
import requests
from pathlib import Path
from discover import fetch_yahoo,UA
from collect_promotions import x_status_date, detect_offers
from x_image_ocr import embedded_photos, ocr_image, consensus_offers
from observations import record_facts, facts_in_text, project_conditions
from x_public import public_posts
from price_engine_v2 import OTHER

ROOT=Path(__file__).resolve().parent
CAT=ROOT/'catalog.json'
TERM=re.compile(r'マンジャロ|マウンジャロ|マウ?ンジャロ|마운자로|만자로|mounjaro|ゼップバウンド|젭바운드',re.I)
NOTICE=re.compile(r'中止|受注|制限|終了|入荷|出荷|供給|品切|在庫|予約|休止|停止|再開|返金|取消|改定|受付|臨時|품절|재고|공급|배송|출하|예약|취소|환불|중단|재개|인상|진료',re.I)
NEWS=re.compile(r'news|notice|information|お知らせ|공지|重要|新着',re.I)
SOCIAL=('x.com','twitter.com','instagram.com','facebook.com','line.me','lin.ee','pf.kakao.com','open.kakao.com')
REGISTRY=json.loads((ROOT/'data/source_registry.json').read_text(encoding='utf-8'))
def host(u):return (urlsplit(u).hostname or '').lower().removeprefix('www.')
def safe(u):return u.startswith('https://') and bool(host(u))
def social(u):return any(host(u)==h or host(u).endswith('.'+h) for h in SOCIAL)
def clean(s):return re.sub(r'\s+',' ',s).strip()
def add(c,n):
    if not safe(n.get('url','')):return
    records=c.setdefault('notices',[])
    # Migrate prior records instead of duplicating the same notice at a better URL.
    for i,x in enumerate(records):
        if (x.get('date'),x.get('text'))==(n.get('date'),n.get('text')):
            records[i]={**x,**n}
            break
    else:records.append(n)
    c['notices']=sorted(records,key=lambda x:x.get('date') or x.get('seen',''),reverse=True)
def inspect_page(c,html,url,at):
    if not safe(url):return
    soup=BeautifulSoup(html,'html.parser')
    from prescription import article_facts
    # Replace body excerpts only after successfully reading this exact page.
    c['notices']=[n for n in c.get('notices',[]) if not (
        n.get('url')==url and n.get('kind')=='처방 근거')]
    for evidence in article_facts(soup,url,at):
        add(c,evidence)
    channels=set(c.get('notice_channels',[]))|set(REGISTRY.get(c['id'],{}).get('channels',[]))
    channels.add(url)
    for a in soup.select('a[href]'):
        u=urljoin(url,a['href']); label=clean(a.get_text(' ',strip=True))
        if not safe(u) or host(u).split('.')[-2:] in (['line','me'],['lin','ee']):continue
        if x_handle(u):
            c.setdefault('official_x_accounts',{})[x_handle(u)]={'source_url':url,'checked_at':at}
        if social(u) and not re.search(r'/share|/intent|/search|/explore|/hashtag',u):channels.add(u)
        elif host(u)==host(url) and NEWS.search(label+' '+urlsplit(u).path):
            channels.add(u)
        if host(u)==host(url) and TERM.search(label) and NOTICE.search(label) and len(label)>12:
            date=re.search(r'(20\d{2})[./年-](\d{1,2})[./月-](\d{1,2})',label)
            d=f'{int(date[1]):04d}-{int(date[2]):02d}-{int(date[3]):02d}' if date else ''
            add(c,{'date':d,'seen':at[:10],'channel':'공식 페이지 링크','link_type':'article','url':u,'text':label[:280],'kind':'공지 후보','review':'원문 확인 필요'})
    # Bounded, explicit announcements only, not arbitrary price or FAQ text.
    for el in soup.select('h1,h2,h3,h4,[role=alert],.notice,.announcement,.alert'):
        title=clean(el.get_text(' ',strip=True))
        if not NEWS.search(title) or not NOTICE.search(title+' '+clean(el.parent.get_text(' ',strip=True))[:500]):continue
        frag=clean(el.parent.get_text(' ',strip=True))[:550]
        if TERM.search(frag) and NOTICE.search(frag):
            add(c,{'date':'','seen':at[:10],'channel':'공식 페이지','link_type':'inline','anchor_text':title[:180],'url':url,'text':frag,'kind':'공지 후보','review':'원문 확인 필요'})
    c['notice_channels']=sorted(channels)[:30]
    c['notice_checked_at']=at

def x_handle(u):
    if host(u) not in ('x.com','twitter.com','mobile.twitter.com'):return ''
    m=re.fullmatch(r'/([A-Za-z0-9_]{1,15})/?',urlsplit(u).path)
    if not m or m[1].lower() in ('home','search','intent','share','explore','i','settings','login'):return ''
    return m[1].lower()

# Recognize explicit drug-specific transitions only; vague stock or
# reservation notices remain review candidates. Never infer from absence.
RESUME=re.compile(r'(?:取[り扱い]{1,4}|処方|供給|販売|受付|入荷)\s*(?:を|の)?\s*再開|再開\s*(?:いたします|します|しました)|취급\s*재개|처방\s*재개|공급\s*(?:정상화|재개)|판매\s*재개',re.I)
STOP=re.compile(r'(?:処方|供給|販売|取[り扱い]{1,4}|入荷)\s*(?:を|の)?\s*(?:一時)?(?:中止|停止|休止|中断)|(?:처방|공급|판매|입고|취급)\s*(?:일시\s*)?중단',re.I)
AMBIG=re.compile(r'再開\s*(?:未定|予定|次第|でき|まで)|再開を待|再開するまで|재개\s*(?:미정|예정|시까지|되면)|一部|特定|일부|限定|한정|可能性|見込み|予定',re.I)
def supply_transition(txt):
    if not TERM.search(txt) or re.search(r'ゼップバウンド|젭바운드',txt,re.I):return ''
    if AMBIG.search(txt):return ''
    resume,stop=bool(RESUME.search(txt)),bool(STOP.search(txt))
    return 'resume' if resume and not stop else 'stop' if stop and not resume else ''

def record_x(c,handle,url,txt,at,ocr_text='',ocr_offers=None,media=None,ocr_action='',provider='X 공개 색인'):
    if host(url) not in ('x.com','twitter.com','mobile.twitter.com'):return
    if not re.fullmatch('/'+re.escape(handle)+r'/status/\d+',urlsplit(url).path,re.I):return
    url='https://x.com/'+handle+'/status/'+urlsplit(url).path.split('/')[-1]
    day=x_status_date(url)
    if not day or OTHER.search(txt+' '+ocr_text):return
    txt=clean(txt)
    original=txt
    if ocr_text:txt=clean(txt+' '+ocr_text)
    facts=facts_in_text(original,url,at,'x',day)
    record_facts(c,facts)
    if ocr_action:
        record_facts(c,[dict(field='supply',value=ocr_action,quote=ocr_text[:650],source_url=url,channel='x',source_date=day,checked_at=at)])
    transition=next((f['value'] for f in facts if f['field']=='supply'),'')
    image_transition=supply_transition(ocr_text) if ocr_text else ''
    if ocr_action and (not transition or transition==ocr_action):transition=ocr_action
    elif ocr_action and transition!=ocr_action:transition=''
    if NOTICE.search(txt) or (TERM.search(txt) and re.search(r'価格|料金|円|価格表|가격|요금|엔',txt)):
        add(c,{'date':day,'seen':at[:10],'channel':provider,'link_type':'post','url':url,'text':txt[:650],'kind':'공급 재개 후보' if transition=='resume' else '공급 중단 후보' if transition=='stop' else '공지 후보','review':'공홈 미확인 · '+provider,'attributed_account':True,'supply_transition':transition,'ocr_transition_candidate':image_transition,'ocr_transition_confirmed':bool(ocr_action),'image_urls':media or [],'ocr_text':ocr_text[:1800]})
    if not TERM.search(txt):return
    offers=detect_offers(original)
    for v in ocr_offers or []:
        if v not in offers:offers.append(v)
    if not offers:return
    promos=c.setdefault('promotions',[])
    entry={'url':url,'source':provider,'posted_date':day,'first_seen':at[:10],'date_basis':'x_status_id','offers':offers,'snippet':txt[:1800],'image_urls':media or [],'ocr_text':ocr_text[:1800],'verified':False,'attributed_account':True,'note':'X 공식 계정 공개 색인 · 공홈 가격 미확인 · 현재 유효성·조건 별도 확인'}
    for i,p in enumerate(promos):
        if str(p.get('url','')).split('?')[0].split('#')[0]==url:
            promos[i]={**p,**entry,'first_seen':p.get('first_seen') or at[:10]}
            break
    else:promos.append(entry)

def apply_latest_notice(c):
    # Reviewed dated historical observations remain evidence, not overrides.
    records=c.get('notices',[])
    events=[]
    for n in records:
        day=n.get('date','')
        try:dt.date.fromisoformat(day)
        except (ValueError,TypeError):continue
        kind=n.get('kind','')
        if n.get('attributed_account') and n.get('supply_transition') in ('stop','resume'):
            events.append((day,n['supply_transition'],n,'X 이미지 OCR 교차인식·공홈 미확인' if n.get('ocr_transition_confirmed') else 'X 공개 색인·공홈 미확인'))
        elif kind in ('공급 중단','공급 재개') and n.get('review') in ('확인','간접 확인 · 원문 접속 미검증'):
            events.append((day,'stop' if kind=='공급 중단' else 'resume',n,n.get('review','')))
    if events:
        day=max(e[0] for e in events)
        latest=[e for e in events if e[0]==day]
        if len({e[1] for e in latest})>1:
            c['prescribing_state']='unknown'
            c['supply_status']='공급 공지 충돌 ('+day+' · 확인 필요)'
            return
        day,action,n,source=latest[0]
        if c.get('supply_notice_date','')>day:return
        c['supply_notice_date']=day
        c['supply_notice_url']=n['url']
        c['supply_status']=('공급 중단' if action=='stop' else '공급 재개 안내')+' ('+day+' · '+source+')'
        c['prescribing_state']='paused' if action=='stop' else 'active'
    # Historical foreign/booking flags are annotated, not permanently applied.

def scan(only=None, dry_run=False):
    cat=json.loads(CAT.read_text(encoding='utf-8'))
    at=dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec='seconds')
    def work(c):
        with requests.Session() as s:
            s.headers['User-Agent']=UA
            registered=REGISTRY.get(c['id'],{}).get('channels',[])
            handles=set(c.get('official_x_accounts',{})) | {x_handle(u) for u in registered}
            handles.discard('')
            failures=[]
            scanned=set()
            embedded_budget=[8]
            for handle in sorted(handles):
                known=[n.get('url','') for n in c.get('notices',[]) + c.get('promotions',[])]
                try:
                    for link,txt,media,provider in public_posts(s,handle,known,failures):
                        if not re.fullmatch('/'+re.escape(handle)+r'/status/\d+',urlsplit(link).path,re.I):continue
                        if link.split('?')[0] in scanned:continue
                        scanned.add(link.split('?')[0])
                        record_x(c,handle,link,txt,at,provider=provider)
                        # Public result attachments first; fallback to a verified public embed.
                        key=urlsplit(link).path.split('/')[-1]
                        cache=c.setdefault('x_image_checks',{})
                        old=cache.get(key,{})
                        if old.get('status')=='success':
                            record_x(c,handle,link,txt,at,old.get('text',''),old.get('offers',[]),old.get('media',[]),old.get('action',''),provider)
                            continue
                        if old.get('checked')==at[:10]:continue
                        if not media and embedded_budget[0]>0:
                            embedded_budget[0]-=1
                            try:media=embedded_photos(s,link)
                            except Exception as exc:failures.append('X 이미지 임베드: '+str(exc)[:80])
                        if not media:continue
                        texts=[];offers=[];errors=[];actions=[]
                        for u in media:
                            try:
                                results=ocr_image(s,u)
                                texts.append(results[0][:1800])
                                offers.extend(consensus_offers(results))
                                acts=[next((f['value'] for f in facts_in_text(t,link,at,'x') if f['field']=='supply'),'') for t in results]
                                if acts[0] and len(set(acts))==1:actions.append(acts[0])
                            except Exception as exc:errors.append(str(exc)[:100])
                        image_text='\n'.join(texts)
                        action=actions[0] if actions and len(set(actions))==1 and not errors else ''
                        cache[key]={'status':'success' if texts and not errors else 'error','checked':at[:10],'text':image_text[:2400],'offers':offers,'media':media,'action':action,'error':'; '.join(errors)}
                        if texts:record_x(c,handle,link,txt,at,image_text,offers,media,action,provider)
                        if errors:failures.extend(errors)
                except Exception as exc:failures.append(str(exc)[:120])
            if handles:
                c['sns_notice_checked_at']=at
                c['sns_notice_error']='; '.join(failures)[:300] if failures else ''
            if handles:
                c['sns_posts_seen']=len(scanned)
                c['sns_collection_state']='partial' if scanned and failures else 'error' if failures else 'checked' if scanned else 'empty'
            apply_latest_notice(c)
            project_conditions(c)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(work,[c for c in cat['clinics'] if not only or c['id'] in only]))
    if dry_run:
        return [c for c in cat['clinics'] if not only or c['id'] in only]
    CAT.write_text(json.dumps(cat,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Notice records:',sum(len(c.get('notices',[])) for c in cat['clinics']))
def self_test():
    c={'id':'x'}
    inspect_page(c,'<a href="/news/1">2026.11.30 マンジャロ予約停止のお知らせ</a><a href="https://x.com/test">X</a>','https://clinic.example/price','2026-11-30T12:00:00+09:00')
    assert c['notices'][0]['date']=='2026-11-30'
    assert 'https://x.com/test' in c['notice_channels']
    assert 'status' not in c
    assert c['notices'][0]['link_type']=='article'
    add(c,{'date':'2026-11-30','text':c['notices'][0]['text'],'url':'https://clinic.example/news/2','link_type':'article'})
    assert len(c['notices'])==1 and c['notices'][0]['url'].endswith('/2')
    assert supply_transition('マンジャロの処方を再開いたします')=='resume'
    assert supply_transition('マンジャロの供給を停止')=='stop'
    assert not supply_transition('マンジャロの再開未定')
    assert not supply_transition('処方を再開いたします')
    n={'id':'fixture','status':'paused','notices':[{'date':'2026-11-30','kind':'공급 중단','review':'확인','url':'https://clinic.example/notice'}, {'date':'2026-12-09','attributed_account':True,'supply_transition':'resume','url':'https://x.com/fixture/status/123'}]}
    apply_latest_notice(n)
    assert n['prescribing_state']=='active' and n['status']=='paused' and n['supply_notice_date']=='2026-12-09'
    apply_latest_notice(n)
    assert n['prescribing_state']=='active' and n['status']=='paused'
    assert x_handle('https://x.com/fixture')=='fixture'
    assert not x_handle('https://x.com/fixture/status/123')
if __name__=='__main__':
    import sys
    self_test() if '--self-test' in sys.argv else scan()
