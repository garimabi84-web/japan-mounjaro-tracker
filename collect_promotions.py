#!/usr/bin/env python3
"""Collect clearly stated public SNS advertised prices as separate evidence.

An advertised price is NEVER copied into official prices or verified events.
Require an unambiguous clinic-name association (identity may be unverified), dosage, yen amount, and 4/12-pen
package before displaying it as an estimated 12-week comparison.
"""
import argparse
import datetime as dt
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parent
CAT=ROOT/'catalog.json'
DISC=ROOT/'discoveries.json'
DOSES={'2.5','5','7.5','10','12.5','15'}
SNS=('x.com','twitter.com','instagram.com','facebook.com','threads.net')
DOSE_RE=re.compile(r'(?<!\d)(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)\s*mg',re.I)
YEN_RE=re.compile(r'(?:[¥￥]\s*([\d,]{4,8})|([\d,]{4,8})\s*(?:円|엔|JPY))')
PACK12=re.compile(r'12\s*(?:本|펜|개|キット|pens?)|3\s*(?:ヶ|か|ヵ|개)?\s*(?:月|개월)|12\s*주',re.I)
PACK4=re.compile(r'4\s*(?:本|펜|개|キット|pens?)|1\s*(?:ヶ|か|ヵ|개)?\s*(?:月|개월)|4\s*주',re.I)
PUB_DATE=re.compile(r'(?<!\d)(20\d{2})[-/.年]\s*(0?[1-9]|1[0-2])[-/.月]\s*(3[01]|[12]\d|0?[1-9])(?:日)?(?=\D|$)')
SOCIAL_PHRASE=re.compile(r'キャンペーン|価格|料金|割引|特価|12本|4本|원|円|엔|할인|행사|価格表|[¥￥]|JPY',re.I)

def norm(s):
    return re.sub(r'[^a-z0-9가-힣ぁ-んァ-ヴ一-龥]', '',unicodedata.normalize('NFKC',str(s)).lower())

def valid_sns(url):
    try:
        p=urlsplit(url)
        return p.scheme=='https' and any((p.hostname or '')==s or (p.hostname or '').endswith('.'+s) for s in SNS)
    except ValueError:
        return False

def x_status_date(url):
    """Twitter/X Snowflake status IDs encode the UTC post creation time."""
    try:
        host=urlsplit(url).hostname or ''
        if not any(host==x or host.endswith('.'+x) for x in ('x.com','twitter.com')):
            return ''
        match=re.search(r'/status/(\d{14,22})(?:[/?#]|$)',url)
        if not match:return ''
        status_id=int(match[1])
        timestamp=((status_id >> 22)+1288834974657)/1000
        value=dt.datetime.fromtimestamp(timestamp,dt.timezone.utc).astimezone(dt.timezone(dt.timedelta(hours=9)))
        if dt.date(2011,1,1)<=value.date()<=dt.datetime.now(dt.timezone.utc).date()+dt.timedelta(days=1):
            return value.date().isoformat()
    except (OverflowError,ValueError,TypeError):
        pass
    return ''

def posted_date(hit):
    # The publisher's date must be explicitly labelled by the source adapter.
    # Dates in an event caption are often sale END dates, not post dates.
    for field in ('published_at','posted_date','date_published'):
        raw=str(hit.get(field,''))
        if raw:
            m=PUB_DATE.search(raw)
            if m:
                value=f'{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}'
                try:dt.date.fromisoformat(value);return value
                except ValueError:pass
    return x_status_date(str(hit.get('url','')))

def detect_offers(text):
    txt=unicodedata.normalize('NFKC',text or '')
    if not SOCIAL_PHRASE.search(txt):
        return []
    offers=[]
    for m in DOSE_RE.finditer(txt):
        dose=str(float(m[1])).removesuffix('.0')
        if dose not in DOSES:
            continue
        # Link dosage to a price in the same compact statement; stop at the
        # next dosage token to prevent one price being assigned to two doses.
        nextm=DOSE_RE.search(txt,m.end())
        cap=min(len(txt),m.end()+95,nextm.start() if nextm else len(txt))
        snippet=txt[m.start():cap]
        if not PACK4.search(snippet) and not PACK12.search(snippet):
            prefix=txt[max(0,m.start()-22):m.start()]
            if not DOSE_RE.search(prefix) and not YEN_RE.search(prefix):snippet=prefix+snippet
        yen_matches=list(YEN_RE.finditer(txt[m.end():cap]))
        if len(yen_matches)!=1:
            continue
        price=int((yen_matches[0][1] or yen_matches[0][2]).replace(',',''))
        if price<=0:
            continue
        twelve=bool(PACK12.search(snippet))
        four=bool(PACK4.search(snippet))
        if twelve==four: # Ambiguous or missing package size
            continue
        pens=12 if twelve else 4
        offers.append({'dose':dose,'pens':pens,'price_yen':price,
                       'equivalent_12':price if pens==12 else price*3,
                       'basis':'12펜 표시 금액' if pens==12 else '4펜 가격 × 3 환산'})
    return list({(p['dose'],p['pens'],p['price_yen']):p for p in offers}.values())[:6]

def clinic_index(cat):
    index={}
    for c in cat['clinics']:
        for alias in [c.get('name',''),*c.get('search_aliases',[])]:
            key=norm(alias)
            if len(key)>=5:
                rows=index.setdefault(key,[])
                if not any(x['id']==c['id'] for x in rows):rows.append(c)
    return index

def self_test():
    assert detect_offers('東京シルククリニック マンジャロ10mg 12本 90,000円')[0]['equivalent_12']==90000
    assert detect_offers('10mg 4本 30,000円')[0]['equivalent_12']==90000
    assert not detect_offers('10mg 50,000円') # no explicit unit count
    assert not detect_offers('10mg 4本 12本 30,000円') # ambiguous packaging
    assert posted_date({'posted_date':'2026-11-21T12:00:00+09:00'})=='2026-11-21'
    assert posted_date({'snippet':'2026/11/30まで'})==''
    assert norm('도쿄 스시자로 클리닉')=='도쿄스시자로클리닉'
    assert clinic_index({'clinics':[{'id':'a','name':'TEST CLINIC','search_aliases':['테스트 클리닉']}]})['테스트클리닉'][0]['id']=='a'
    synthetic=(1700000000000-1288834974657)<<22
    assert x_status_date('https://x.com/test/status/'+str(synthetic))=='2023-11-15'
    print('advertised-price extraction self-test passed')

def run():
    ap=argparse.ArgumentParser()
    ap.add_argument('--self-test',action='store_true')
    args=ap.parse_args()
    if args.self_test:
        self_test()
        return
    cat=json.loads(CAT.read_text(encoding='utf-8'))
    disc=json.loads(DISC.read_text(encoding='utf-8'))
    added=collect_archive(cat,disc)
    if added:
        CAT.write_text(json.dumps(cat,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('New or updated public SNS price leads:',added)


def collect_archive(cat,disc,session=None):
    from discover import x_post_url, candidate_names, TERM
    from x_image_ocr import ocr_image, consensus_offers, valid_media
    by_name=clinic_index(cat)
    added=0
    for entry in disc.get('archive',[]):
        h=entry.get('hit',entry)
        raw=str(h.get('url',''))
        if not valid_sns(raw):continue
        is_x=bool(x_post_url(raw))
        if (urlsplit(raw).hostname or '').removeprefix('www.') in ('x.com','twitter.com','mobile.twitter.com') and not is_x:continue
        url=x_post_url(raw) if is_x else raw
        names=list(dict.fromkeys(h.get('clinic_names',[])))
        matches={c['id']:c for n in names for c in by_name.get(norm(n),[])}
        if not matches and not names:
            searchable=norm(' '.join((h.get('title',''),h.get('snippet',''))))
            matches={c['id']:c for key,clinics in by_name.items() if len(key)>=7 and key in searchable for c in clinics}
        if len(matches)!=1:continue
        clinic=next(iter(matches.values()))
        # A multi-clinic comparison cannot safely assign a price to one clinic.
        if len({norm(n) for n in names})>1 and any(clinic['id'] not in {c['id'] for c in by_name.get(norm(n),[])} for n in names):continue
        changed=False
        if is_x:
            sources=clinic.setdefault('x_discovery_sources',[])
            if url not in sources:
                sources.append(url);changed=True
            if clinic.get('status')=='candidate' and not clinic.get('x_discovered'):
                clinic['x_discovered']=True;changed=True
        promos=clinic.setdefault('promotions',[])
        old=next((v for v in promos if (x_post_url(v.get('url','')) or v.get('url'))==url),None)
        if old and old.get('attributed_account'):
            added+=changed;continue
        text=h.get('post_text') or h.get('snippet','') or h.get('title','')
        offers=detect_offers(text) or detect_offers(h.get('title',''))
        # Search-result images are attached to the actual post, not an arbitrary
        # image URL from a clinic's page. Keep independent double-OCR evidence.
        media=[u for u in h.get('image_urls',[]) if valid_media(u)] if is_x else []
        cache=clinic.get('x_discovery_image_checks',{}).get(url,{})
        today=dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
        if media and (not cache or (cache.get('media')!=media) or (cache.get('status')=='error' and cache.get('checked')!=today)):
            import requests
            ocr_offers=[];errors=[];texts=[]
            with requests.Session() as own:
                for image in media:
                    try:
                        result=ocr_image(session or own,image)
                        texts.append(result[0][:1800]);ocr_offers.extend(consensus_offers(result))
                    except Exception as exc:errors.append(str(exc)[:100])
            cache={'media':media,'status':'error' if errors else 'checked','checked':today,'offers':ocr_offers,'text':' '.join(texts)[:2400],'errors':errors}
            clinic.setdefault('x_discovery_image_checks',{})[url]=cache
            changed=True
        if is_x and media and cache.get('offers') and TERM.search(text+' '+cache.get('text','')):
            offers+=cache['offers']
        offers=list({(v['dose'],v['pens'],v['price_yen']):v for v in offers}.values())
        if not offers:
            added+=changed;continue
        record={'url':url,'source':'X 공개 검색 · 기관/게시 계정 검증 별도' if is_x else '공개 SNS 홍보물',
                'posted_date':posted_date(h),'first_seen':h.get('first_seen') or disc.get('ran_at','')[:10],
                'date_basis':'explicit' if h.get('published_at') or h.get('posted_date') else ('x_status_id' if x_status_date(url) else 'unknown'),
                'offers':offers,'snippet':str(text)[:1800],'verified':False,
                'attributed_account':False,'image_urls':media,'ocr_text':cache.get('text',''),
                'note':'공개 게시물 참고가. 의료기관/계정·현재 유효성·조건·일괄 처방 별도 확인'}
        if old:
            record['first_seen']=old.get('first_seen') or record['first_seen']
            record['offers']=list({(v['dose'],v['pens'],v['price_yen']):v for v in old.get('offers',[])+offers}.values())
            merged={**old,**record}
            if merged!=old:old.update(merged);changed=True
        else:promos.append(record);changed=True
        added+=changed
    return added

if __name__=='__main__':
    run()
