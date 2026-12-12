#!/usr/bin/env python3
"""Build offline-friendly HTML & CSV from evolving catalog and SNS finds."""
from pathlib import Path
import csv, hashlib, json
from price_integrity import public_catalog, published_price, DOSES
from catalog_policy import public_discovery
ROOT=Path(__file__).resolve().parent
cat=json.loads((ROOT/'catalog.json').read_text(encoding='utf-8'))
finds=json.loads((ROOT/'discoveries.json').read_text(encoding='utf-8')) if (ROOT/'discoveries.json').exists() else {}
finds=public_discovery(finds)
changes=json.loads((ROOT/'scan_changes.json').read_text(encoding='utf-8')) if (ROOT/'scan_changes.json').exists() else {}
national=json.loads((ROOT/'national_discovery.json').read_text(encoding='utf-8')) if (ROOT/'national_discovery.json').exists() else {}
read=lambda x:(ROOT/x).read_text(encoding='utf-8')
# Diagnose and export only the same validated public snapshot.
cat=public_catalog(cat)
from collections import Counter
from review_schedule import tier, history
from contact_review import decision
from layout_review import load_reviews, matching_review, SCREENING
screening=load_reviews(ROOT/'data/layout_screening.csv',SCREENING)
layout_reviews=load_reviews(ROOT/'data/layout_observations.csv')
for c in cat.get('clinics',[]):
    c['management_tier']=tier(c)
    review=decision(c,history(c))
    if review:
        c['management_reason']=review[1]
    else:
        c.pop('contact_review',None)
    c.pop('layout_screening',None)
    c.pop('layout_category',None)
    c.pop('layout_source',None)
    valid=[d for d in DOSES if published_price(c,d) is not None]
    code=c.get('price_review_code','')
    collection=c.get('website_collection',{})
    if valid and c.get('partial_price_verification'):
        state='일부 용량 확인';reason=c.get('price_review_reason') or '일부 용량 재확인 필요'
    elif valid:
        state='가격 확인' if len(valid)==len(DOSES) else '일부 용량 확인'
        reason='확인된 용량 '+', '.join(valid)+'mg'+(' · 나머지 용량은 미확인' if len(valid)<len(DOSES) else '')
    elif c.get('price_conflicts'):
        state='가격 충돌 · 실제 확인 필요';reason='복수 공식 후보가 중 최저값 표시, 확정가 순위 제외'
    elif c.get('identity_conflict'):
        state='기관 동일성 미확인';reason='동명 기관·주소·공식 사이트 대조 필요'
    elif collection.get('status')=='unresolved':
        state='공식 URL 미확인' if collection.get('error')=='공식 URL 미확인' else '기관 동일성 미확인'
        reason=collection.get('error','공식 기관 확인 필요')
    elif collection.get('status')=='error':
        state='접근·수집 실패';reason=collection.get('error','공식 원문 수집 실패')
    elif c.get('official_price_audit_status')=='page_unavailable' or '접근 실패' in c.get('price_review_reason',''):
        state='접근 실패';reason=c.get('price_review_reason') or '공식 원문 접근 실패'
    elif code=='table_format_unconfirmed':
        state='가격표 구조 재확인';reason=c.get('price_review_reason','')
        item=matching_review(c,layout_reviews)
        if item:
            state=c['layout_category']=item['category']
            c['layout_source']=item['source_url']
            result=matching_review(c,screening)
            if result and result['source_url']==item['source_url']:
                item=result
                state=c['layout_screening']=result['category']
            reason=f"{item['observed_on']} {item['source_type']} 검토 · {item['note']}"
    elif code=='price_not_found':
        state='공개 가격 미발견';reason=c.get('price_review_reason','')
        if any(d.get('dynamic_options') for d in collection.get('page_diagnostics',[])):
            state='동적 가격표 재확인'
    elif code=='product_not_found':
        state='확인 페이지 약명 없음';reason=c.get('price_review_reason','')
    elif code=='navigation_incomplete':
        state='하위 페이지 추가 확인';reason=c.get('price_review_reason','')
    elif code=='parser_error':
        state='가격 파서 오류';reason=c.get('price_review_reason','')
    elif c.get('price_review_reason'):
        state='가격·단위 재확인';reason=c['price_review_reason']
    elif c.get('status')=='candidate':
        state='발굴 후보'
        reason=c.get('candidate_review_reason') or ('공식 페이지 가격·기관 검증 대기' if c.get('official_url_hint') else '공식 의료기관 페이지 미확인')
    else:
        state='공식 가격 미확인';reason='공개 가격 단위 또는 현재 가격 미확인'
    c['review_state']=state
    c['review_reason']=reason
    c['review_checked_at']=collection.get('checked_at') or c.get('price_review_attempted_at') or c.get('official_price_audited_at') or c.get('official_checked_at') or ''
    c['review_valid_doses']=valid
print('PRICE REVIEW COVERAGE',dict(Counter(c['review_state'] for c in cat['clinics'])))
def jsjson(d):return json.dumps(d,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
public=cat
historical_terms=json.loads(read('data/historical_terms.json'))
aliases={}
for alias,clinic_id in json.loads(read('data/discovery_names.json'))['aliases'].items():
    aliases.setdefault(clinic_id,[]).append(alias)
for row in public['clinics']:
    if row['id'] in historical_terms:
        row['historical_terms']=historical_terms[row['id']]
    row['search_aliases']=list(dict.fromkeys(row.get('search_aliases',[])+aliases.get(row['id'],[])))
    row['server_revision']=hashlib.sha256(jsjson(row).encode()).hexdigest()
html=read('index.template.html').replace('__CATALOG_JSON__',jsjson(public)).replace('__DISCOVERIES_JSON__',jsjson(finds)).replace('__CHANGES_JSON__',jsjson(changes)).replace('__NATIONAL_JSON__',jsjson(national))
# Avoid file:// import errors from standalone HTML, inline monitor snapshot (no web request)
monitor=read('monitor.js') if (ROOT/'monitor.js').exists() else ''
if monitor:
    monitor_data=json.loads(monitor.strip().removeprefix('window.__PRICE_WATCH__ = ').removesuffix(';'))
    active_ids={c['id'] for c in cat['clinics']}
    monitor_data['sources']=[r for r in monitor_data.get('sources',[]) if active_ids.intersection(r.get('clinic_ids',[]))]
    monitor_data['summary']=dict(Counter(r['status'] for r in monitor_data['sources']))
    monitor='window.__PRICE_WATCH__ = '+jsjson(monitor_data)+';'
html=html.replace('/* __LOCAL_EDITS__ */',read('local_edits.js'))
html=html.replace('<script src="monitor.js"></script>','<script>'+monitor+'</script>')
(ROOT/'index.html').write_text(html,encoding='utf-8')
DS=cat['doses']
def trusted(row):
    return any(published_price(row,d) is not None for d in DOSES)
def safe_price(row,dose):
    return published_price(row,dose)
cols=['병원 ID','병원명','지역','도시','외국인단기체류처방','비대면진료','일본전국배송','상태','발견경로',
      *[f'{x}mg 12펜 기본가(엔)' for x in DS], *[f'{x}mg 12펜 행사 최저가(엔)' for x in DS],
      '행사명','행사시작','행사종료','행사조건','가격산정','진찰 배송비','예약 방법','예약 링크 종류','예약 페이지','예약 유의사항','예약 확인일','비고','가격공식출처','확인일', *[f'{x}mg 12펜 홍보가(엔)' for x in DS], '홍보물 게시일','홍보물 발견일','홍보물 출처','원문 단위 검증 상태','용량별 원문 증거 JSON','판매 단위 검증일',*[f'{x}mg 12펜 충돌 최저 후보가(엔)' for x in DS],'가격 충돌 후보 JSON']
with (ROOT/'catalog.csv').open('w',encoding='utf-8-sig',newline='') as fh:
 w=csv.writer(fh);w.writerow(cols)
 for r in cat['clinics']:
  events=r.get('events',[])
  event_vals=[min([e['prices'][x] for e in events if isinstance(e.get('prices',{}).get(x),int)],default=None) for x in DS]
  promo=[]
  for p in r.get('promotions',[]):
   for offer in p.get('offers',[]):
    promo.append((str(offer.get('dose','')),offer.get('equivalent_12'),p))
  cheapest_promo=[min((val for dose,val,p in promo if dose==d and isinstance(val,int)),default=None) for d in DS]
  w.writerow([r['id'],r['name'],r['region'],r['city'],r['foreign'],r['online'],r['ship'],r['status'],r.get('discovery',''),
              *[safe_price(r,x) for x in DS], *event_vals,
              ' / '.join(e['name'] for e in events), ' / '.join(e.get('start','') for e in events),
              ' / '.join(e.get('end','') for e in events), ' / '.join(e.get('conditions','') for e in events),
              r.get('basis',''),r.get('fees',''),r.get('booking_method',''),r.get('booking_type',''),r.get('booking_url',''),r.get('booking_notes',''),r.get('booking_checked',''),r.get('notes',''),r.get('official_url_hint',''),r.get('updated',''),*cheapest_promo,
              ' / '.join(p.get('posted_date','') or '게시일 미확인' for d,v,p in promo),
              ' / '.join(str(p.get('first_seen',''))[:10] for d,v,p in promo),
              ' / '.join(p.get('url','') for d,v,p in promo),
              '확인' if trusted(r) else '원문 단위 검증 대기',
              json.dumps(r.get('price_evidence',{}),ensure_ascii=False,separators=(',',':')),
              r.get('price_unit_reviewed_at') or r.get('official_price_audited_at',''),*[r.get('price_conflicts',{}).get(x,{}).get('minimum') if safe_price(r,x) is None else None for x in DS],json.dumps(r.get('price_conflicts',{}),ensure_ascii=False,separators=(',',':'))])
with (ROOT/'price-review.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['병원 ID','병원명','발견 경로','기관 상태','가격 검증 상태','사유','마지막 검증 시각','검증 용량','원문 주소'])
 for c in cat['clinics']:
  w.writerow([c['id'],c['name'],c.get('discovery',''),c.get('status',''),c['review_state'],c['review_reason'],c['review_checked_at'],' / '.join(c['review_valid_doses']),c.get('layout_source') or c.get('price_source_verified_url') or c.get('url','')])
print('Built HTML+CSV:',len(cat['clinics']),'items',sum(bool(r.get('events')) for r in cat['clinics']),'with events',len(finds.get('archive',[])),'discovery hits')
