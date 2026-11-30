#!/usr/bin/env python3
"""Collect separately from price evidence; never infer availability from missing notices."""
import json,re,datetime as dt
from urllib.parse import urlsplit,urljoin
from bs4 import BeautifulSoup
import requests
from pathlib import Path
from discover import fetch_yahoo,UA
from collect_promotions import x_status_date

ROOT=Path(__file__).resolve().parent
CAT=ROOT/'catalog.json'
TERM=re.compile(r'マンジャロ|マウンジャロ|マウ?ンジャロ|마운자로|만자로|mounjaro|ゼップバウンド|젭바운드',re.I)
NOTICE=re.compile(r'入荷|出荷|供給|品切|在庫|予約|休止|停止|再開|返金|取消|改定|受付|臨時|품절|재고|공급|배송|출하|예약|취소|환불|중단|재개|인상|진료',re.I)
NEWS=re.compile(r'news|notice|information|お知らせ|공지|重要|新着',re.I)
SOCIAL=('x.com','twitter.com','instagram.com','facebook.com','line.me','lin.ee','pf.kakao.com','open.kakao.com')
CHANNELS={
 'ckk':['https://x.com/ckkonlineclinic'],
 'ub-online':['https://x.com/ubshinjuku','https://x.com/ubclinic_online'],
 'mirai-medical-tokyo':['https://x.com/mraimcc'],
 'mirai-medical':['https://miraimedical.com/news/'],
 'baba':['https://baba-totalcareclinic.com/news/'],
}
# Explicitly sourced, reviewed notices. A dated observation is not an assertion of current stock.
SEED={
'ckk':[{'date':'2026-11-30','link_type':'post','evidence_url':'https://theqoo.net/square/4422170245','evidence_note':'개별 게시물 주소와 공지 캡처를 공유한 제3자 게시글; X 본문 직접 열람 미완료','channel':'X (개별 게시물 주소 확보·간접 확인)','url':'https://x.com/ckkonlineclinic/status/2127222346239152323','account_url':'https://x.com/ckkonlineclinic','text':'마운자로 입고 중단, 결제 주문 원칙적 취소·환불, 미진료 예약 취소 공지.','kind':'공급 중단','review':'간접 확인 · 원문 접속 미검증'}],
'ub-online':[{'date':'2026-11-30','channel':'공식 홈페이지','link_type':'inline','url':'https://ubclinic-online.netlify.app/ko/','text':'11/27 발송분부터 히타카츠 영업소 수령 중단 및 예약 수 제한. 12/1 신규 예약 요금 인상.','kind':'예약·배송 제한','review':'확인'},
 {'date':'','link_type':'repost','channel':'X (공식 계정 공개 색인)','url':'https://www.sotwe.com/ubshinjuku?lang=en','account_url':'https://x.com/ubshinjuku','text':'신주쿠 동쪽 출구점이 도매 배송 일부 정체를 언급. 게시일 미확인, 온라인 전면 공급 중단 근거는 아님.','kind':'공급 관련','review':'확인'}],
'aurelia':[{'date':'2026-11-30','channel':'공식 홈페이지','link_type':'inline','anchor_text':'外国人旅行者向けマンジャロ診療に関する重要なお知らせ','url':'https://aurelia-online.jp/price.html','text':'12/1부터 외국인 여행자 신규 진료 일시 중단, 재개 미정. 확정 수령 일정은 원칙대로 유지.','kind':'외국인 신규 중단','review':'확인'}],
'baba':[{'date':'2026-11-12','channel':'공식 홈페이지 공지','url':'https://baba-totalcareclinic.com/2410/','link_type':'article','text':'외국인 환자 진료 인원 및 공급량 제한 안내.','kind':'진료 제한','review':'확인'}],
'mirai-medical':[{'date':'2026-11-22','channel':'공식 홈페이지 공지','url':'https://miraimedical.com/11%EC%9B%94-29%EC%9D%BC%EC%9D%BC-%ED%8A%B9%EB%B3%84-%EC%A7%84%EB%A3%8C-%EC%95%88%EB%82%B4-11%E6%9C%8829%E6%97%A5%E6%97%A5%E8%87%A8%E6%99%82%E9%96%8B%E9%99%A2%E3%81%AE%E3%81%8A%E7%9F%A5%E3%82%89/','link_type':'article','text':'11/29 한국인 환자 대상 마운자로 특별 진료 안내. 이후 공급 여부를 보장하지 않음.','kind':'진료 안내','review':'확인'}]
}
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
    c['notices']=sorted(records,key=lambda x:x.get('date') or x.get('seen',''),reverse=True)[:30]
def inspect_page(c,html,url,at):
    if not safe(url):return
    soup=BeautifulSoup(html,'html.parser')
    channels=set(c.get('notice_channels',[]))|set(CHANNELS.get(c['id'],[]))
    channels.add(url)
    for a in soup.select('a[href]'):
        u=urljoin(url,a['href']); label=clean(a.get_text(' ',strip=True))
        if not safe(u):continue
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
def scan():
    cat=json.loads(CAT.read_text(encoding='utf-8'))
    at=dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec='seconds')
    for c in cat['clinics']:
        if c['id'] in SEED:
            for n in SEED[c['id']]:add(c,n)
        c['notice_channels']=sorted(set(c.get('notice_channels',[]))|set(CHANNELS.get(c['id'],[])))
        if c['id']=='ckk':
            c['supply_status']='공급 중단 (11/30 공지·간접 확인)'
            c['reservation_status']='기존 주문 취소·환불 공지 (간접 확인)'
            c['status']='paused'
        elif c['id']=='aurelia':
            c['reservation_status']='12/1 외국인 신규 진료 중단'
            c['foreign']='no'
        elif c['id']=='ub-online':
            c['reservation_status']='예약 수 제한·일부 배송 제한'
    # Check public X search using verified clinic accounts. Results are review
    # candidates, never automatically asserted as clinic-wide shutdowns.
    with requests.Session() as s:
        s.headers['User-Agent']=UA
        for c in cat['clinics']:
            if c['id'] not in CHANNELS:continue
            for u in CHANNELS[c['id']]:
                if host(u) in ('x.com','twitter.com'):
                    handle=urlsplit(u).path.strip('/')
                    try:
                        for title,link,txt in fetch_yahoo(s,'from:'+handle+' マンジャロ'):
                            if host(link) not in ('x.com','twitter.com') or not re.match('/'+re.escape(handle)+r'/status/\d+',urlsplit(link).path,re.I):continue
                            if TERM.search(txt) and NOTICE.search(txt):
                                add(c,{'date':x_status_date(link) or '', 'seen':at[:10],'channel':'X 공개 검색','link_type':'post','url':link,'text':clean(txt)[:500],'kind':'공지 후보','review':'원문 확인 필요'})
                        c['sns_notice_checked_at']=at
                    except Exception as exc:
                        c['sns_notice_error']=str(exc)[:120]
                elif host(u)==host(c.get('url','')):
                    try:
                        r=s.get(u,timeout=(5,12));r.raise_for_status()
                        if host(r.url)==host(u):inspect_page(c,r.content,r.url,at)
                    except Exception as exc:c['notice_error']=str(exc)[:120]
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
if __name__=='__main__':
    import sys
    self_test() if '--self-test' in sys.argv else scan()
