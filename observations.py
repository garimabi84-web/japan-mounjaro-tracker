"""Independent, dated observations. Keep past evidence when a source changes."""
import re
import unicodedata
from copy import deepcopy
from datetime import date
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from price_engine_v2 import BRAND, OTHER

FIELDS = {
    'fees': r'初診料|再診料|診察料|送料|手数料|진찰료|진료비|배송료|배송비',
    'reservation_status': r'予約受付|新規予約|予約枠|予約制|予約不要|予約必須|予約再開|예약\s*(?:필수|불필요|접수|재개|중단|취소)',
    'foreign': r'外国人旅行者|訪日外国人|海外在住|短期滞在|외국인\s*(?:관광객|환자)|단기\s*체류',
    'ship': r'全国配送|全国発送|日本全国.{0,7}配送|전국\s*배송',
    'online': r'オンライン診療|비대면\s*진료',
    'purchase_limit_pens': r'(?:最大|上限|まで|のみ|최대|한도|制限なし|제한\s*없)',
    'supply': r'供給|入荷|在庫|処方|販売|공급|처방|입고|판매',
}
NO = re.compile(r'不可|対象外|できません|行っておりません|休止|停止|中止|中断|終了|不가|불가|중단|종료')
YES = re.compile(r'可能|対応して|承ります|受け付け|受付中|再開|いたします|行っております|가능|재개')
UNCERTAIN = re.compile(r'予定|見込み|可能性|一部|場合|未定|について|ですか|예정|미정|일부|\?')
DAY = re.compile(r'(20\d\d)[./年년-]\s*(\d{1,2})[./月월-]\s*(\d{1,2})')

def source_day(text):
    match = DAY.search(text)
    if match:
        try:
            return date(*map(int, match.groups())).isoformat()
        except ValueError:
            pass
    return ''

def value_for(field, quote):
    if field in ('fees', 'reservation_status'):
        if field == 'fees' and not re.search(r'\d[\d,]*\s*(?:円|엔)|[¥￥]\s*\d|無料|무료', quote):
            return None
        return quote
    if field == 'purchase_limit_pens':
        limit = re.search(r'(?:最大|上限|최대)\s*(\d{1,2})\s*(?:本|펜)|(\d{1,2})\s*(?:本|펜)\s*\)?\s*(?:まで|のみ|한도)', quote)
        if limit:
            return int(limit[1] or limit[2])
        if re.search(r'本数制限なし|수량\s*제한\s*없', quote):
            return 0
        return None
    if field == 'supply':
        from clinic_notices import supply_transition
        from prescription import EXCLUDE, LIMIT
        if LIMIT.search(quote) or EXCLUDE.search(quote):
            return None
        # A subgroup, dose, booking rule or shipment disruption cannot close a clinic.
        if re.search(r'\d\s*mg|外国|旅行|新規|配送|予約|외국|신규|예약|배송', quote, re.I):
            return None
        return supply_transition(quote) or None
    if UNCERTAIN.search(quote):
        return None
    if NO.search(quote):
        return 'no'
    if YES.search(quote):
        return 'yes'
    return None

def facts_in_text(text, url, at, channel, posted=''):
    text = unicodedata.normalize('NFKC', ' '.join(text.split()))
    if not BRAND.search(text) or OTHER.search(text) or len(text) > 650:
        return []
    day = posted or source_day(text)
    if day > at[:10]:
        return []
    facts = []
    for field, pattern in FIELDS.items():
        if re.search(pattern, text):
            value = value_for(field, text)
            if value is not None:
                facts.append(dict(field=field, value=value, quote=text, source_url=url,
                                  channel=channel, source_date=day, checked_at=at))
    return facts

def website_facts(soup, url, at):
    facts = []
    for block in soup.select('p,li,tr,dd,article,h1,h2,h3,h4,[role=alert]'):
        quote = block.get_text(' ', strip=True)
        if not BRAND.search(quote):
            heading = block.find_previous(['h1','h2','h3','h4'])
            title = heading.get_text(' ', strip=True) if heading else ''
            if not BRAND.search(title) or OTHER.search(title):
                continue
            quote = title + ' | ' + quote
        facts.extend(facts_in_text(quote, url, at, 'website'))
    for a in soup.select('a[href]'):
        label = a.get_text(' ', strip=True)
        href = urljoin(url, a['href'])
        if (re.fullmatch(r'(?:WEB|Web|オンライン|診療|来院)?予約(?:はこちら|する|ページ)?|예약하기', label)
            and urlsplit(href).scheme == 'https' and urlsplit(href).hostname
            and not re.search(r'(^|\.)(?:line\.me|lin\.ee)$', urlsplit(href).hostname)):
            facts.append(dict(field='booking_url', value=href, quote=label, source_url=url,
                              channel='website', source_date='', checked_at=at))
    return facts

def record_facts(row, facts):
    records = row.setdefault('condition_observations', [])
    for fact in facts:
        key = ('field','source_url','source_date','value','quote')
        prior = next((r for r in reversed(records) if all(r.get(k)==fact.get(k) for k in key)), None)
        if prior:
            prior['last_seen'] = fact['checked_at']
        else:
            records.append(dict(fact, last_seen=fact['checked_at']))

def project_conditions(row):
    by_field = {}
    for fact in row.get('condition_observations', []):
        if fact.get('superseded_at'):
            continue
        by_field.setdefault(fact['field'], []).append(fact)
    current = {}
    for field, facts in by_field.items():
        # Undated web text is observable on the check date, but that date
        # cannot establish publication order relative to a dated X notice.
        candidates = []
        for channel in {f['channel'] for f in facts}:
            group = [f for f in facts if f['channel']==channel]
            newest = max(f.get('source_date') or f['last_seen'][:10] for f in group)
            candidates.extend(f for f in group if (f.get('source_date') or f['last_seen'][:10])==newest)
        if all(f.get('source_date') for f in candidates):
            day = max(f['source_date'] for f in candidates)
            candidates = [f for f in candidates if f['source_date']==day]
        values = {f['value'] for f in candidates}
        entry = {'sources': candidates, 'conflict': len(values)>1}
        if field in ('fees','reservation_status'):
            entry['value'] = ' / '.join(sorted(values))
        elif len(values)==1:
            entry['value'] = next(iter(values))
        current[field] = entry
    previous = row.get('current_conditions', {})
    for field in set(previous) | set(current):
        entry = current.get(field,{})
        if field=='supply':
            # Summary and eligibility live apart from price/identity fields.
            row['prescribing_state'] = {'stop':'paused','resume':'active'}.get(entry.get('value'),'unknown')
        elif field in ('ship','foreign','online','fees','reservation_status','booking_url','purchase_limit_pens'):
            row.setdefault('legacy_conditions',{}).setdefault(field,deepcopy(row.get(field)))
            row[field] = entry.get('value', 'unknown' if field in ('ship','foreign','online') else None if field=='purchase_limit_pens' else '')
            if field=='booking_url':
                row['booking_type']='booking' if row[field] else 'none'
                row['booking_checked']=max((f['last_seen'] for f in entry.get('sources',[])),default='')[:10]
    row['current_conditions']=current

def replace_web_facts(row, url, facts, at):
    keys={(f['field'],f['value'],f['quote'],f['source_date']) for f in facts}
    for old in row.get('condition_observations',[]):
        if old['channel']=='website' and old['source_url']==url:
            key=(old['field'],old['value'],old['quote'],old['source_date'])
            if key not in keys:
                old.setdefault('superseded_at',at)
            else:
                old.pop('superseded_at',None)
    record_facts(row,facts)
