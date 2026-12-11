"""Read-only failure diagnostics. Never use these heuristics as price evidence."""
import re
from price_engine_v2 import BRAND, OTHER, DOSE, YEN, INTRO, OLD, quantity, norm

SWITCH=re.compile(r'(?:マンジャロ|mounjaro|마운자로).{0,180}(?:中止|終了|休止|変更|切り替え|중단|전환|discontinu|switch)',re.I)
FEE=re.compile(r'診察料|送料|手数料|初診料|再診料|배송료|진찰료|consultation fee|shipping fee',re.I)

def local_fragments(soup):
    for node in soup.select('tr,dl,li,p,section,article,div'):
        t=norm(node.get_text(' ',strip=True))
        if len(t)>650 or not t:continue
        if BRAND.search(t) or (DOSE.search(t) and YEN.search(t)):
            yield t

def diagnose_layout(soup):
    text=norm(soup.get_text(' ',strip=True))
    if not BRAND.search(text):return ['product_not_found']
    labels=set()
    if SWITCH.search(text):labels.add('product_change_or_stop_mention')
    candidates=[t for t in local_fragments(soup) if BRAND.search(t) and DOSE.search(t) and YEN.search(t)]
    if not candidates:
        if DOSE.search(text) and YEN.search(text):
            labels.add('product_dose_amount_not_locally_linked')
        else:labels.add('no_local_dose_or_amount')
    else:
        for t in candidates:
            if OTHER.search(t):labels.add('mixed_product_fragment')
            elif OLD.search(t) or INTRO.search(t):labels.add('historical_or_conditional_fragment')
            elif FEE.search(t):labels.add('fee_context')
            elif not quantity(t)[0]:labels.add('missing_or_ambiguous_pack')
            else:labels.add('explicit_pack_unparsed')
    return sorted(labels)
