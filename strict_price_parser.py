#!/usr/bin/env python3
"""Stable public adapter for fail-closed 12-pen source price engine V2.

Production callers use this module; the engine stores original amount, explicit
pen quantity or three-month contract, dose and exact page excerpt per price.
"""
from price_engine_v2 import parse_official_v2, self_test as engine_self_test, BRAND, DOSE, YEN, norm
import os, re, threading, urllib.parse
from bs4 import BeautifulSoup

# Bound simultaneous browsers, not the number of clinics rendered.
_RENDER_LOCK=threading.Lock()
_RENDER_SLOTS=threading.BoundedSemaphore(3)
_RENDER_USED=0
_RENDER_CACHE={}
_VISIBILITY_JS=r"""
() => {
 const nodes=[...document.querySelectorAll('body *')];
 const clone=document.documentElement.cloneNode(true);
 const copies=[...clone.querySelectorAll('body *')];
 // Retain interactive hidden sections: a user can reveal a tab/accordion.
 // Do not assume their prices are stale merely because the initial view hides them.
 const targets=new Set();
 for(const el of document.querySelectorAll('[aria-controls],[data-target],[data-bs-target],[href^="#"],[for]')){
   for(const attr of ['aria-controls','data-target','data-bs-target','href','for']){
     const value=el.getAttribute(attr)||'';
     for(const token of value.split(/\s+/)) if(token) targets.add(token.replace(/^#/,''));
   }
 }
 const interactive=el=>{
   for(let p=el;p&&p!==document.body;p=p.parentElement){
     if(p.id&&targets.has(p.id))return true;
     if(p.matches('details,dialog,[role="tabpanel"],[role="dialog"],[aria-expanded],[data-state],[popover]'))return true;
     if(/(?:^|[-_\s])(tab|tabs|accordion|collapse|collapsible|modal|toggle|drawer|faq|panel)(?:$|[-_\s])/i.test(String(p.className)))return true;
   }
   return false;
 };
 const hidden=el=>{
   for(let p=el;p&&p!==document.documentElement;p=p.parentElement){
     const s=getComputedStyle(p);
     if(s.display==='none'||s.visibility==='hidden'||s.visibility==='collapse'||s.contentVisibility==='hidden'||Number(s.opacity)===0)return true;
   }
   return false;
 };
 // Mark only price-bearing sections whose CSS explicitly hides them.
 // Preserve interactive ancestors and their descendants even if hidden.
 let removed=[];
 for(let i=nodes.length-1;i>=0;i--){
   const el=nodes[i],copy=copies[i];
   if(!copy||!hidden(el)||interactive(el))continue;
   const hasControl=el.querySelector('details,dialog,[role="tabpanel"],[aria-expanded],[data-state],[popover]');
   if(hasControl||[...el.querySelectorAll('[id]')].some(x=>targets.has(x.id)))continue;
   // Record hidden price-bearing text itself, not unrelated hidden menus.
   // Keep the exact text for dose/amount diagnostics.
   const text=el.textContent||'';
   if(/(?:マンジャロ|mounjaro|mg)/i.test(text)&&/\d[\d,]*\s*(?:円|엔)|[¥￥]\s*\d/i.test(text)&&text.length<12000)removed.push(text);
   copy.remove();
 }
 return {html:clone.outerHTML,removed};
}
"""
def same_host(a,b):
    def host(x):return (urllib.parse.urlsplit(x).hostname or '').lower().removeprefix('www.')
    return bool(host(a)) and host(a)==host(b)

def rendered_views(url):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE"),headless=True,args=['--no-sandbox'])
        try:
            out=[]
            for viewport in ({'width':1366,'height':900},{'width':390,'height':844}):
                page=browser.new_page(viewport=viewport,is_mobile=viewport['width']<500,
                                      has_touch=viewport['width']<500)
                try:
                    response=page.goto(url,wait_until='domcontentloaded',timeout=15000)
                    if not response or not response.ok or not same_host(url,page.url):return None
                    try:page.wait_for_load_state('networkidle',timeout=3000)
                    except Exception:pass
                    page.wait_for_timeout(600)
                    data=page.evaluate(_VISIBILITY_JS)
                    out.append((data['html'],data['removed']))
                finally:page.close()
            return out
        finally:browser.close()

def combine_views(raw_prices,raw_items,raw_diag,views,url,observed=None):
    # A visible conflict or different desktop/mobile prices is never resolved
    # by picking the lower price. Require both views to independently agree.
    parsed=[]
    for html,removed in views:
        d={}
        prices,_,items=parse_official_v2(html,url,d)
        parsed.append((prices,items,d,removed))
    a,b=parsed
    if observed is not None:
        for prices,items,d,removed in parsed:
            for dose,amount in prices.items():
                observed.setdefault(dose,set()).add(amount)
            for dose,amounts in d.get('conflicts',{}).items():
                observed.setdefault(dose,set()).update(amounts)
    out={};proof={};blocked=set(raw_diag.get('conflicts',{}))
    blocked.update(a[2].get('conflicts',{}));blocked.update(b[2].get('conflicts',{}))
    for dose in set(a[0])|set(b[0]):
        if dose not in a[0] or dose not in b[0] or a[0][dose]!=b[0][dose]:
            blocked.add(dose)
    for dose,amount in a[0].items():
        if b[0].get(dose)!=amount or dose in a[2].get('conflicts',{}) or dose in b[2].get('conflicts',{}):continue
        # A raw conflict is resolved only with evidence that a hidden element
        # was removed in both renderings; otherwise fail closed.
        if dose in raw_diag.get('conflicts',{}):
            # Require a hidden element that contains this dose AND a price
            # on each viewport, rather than an unrelated hidden menu.
            def hidden_dose(blocks):
                return any(re.search(r'(?<![\d.])'+re.escape(dose)+r'(?:[.]0)?\s*mg\b',norm(t),re.I) and YEN.search(norm(t)) for t in blocks)
            if not (hidden_dose(a[3]) and hidden_dose(b[3])):continue
        if dose in raw_prices and raw_prices[dose]!=amount:continue
        out[dose]=amount
        proof[dose]={**a[1][dose],'visibility_verified':True,'visibility_views':'desktop+mobile'}
        blocked.discard(dose)
    return out,proof,blocked

def extract_with_evidence(source,source_url='',diagnostics=None):
    global _RENDER_USED
    raw_diag={}
    prices,basis,items=parse_official_v2(source,source_url,raw_diag)
    blocked=set(raw_diag.get('conflicts',{}))
    observed={d:set(v) for d,v in raw_diag.get('conflicts',{}).items()}
    for d,v in prices.items():observed.setdefault(d,set()).add(v)
    # Browser work only for ambiguous or failed price extraction on real pages
    # containing medicine, dose and yen evidence (not ordinary content pages).
    txt=norm(BeautifulSoup(source,'html.parser').get_text(' ',strip=True))
    host=(urllib.parse.urlsplit(source_url).hostname or '').lower()
    eligible=(source_url.startswith('https://') and host and
              not re.search(r'(?:^|[.])example(?:[.]|$)',host) and
              BRAND.search(txt) and DOSE.search(txt) and YEN.search(txt))
    if eligible and (blocked or not prices):
        try:
            with _RENDER_LOCK:
                cached=source_url in _RENDER_CACHE
                views=_RENDER_CACHE.get(source_url)
                cap=os.environ.get('PRICE_RENDER_LIMIT')
                allowed=not cached and (cap is None or _RENDER_USED<int(cap))
                if allowed:_RENDER_USED+=1
            if allowed:
                with _RENDER_SLOTS:
                    views=rendered_views(source_url)
                with _RENDER_LOCK:
                    _RENDER_CACHE[source_url]=views
            if views and len(views)==2:
                prices,items,blocked=combine_views(prices,items,raw_diag,views,source_url,observed)
        except Exception as exc:
            print('Rendered price verification unavailable:',source_url,str(exc)[:100],flush=True)
    if diagnostics is not None:
        def conflict_proof(e,d):
            return dict(dose=d,raw_yen=e['source_amount'],pens=e['source_pens'],
                        equivalent_12=e['amount'],quote=e['source_fragment'],tax=e['tax'],
                        source_url=source_url,source_type=e['source_type'],
                        source_kind=e['source_kind'],method=e['method'])
        # On rendered pages, only alternatives present in both visible views
        # qualify. Raw hidden alternatives remain diagnostics, not prices.
        if eligible:
            common={}
            if 'views' in locals() and views and len(views)==2:
                per_view=[]
                for rendered,_ in views:
                    detail={}
                    parse_official_v2(rendered,source_url,detail)
                    per_view.append(detail.get('conflict_items',{}))
                for d,entries in per_view[0].items():
                    amounts={e['amount'] for e in per_view[1].get(d,[])}
                    common[d]=[e for e in entries if e['amount'] in amounts]
        else:
            common=raw_diag.get('conflict_items',{})
        diagnostics['conflict_evidence']={d:[conflict_proof(e,d) for e in entries]
                                          for d,entries in common.items() if d in blocked}
        diagnostics['conflicts']=sorted(blocked)
        diagnostics['raw_conflicts']=raw_diag.get('conflicts',{})
        diagnostics['conflict_prices']={d:sorted(observed.get(d,set())) for d in blocked
                                        if len(observed.get(d,set()))>1}

    proof={}
    for d,e in items.items():
        proof[d]={
            'dose':d,'raw_yen':e['source_amount'],
            'pens':e['source_pens'],'equivalent_12':e['amount'],
            'unit_label':e['source_type'],'source_kind':e['source_kind'],
            'quote':e['source_fragment'],'tax':e['tax'],
            'source_url':source_url or e.get('source_url',''),
            'source_type':e['source_type'],'method':e['method'],
            **({'visibility_verified':True,'visibility_views':e['visibility_views']} if e.get('visibility_verified') else {}),
        }
    return prices,proof

def store_price_conflicts(item,diagnostics,url,checked):
    # Prices stay outside trusted prices: only explicit, independently parsed
    # medicine/dose/quantity candidates with different comparable totals qualify.
    out={}
    for dose,values in diagnostics.get('conflict_prices',{}).items():
        vals=sorted({v for v in values if type(v) is int and v>0})
        if len(vals)>1:
            out[dose]={'amounts':vals,'minimum':vals[0],'source_url':url,'checked_at':checked}
    if out:item['price_conflicts']=out
    return out

def extract_official(source,source_url=''):
    prices,proof=extract_with_evidence(source,source_url)
    explanation=' / '.join(
        f"{d}mg 원문 {e['raw_yen']}엔, 단위 {e['unit_label']}, 12펜 {e['equivalent_12']}엔"
        for d,e in proof.items())
    return prices,('공식 원문 제품·용량·수량·계약기간 독립 검증: '+explanation if proof else '')

def self_test():
    engine_self_test()
    test="""<h2>マンジャロ料金</h2><table>
    <tr><th>用量</th><th>4本価格</th></tr>
    <tr><td>5mg</td><td>25,000円</td></tr></table>"""
    amount,details=extract_with_evidence(test,"https://example.clinic/price")
    assert amount['5']==75000
    assert details['5']['pens']==4 and details['5']['equivalent_12']==75000
    assert details['5']['source_url']=='https://example.clinic/price'
    a='<h2>マンジャロ料金</h2><table><tr><td>マンジャロ5mg（1本）</td><td>4,300円</td></tr></table>'
    b=a.replace('4,300','5,250')
    d={};raw,_,rawitems=parse_official_v2(a+b,'',d)
    assert d['conflicts']['5']==[51600,63000] and not raw
    assert combine_views(raw,rawitems,d,[(a,['5mg 5,250円']),(a,['5mg 5,250円'])],'')[0]=={'5':51600}
    assert not combine_views(raw,rawitems,d,[(a,['5mg 5,250円']),(b,['5mg 4,300円'])],'')[0]
    assert not combine_views(raw,rawitems,d,[(a+b,[]),(a+b,[])],'')[0]
    assert not combine_views(raw,rawitems,d,[(a,[]),(a,[])],'')[0]
    assert not combine_views(raw,rawitems,d,[(a,['10mg 9,000円']),(a,['10mg 9,000円'])],'')[0]
    diag={};p,e=extract_with_evidence(a+b,'https://example.clinic/price',diag)
    assert not p and diag['conflict_prices']=={'5':[51600,63000]}
    rec={};assert store_price_conflicts(rec,diag,'https://example.clinic/price','2026-12-02')['5']['minimum']==51600
    assert 'prices' not in rec and not store_price_conflicts({}, {'conflict_prices':{'5':[51600]}}, '', '')
    print('Evidence adapter and rendered price conflict regression tests passed')

def browser_self_test():
    from playwright.sync_api import sync_playwright
    a='<h2>マンジャロ料金</h2><table><tr><td>マンジャロ5mg（1本）</td><td>4,300円</td></tr></table>'
    b=a.replace('4,300','5,250')
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE"),headless=True,args=['--no-sandbox'])
        try:
            page=browser.new_page()
            for attr,expect in [('style="display:none"',{'5':51600}),('style="visibility:hidden"',{'5':51600}),('style="opacity:0"',{'5':51600}),('',{}),('id="other" role="tabpanel" style="display:none"',{})]:
                html=a+'<section '+attr+'>'+b+'</section>'
                page.set_content(html)
                view=page.evaluate(_VISIBILITY_JS)
                d={};raw,_,items=parse_official_v2(html,'',d)
                pair=(view['html'],view['removed'])
                assert combine_views(raw,items,d,[pair,pair],'')[0]==expect,(attr,view['removed'])
            html='<style>@media(max-width:500px){#desktop{display:none}} @media(min-width:501px){#mobile{display:none}}</style><section id="desktop">'+b+'</section><section id="mobile">'+a+'</section>'
            d={};raw,_,items=parse_official_v2(html,'',d)
            views=[]
            for width in (1366,390):
                page.set_viewport_size({'width':width,'height':900})
                page.set_content(html)
                view=page.evaluate(_VISIBILITY_JS)
                views.append((view['html'],view['removed']))
            assert not combine_views(raw,items,d,views,'')[0], 'different viewport prices must stay blocked'
            print('Browser visibility fixtures passed',flush=True)
        finally:browser.close()

if __name__=='__main__':
    self_test()
    import sys
    if '--browser-self-test' in sys.argv:browser_self_test()
