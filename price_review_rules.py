"""Reconcile only evidence with explicit, independently checkable price conditions."""
import re
import unicodedata
from datetime import date
from price_engine_v2 import BRAND, OTHER, DOSE


def normal(text):
    return ' '.join(unicodedata.normalize('NFKC',text).split())


def pair_choice(entries,text,at):
    if len(entries)!=2 or entries[0]['pens']!=entries[1]['pens']:
        return None
    for old,new in (entries,entries[::-1]):
        first,second=normal(old['quote']),normal(new['quote'])
        if 'お薬代' in second and '税込' in second and '総額' in first:
            fee=re.search(r'再診料\s*([\d,]+)円含む',first)
            if fee and fee[1].replace(',','').isdigit() and old['raw_yen']-new['raw_yen']==int(fee[1].replace(',','')):
                return dict(new,review_note='약값만 표시 · 재진료 별도')
        effective=None
        if '旧料金' in first:
            m=re.search(r'新料金[^|]*?(20\d\d)/(\d{1,2})/(\d{1,2})[〜~]',second)
            if m:effective=m.groups()
        elif 'まで' in first and '1本あたり' in text and new['pens']==1:
            m=re.search(r'(\d{1,2})月(\d{1,2})日以降',second)
            if m:
                years=set(re.findall(r'(20\d\d)年'+m[1]+'月'+m[2]+r'日.{0,64}?マンジャロ.{0,16}?価格を改定',text))
                if len(years)==1:effective=(years.pop(),m[1],m[2])
        if effective:
            try:start=date(*map(int,effective)).isoformat()
            except ValueError:continue
            if start<=at[:10]:
                return dict(new,source_date=start,review_note=start+'부터 적용되는 개정 요금')
    return None


def reconcile(prices,proof,diag,soup,at):
    text=normal(soup.get_text(' ',strip=True))
    # Comparison articles can contain other clinics' tables, even on an official domain.
    title=normal(soup.title.get_text(' ',strip=True)) if soup.title else ''
    if BRAND.search(title) and re.search(r'おすすめ.{0,10}(?:クリニック|医院).{0,6}\d+選|クリニック\d+選',title):
        return {},{},dict(reason='comparison_article')
    for d in list(diag.get('conflicts',[])):
        entries=diag.get('conflict_evidence',{}).get(d,[])
        if not entries or set(diag.get('conflict_prices',{}).get(d,[]))!={e['equivalent_12'] for e in entries}:
            continue
        choice=pair_choice(entries,text,at)
        # A treatment count is not a pen count for multi-week packages.
        wrong_unit=all(e['pens']==1 and re.search(r'[24]週間分.*?\|\s*1回\s*\|',normal(e['quote'])) for e in entries)
        if not choice and not wrong_unit:continue
        if wrong_unit:
            diag['reason']='price_evidence_unresolved'
            diag['layout_issues']=['ambiguous_quantity']
        else:
            proof[d]=choice
            prices[d]=choice['equivalent_12']
        diag['conflicts'].remove(d)
        diag['conflict_evidence'].pop(d,None)
        diag['conflict_prices'].pop(d,None)
    # Use the printed tax-inclusive amount only if the same dose and pack are adjacent.
    for d,e in list(proof.items()):
        if e.get('tax')=='세전 가격에 소비세 10% 가산':continue
        pattern=(r'マンジャロ\s*'+re.escape(d)+r'(?:\.0)?mg\s*'+str(e['pens'])+
                 r'本\s*¥\s*'+format(e['raw_yen'],',')+r'\s*\(税込\s*¥\s*(\d{1,3}(?:,\d{3})+)\)')
        matches=list(re.finditer(pattern,text,re.I))
        if not matches or len({m[1] for m in matches})!=1:continue
        gross=int(matches[0][1].replace(',',''))
        if abs(gross*10-e['raw_yen']*11)>10:continue
        prices[d]=round(gross*12/e['pens'])
        proof[d]=dict(e,raw_yen=gross,equivalent_12=prices[d],tax='세금 포함',
                      quote=matches[0][0],review_note='공식 세금 포함 금액')
    return prices,proof,diag


def per_pen(text):
    text=normal(text)
    if not BRAND.search(text) or OTHER.search(text) or re.search(r'限定|割引|初回|再診|初診|税抜|キャンペーン|会員|旧料|1箱|のみ|対象|まで',text):
        return {}
    found={}
    for m in re.finditer(r'(?<![\d.])(\d+(?:\.\d+)?)mg\s*(?:\(4週間分\)\s*)?1本(?:あたり)?\s*(\d{1,3}[,.]\d{3})円(?![〜~]|から)',text,re.I):
        if not DOSE.fullmatch(m[1]+'mg'):return {}
        dose=m[1].removesuffix('.0')
        if dose in found:return {}
        found[dose]=int(re.sub('[,.]','',m[2]))
    return found


def image_proof(assets,at):
    # Both OCR passes must independently tie the same dose to an explicit per-pen price.
    if len(assets)!=1:return {}
    offers={}
    for a in assets:
        texts=a.get('excerpts',[])
        if a.get('status')!='price_text_candidate' or len(texts)!=2:continue
        def read(text):
            if len(text)>=700:return {}
            # Only remove a complete, clearly separate first-visit row when the drug
            # name is repeated and a standard dose row follows.
            text=re.sub(r'初回\s*(\d+(?:\.\d+)?mg)\s*\(\d+本まで\)\s*1本\s*[\d,.]+円\s*(?=チルゼパチド\s*\1)','',normal(text))
            return per_pen(text)
        a1,a2=map(read,texts)
        for d,amount in a1.items():
            if amount<=0 or a2.get(d)!=amount:continue
            quote=f'マンジャロ {d}mg 1本 {amount:,}円'
            offers.setdefault(d,{})[amount]=dict(dose=d,raw_yen=amount,pens=1,equivalent_12=amount*12,
                quote=quote,source_url=a['url'],checked_at=at,source_type='공식 이미지 OCR',
                review_note='공식 이미지 OCR 2회 일치 · 펜당 가격')
    return {d:next(iter(v.values())) for d,v in offers.items() if len(v)==1}
