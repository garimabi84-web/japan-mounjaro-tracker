"""Conservative recovery for explicit, locally scoped medicine price rows."""
import re
from price_engine_v2 import BRAND, OTHER, DOSE, INTRO, OLD, norm
from price_layouts import clean, grid, evidence

AMOUNT=r'(?:¥\s*([\d,]+)|([\d,]+)\s*円)'
UNIT=r'(?:([1248]|12)\s*本|([123])\s*(?:ヶ月|か月|ヵ月|カ月|ケ月)\s*分)'
DOSE_LABEL=r'(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)\s*mg'
# A minimum purchase is not the number of pens included in the price.
MIN_ORDER=r'\s*\(\s*\d+\s*本\s*(?:[~〜～]|以上)\s*(?:購入可|購入可能|から購入)\s*\)'
TAX_PAIR=re.compile(AMOUNT+r'\s*\(\s*税込\s*'+AMOUNT+r'\s*\)')
SINGLE=re.compile(AMOUNT+r'(?:\s*\(税込\))?')
CARD=re.compile(DOSE_LABEL+r'\s*(?:\([^)]{1,25}\))?\s*(?:1ヶ月分\s*\(4本\)|1か月分\s*\(4本\)|4本(?:\s*\(1ヶ月分\))?)\s*'+AMOUNT+r'(?:\s*\(税込\))?',re.I)

def amount(groups):
    return int(next(x for x in groups if x).replace(',',''))

def eligible(text):
    return not (OTHER.search(text) or INTRO.search(text) or OLD.search(text)
                or re.search(r'保険適用価格|保険診療価格|診察料|送料|月額|毎月|円\s*/\s*月',text))

def make(d,n,raw,quote,url,tax='원문 확인'):
    return evidence(d.removesuffix('.0'),n,raw,quote,url,tax=tax)

def recover_explicit(soup,url):
    # Tables with branded dose and explicit units in the row itself.
    for table in soup.select('table'):
        for row in grid(table):
            if len(row)!=2:continue
            label,value=map(clean,row)
            if not BRAND.search(label) or not eligible(label+' '+value):continue
            m=re.fullmatch(r'(?:マンジャロ|mounjaro|마운자로)\s*'+DOSE_LABEL+r'\s*(.*)',label,re.I)
            if not m:continue
            d,tail=m[1],m[2]
            n=None
            # A month of 4 pens may be explicitly paired with a day count.
            if re.fullmatch(r'1\s*(?:ヶ月|か月|ヵ月|カ月|ケ月)\s*(?:30日分)?\s*[:：]?\s*4本',tail):
                n=4
            else:
                u=re.fullmatch(UNIT,tail)
                if u:n=int(u[1]) if u[1] else int(u[2])*4
            # Unit may be in the price cell instead of the dose label.
            if not tail:
                u=re.fullmatch(r'(1|2|4|8|12)\s*本\s*('+AMOUNT+r'(?:\s*\(税込\))?)'+r'(?:'+MIN_ORDER+r')?',value)
                if u:
                    n=int(u[1]);raw=amount(u.groups()[2:4])
                    # Do not include the minimum-order qualifier as a pack unit.
                    yield dict(make(d,n,raw,label+' | '+u[1]+'本 '+u[2],url),full_quote=label+' | '+value)
                continue
            if not n:continue
            p=TAX_PAIR.fullmatch(value)
            if p:
                pre=amount(p.groups()[:2]);post=amount(p.groups()[2:])
                if abs(round(pre*1.1)-post)<=1:
                    yield make(d,n,post,label+' | '+value,url,'세금 포함')
                continue
            p=SINGLE.fullmatch(value)
            if p:
                yield make(d,n,amount(p.groups()),label+' | '+value,url,
                           '세금 포함' if '税込' in value else '원문 확인')
    # Cards: exact dose and four-pen total must appear in the same short
    # branded block, never inferred from a neighbouring drug or footer.
    for node in soup.select('div,section,article,li,p,dd'):
        txt=clean(node.get_text(' ',strip=True))
        if len(txt)>330 or not BRAND.search(txt) or not eligible(txt):continue
        matches=list(DOSE.finditer(txt))
        if len(matches)!=1:continue
        for m in CARD.finditer(txt):
            end=txt[m.end():]
            if re.match(r'\s*(?:から|[~〜～])',end):continue
            yield dict(make(m[1],4,amount(m.groups()[1:3]),m[0],url,
                       '세금 포함' if '税込' in m[0] else '원문 확인'),full_quote=txt)
