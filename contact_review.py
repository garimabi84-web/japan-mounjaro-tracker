"""Classify contact evidence on verified official pages without contacting a provider."""
import re
from urllib.parse import urljoin, urlsplit
from unicodedata import normalize

from price_engine_v2 import BRAND

MISSING={'product_not_found','price_not_found'}
LINK=re.compile(r'韓国語|한국어|外国人|international|foreign|korean|/ko(?:/|$)|/kr(?:/|$)|/tw/|contact|お問い合わせ|notice\.html',re.I)
LANG=re.compile(r'한국어\s*(?:가능|지원|통역|상담|문의|예약|대응)|한국인\s*(?:전용|상담)|일본 체류|외국인\s*(?:전용|상담|예약)|통역 지원|(?:韓国語|外国人|多言語|英語|中国語)(?:での|で|の)?(?:対応|予約|相談|受付|専用|患者向け)|中文諮詢|LINE預約|international patients|English.support|Korean.support',re.I)
ACTION=re.compile(r'상담|문의|예약|접수|諮詢|預約|相談|問い合わせ|問合せ|予約|受付|appointment|booking|contact us|inquir',re.I)
CLOSED=re.compile(r'(?:新規(?:患者|受付|の受付|の診療)|初診の受付|新患受付|신규|초진|カカオトーク|카카오톡|LINEでの受付).{0,32}(?:終了|停止|休止|中止|不可|중단|마감|종료|불가)|既存患者様?の?お問い合わせ|診察後のお問い合わせ|기존 환자 전용|no new patients|existing patients only|(?:韓国語|外国人|한국어|외국인).{0,15}(?:できません|お断り|不可|불가)',re.I)
MESSENGERS={'line.me':'LINE','lin.ee':'LINE','pf.kakao.com':'카카오톡','open.kakao.com':'카카오톡','talk.naver.com':'네이버 톡톡'}


def target(row):
    wc=row.get('website_collection') or {}
    return (wc.get('status')=='checked' and row.get('price_review_code') in MISSING
            and not row.get('identity_conflict') and not any((row.get('prices') or {}).values())
            and not row.get('price_conflicts'))


def channel(url):
    try:
        p=urlsplit(url)
        if p.scheme!='https' or not p.hostname or p.username or p.password or p.port not in (None,443):
            return ''
        if re.search(r'share|/intent|/msg/|/send|/social-plugins',url,re.I) or not p.path.strip('/'):
            return ''
        return next((v for h,v in MESSENGERS.items() if p.hostname==h or p.hostname.endswith('.'+h)),'')
    except ValueError:
        return ''


def additional(pages,root):
    seen={url for url,_,_ in pages}
    choices={}
    for url,_,doc in pages:
        for a in doc.select('a[href]'):
            try:
                u=urljoin(url,a['href']).split('#')[0]
                p=urlsplit(u)
                if (u in seen or p.scheme!='https' or p.username or p.password or p.port not in (443,None)
                    or (p.hostname or '').removeprefix('www.')!=root):continue
                if LINK.search(u+' '+a.get_text(' ',strip=True)):
                    choices[u]=int(not re.search(r'korea|/ko/|/kr/|foreign|international',u,re.I))
            except ValueError:
                continue
    return sorted(choices,key=lambda u:(choices[u],len(u),u))[:4]


def inspect(pages,at,errors=()):
    report=dict(checked_at=at,pages=len(pages),errors=list(errors),channels=[])
    seen=set()
    for url,_,doc in pages:
        text=normalize('NFKC',' '.join(doc.get_text(' ',strip=True).split()))
        def evidence(match):
            return dict(source=url,quote=text[max(0,match.start()-24):match.end()+52])
        product=BRAND.search(text)
        if product:report.setdefault('product',evidence(product))
        closed=CLOSED.search(text)
        if closed and (product or LANG.search(text) or re.search('LINE|카카오|カカオ',text,re.I)):
            report.setdefault('restriction',evidence(closed))
        language=LANG.search(text)
        # A language selector or a translated page about an unrelated procedure is insufficient.
        if product and len(re.findall('[가-힣]',text))>=30:
            language=language or re.search('예약|상담|문의',text)
        for a in doc.select('a[href]'):
            try:u=urljoin(url,a['href'])
            except ValueError:continue
            kind=channel(u)
            if not kind:continue
            label=' '.join(a.get_text(' ',strip=True).split()) or a.get('aria-label','')
            record=dict(kind=kind,url=u,source=url,quote=label[:120])
            if u not in seen and len(report['channels'])<12:
                report['channels'].append(record)
                seen.add(u)
            if not closed and not CLOSED.search(label) and ((LANG.search(label) and ACTION.search(label)) or
                    (kind=='카카오톡' and ACTION.search(label)) or
                    (language and ACTION.search(label) and product)):
                report.setdefault('contact',dict(record,quote=label[:120] or kind))
        if not closed and product and language and ACTION.search(text[max(0,language.start()-120):language.end()+120]):
            report.setdefault('contact',dict(evidence(language),kind='다국어 예약·문의 안내',url=url))
    return report


def screened(row):
    """Only previously screened, unresolved rows use the archive override."""
    record=row.get('contact_review') or {}
    wc=row.get('website_collection') or {}
    return (record.get('scope')=='insufficient_layout' and wc.get('status')=='checked'
            and wc.get('checked_at') and record.get('source_checked_at')==wc['checked_at']
            and record.get('source_root')==wc.get('url') and not row.get('identity_conflict')
            and row.get('price_review_code')=='table_format_unconfirmed'
            and not row.get('price_verified') and not row.get('price_conflicts')
            and not any((row.get('prices') or {}).values()))


def inspect_screened(pages,at,source_root,source_checked_at,errors=()):
    report=inspect(pages,at,errors)
    report.update(scope='insufficient_layout',source_root=source_root,
                  source_checked_at=source_checked_at,urls=[u for u,_,_ in pages])
    explicit=re.compile(r'(?:if you are not Japanese|for (?:international|foreign) patients)[,:]?\s*(?:please )?contact us (?:via|by) (?:LINE|e-?mail)[^.]{0,50}|(?:카카오톡|LINE)(?:\s*(?:·|/|또는)\s*(?:카카오톡|LINE))?\s*(?:상담|문의)',re.I)
    for url,_,doc in pages:
        visible=normalize('NFKC',' '.join(doc.get_text(' ',strip=True).split()))
        m=explicit.search(visible)
        if m and not CLOSED.search(visible) and not re.search(r'문의\s*(?:불가|중단)|상담\s*불가',visible):
            report['contact']=dict(kind='외국인 문의 안내',url=url,source=url,quote=m[0])
            break
    return report


def decision(row,has_history):
    wc=row.get('website_collection') or {}
    review=row.get('contact_review') or {}
    if screened(row):
        if (review.get('contact') and not review.get('restriction') and row.get('foreign')!='no'
                and 'paused' not in (row.get('status'),row.get('prescribing_state'))):
            return 'inquiry','외국인 문의 창구 확인 · 마운자로 가격 및 처방 가능 여부는 문의 필요'
        if not review.get('pages'):
            return 'archive','가격 근거 부족 · 공식 페이지 접근 실패로 외국인 문의 창구 미확인'
        if review.get('restriction') or review.get('contact'):
            return 'archive','가격 근거 부족 · 외국인 또는 신규 접수 제한 재확인 필요'
        return 'archive','가격 근거 부족 · 확인한 공식 페이지에서 외국인 문의 창구 미확인'
    if not target(row) or not review.get('pages') or review.get('checked_at')!=wc.get('checked_at'):
        return None
    contact=review.get('contact')
    blocked=(row.get('foreign')=='no' or 'paused' in (row.get('status'),row.get('prescribing_state'))
             or review.get('restriction'))
    if contact and not blocked:
        if review.get('product') and row.get('price_review_code')=='price_not_found':
            return 'inquiry','약명과 외국인 상담·예약 안내 확인 · 가격과 신규 처방 여부는 문의 필요'
        if has_history:return 'recovery','과거 가격과 외국인 창구 확인 · 현재 취급 여부 재확인'
        return 'weekly','외국인 창구 확인 · 현재 약명 확인 필요'
    if blocked and not wc.get('page_errors') and not review.get('errors') and not wc.get('image_candidates') and not wc.get('navigation_truncated'):
        return 'archive','신규 외국인 문의 가능 여부 미확인 · 접수 제한 또는 중단 근거 있음'
    if (wc.get('page_errors') or wc.get('navigation_truncated') or wc.get('image_candidates')
            or wc.get('image_candidates_truncated') or review.get('errors') or
            (row.get('price_review_code')=='product_not_found' and
             (wc.get('pages_checked',0)<2 or review.get('product')))):
        return 'weekly','미확인 페이지 또는 이미지가 있어 추가 검증 필요'
    if row.get('price_review_code')=='product_not_found':
        return 'archive','확인한 페이지에서 약명과 외국인 문의 창구를 찾지 못함'
    return 'archive','확인한 페이지에서 공개 가격과 외국인 문의 창구를 찾지 못함'
