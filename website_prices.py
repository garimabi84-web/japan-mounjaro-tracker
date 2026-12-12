"""Parse a clinic's attributable pages without clinic IDs or expected doses."""
import re
from collections import defaultdict

from bs4 import BeautifulSoup
from observations import source_day
from price_engine_v2 import BRAND, DOSE, OTHER, OLD, INTRO, YEN, NON_PRICE
from price_layouts import (clean, dose, evidence, grid, plan_page,
                           route_prices, shipping_breakdown, yen, column_price_tables, scoped_structured_prices)
from price_recovery import paired_prices
from strict_price_parser import extract_with_evidence
from pack_layouts import explicit_rows, prepare
from price_explicit_recovery import recover_explicit
from multilingual_pack_tables import multilingual_pack_offers, structured_offers
from scoped_tariffs import tariff_offers
from comparable_packs import comparable_offers, pack_tables, reconcile_week_rows
from conditional_tariffs import conditional_offers
from linked_tariffs import linked_offers, isolate_verified_packs
from dynamic_tariffs import eligible, inspect_rates, period_cards

def table_offers(soup, url, at):
    page = clean(soup.get_text(' ', strip=True))
    # An effective date belongs to its revision announcement.
    revision = re.search(r'(?:新料金適用(?:開始)?日|料金改定日)\s*[:：]?\s*(20\d\d年\s*\d+月\s*\d+日)', page)
    effective = source_day(revision[1]) if revision else ''
    for table in soup.select('table'):
        rows = grid(table)
        heading = table.find_previous(['h1','h2','h3','h4','caption'])
        title = clean(heading.get_text(' ',strip=True)) if heading else ''
        previous = table.find_previous_sibling()
        local_note = clean(previous.get_text(' ',strip=True)) if previous and previous.name in ('p','div','h1','h2','h3','h4','h5','h6') else ''
        local_revision = bool(revision and BRAND.search(local_note) and not OTHER.search(local_note) and re.search(r'4本\s*(?:/|\()\s*4週',local_note))
        if not rows or OTHER.search(title):
            continue
        for i, headers in enumerate(rows):
            for j, label in enumerate(headers):
                if j==0 or NON_PRICE.search(label) or INTRO.search(label) or OLD.search(label):
                    continue
                pack = re.fullmatch(r'(1|2|4|8|12)\s*本(?:\s*\([^)]*\))?|(?:3\s*[ヶか]?月|3개월)\s*\(\s*(12)\s*(?:本|펜|개)\s*\)',label)
                pens = int(pack[1] or pack[2]) if pack else 0
                if label=='価格(1本あたり)':
                    pens=1
                if effective and effective<=at[:10] and re.search(r'4本\s*(?:/|\()\s*4週',page):
                    month,day = map(int,effective.split('-')[1:])
                    if label==f'{month}月{day}日以降' or ('現在の料金' in page and label=='料金(税込)'):
                        pens=4
                for row in rows[i+1:]:
                    if len(row)<=j or not row[0] or INTRO.search(row[0]) or OTHER.search(' '.join(row)):
                        continue
                    if not BRAND.search(title+' '+row[0]) and not (local_revision and effective and pens==4 and re.fullmatch(r'(?:\d+月\d+日以降|料金\(税込\))',label)):
                        continue
                    d=dose(row[0])
                    if not d or NON_PRICE.search(row[j]):
                        continue
                    raw=yen(row[j],allow_bare='単位:円' in page)
                    if not raw:
                        typed=re.fullmatch(r'([\d,]+)円\s*\(?税込\s*([\d,]+)円\)?|([\d,]+)円\s+([\d,]+)円\(税込\)',row[j])
                        if typed:
                            pretax,taxed=[int(v.replace(',','')) for v in typed.groups() if v]
                            if round(pretax*1.1)==taxed:
                                raw=taxed
                    if pens and raw:
                        q=f'{d}mg | {label} | {row[j]}'
                        if not re.search(r'円|¥|엔',row[j]):
                            q+='円'
                        yield evidence(d,pens,raw,q,url,tax='원문 확인')
                    if label=='3ヶ月定期':
                        monthly=re.fullmatch(r'[\d,]+円/月\s*\(税込([\d,]+)円/月\)\s*合計([\d,]+)円',row[j])
                        if monthly:
                            rate,total=map(lambda v:int(v.replace(',','')),monthly.groups())
                            if rate*3==total:
                                yield evidence(d,12,total,f'{d}mg | 3ヶ月定期 | 合計{total:,}円',url)
                    fee=re.search(r'マンジャロ(\d+)本と診察料\s*([\d,]+)円込',label)
                    if fee and raw and j>0:
                        one=re.fullmatch(r'1本\s*([\d,]+)円',row[j-1])
                        if one:
                            unit=int(one[1].replace(',',''))
                            if raw==unit*int(fee[1])+int(fee[2].replace(',','')):
                                yield evidence(d,1,unit,f'{row[0]} | {row[j-1]}',url)

def read_prices(html, url, at, mode='', shared=False):
    soup = BeautifulSoup(html,'html.parser')
    card_proof={}
    cards=period_cards(soup)
    interactive=eligible(soup) or cards
    for hidden in soup.select('script,style,template,noscript,[hidden],[aria-hidden=true],del,s'):
        hidden.decompose()
    text=clean(soup.get_text(' ',strip=True))
    diag={}
    if not BRAND.search(text) and not interactive:
        return {},{},dict(reason='product_not_found')
    has_dose=bool(DOSE.search(text))
    has_yen=bool(YEN.search(text))
    revision=re.search(r'(?:新料金適用(?:開始)?日|料金改定日)\s*[:：]?\s*(20\d\d年\s*\d+月\s*\d+日)',text)
    if revision and source_day(revision[1])>at[:10]:
        return {},{},dict(reason='향후 적용 가격표')
    # A route-specific table is detected from the price context itself, even
    # when there is only one catalog row for the URL.
    route_labels=set()
    for table in soup.select('table'):
        caption=table.find('caption')
        prev=table.find_previous_sibling()
        heading=table.find_previous(['h2','h3','h4'])
        label=clean(' '.join(x.get_text(' ',strip=True) for x in (caption,prev,heading) if x))
        # Availability prose is not a tariff heading. Keep route-specific
        # captions, headings and price notes, including both on a shared page.
        if prev and prev.name in ('p','div') and not re.search(
                r'価格|料金|費用|代金|金額|円|가격|요금|비용|금액|price|fee',prev.get_text(),re.I):
            availability=re.search(r'対応|可能|利用|가능|available',prev.get_text(),re.I)
            if availability:
                label=clean(' '.join(x.get_text(' ',strip=True) for x in (caption,heading) if x))
        local=clean(table.get_text(' ',strip=True))
        if not BRAND.search(label+' '+local) or not DOSE.search(local) or not YEN.search(local):
            continue
        if re.search(r'オンライン(?:診療|処方)|온라인(?:진료|처방)',label):
            route_labels.add('online')
        if re.search(r'(?:来院|対面)(?:診療|処方|価格|料金)?|방문(?:진료|처방|가격)',label):
            route_labels.add('visit')
    if shared or route_labels=={'online','visit'}:
        if mode not in ('온라인','방문'):
            return {},{},dict(reason='공통 페이지에서 진료 경로별 가격을 구분할 수 없음')
        prices,proof=route_prices(html,url,mode)
        if not prices:
            prices,proof=scoped_structured_prices(str(soup),url,mode,at)
            proof={d:e for d,e in proof.items() if 'route_total_yen' in e}
            prices={d:prices[d] for d in proof}
        if not prices:
            return {},{},dict(reason='공통 페이지에서 진료 경로별 가격을 구분할 수 없음')
        return prices,proof,diag
    if url.startswith('https://') and interactive and (cards or not (has_dose and has_yen)):
        proof=inspect_rates(html,url,BeautifulSoup(html,'html.parser'),diag)
        if proof and not cards:return {d:e['equivalent_12'] for d,e in proof.items()},proof,diag
        if cards:card_proof=proof
    prepare(soup)
    prices,proof=extract_with_evidence(str(soup),url,diag)
    extra=[]
    # Additional layout readers must not reintroduce hidden price tables
    # or broaden a mixed-drug page's scope.
    if not soup.select_one('[style*="display:none"] table,[style*="display: none"] table'):
        extra.extend(table_offers(soup,url,at))
        extra.extend(explicit_rows(soup,url))
        extra.extend(recover_explicit(soup,url))
        extra.extend(multilingual_pack_offers(soup,url))
        extra.extend(structured_offers(soup,url,diag))
        plan=plan_page(str(soup),url)
        if plan:
            extra.append(plan)
        for result in (paired_prices(str(soup),url),
                       column_price_tables(str(soup),url),scoped_structured_prices(str(soup),url,mode,at)):
            if result:
                extra.extend(result[1].values())
        breakdown=shipping_breakdown(str(soup),url)
        if breakdown:
            if breakdown[2]>at[:10]:
                return {},{},dict(reason='향후 예약에 적용되는 가격')
            extra.extend(dict(e,source_date=breakdown[2]) for e in breakdown[1].values())
        if not prices and not proof and not extra and not diag.get("conflicts"):
            extra.extend(tariff_offers(soup,url))
            if not extra:extra.extend(comparable_offers(soup,url,at))
            if not extra:extra.extend(conditional_offers(soup,url,at))
            if not extra:extra.extend(linked_offers(soup,url))
    elif not prices and not proof and not diag.get('conflicts'):
        # A hidden language panel must not suppress independent, visible tables.
        extra.extend(e for e in pack_tables(soup,url) if e['pens']==12)
    # Prefer a directly quoted 12-pack over extrapolating smaller packs.
    # Equal-size disagreements are genuine alternatives, not last-write-wins.
    grouped=defaultdict(list)
    for ev in [*proof.values(), *extra, *card_proof.values()]:
        grouped[ev['dose']].append(ev)
    prices,proof={},{}
    for d, entries in grouped.items():
        if d in diag.get('conflicts',[]):
            continue
        largest=max(e['pens'] for e in entries)
        candidates=[e for e in entries if e['pens']==largest]
        vals={e['equivalent_12'] for e in candidates}
        if len(vals)==1:
            proof[d]=candidates[0]
            prices[d]=proof[d]['equivalent_12']
        else:
            diag.setdefault('conflicts',[]).append(d)
            diag.setdefault('conflict_prices',{})[d]=sorted(vals)
            diag.setdefault('conflict_evidence',{})[d]=candidates
    if not prices and not diag.get('conflicts'):
        diag.setdefault('reason','price_evidence_unresolved' if has_dose and has_yen else 'price_not_found')
    from price_review_rules import reconcile
    prices,proof,diag=reconcile(prices,proof,diag,soup,at)
    reconcile_week_rows(soup,url,prices,proof,diag)
    if proof and not diag.get('conflicts'):
        isolate_verified_packs(soup,url,prices,proof)
    return prices,proof,diag
