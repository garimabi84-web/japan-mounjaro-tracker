"""Read public, tax-inclusive monthly rates after selecting non-transactional tabs."""
import os
import re
from threading import BoundedSemaphore
from urllib.parse import urlsplit
from price_engine_v2 import BRAND, OTHER, INTRO, OLD, DOSE, YEN
from price_layouts import clean

MONTHLY='처방 기간별 월 단가'
SLOTS=BoundedSemaphore(2)
SELECTOR='button[aria-pressed],button[role=tab],button[aria-expanded],summary'
CHOICE=re.compile(r'온라인\s*진료|(?:[가-힣 ]+)?내원\s*\(대면\s*진료\)|대면\s*진료|オンライン診療|来院(?:診療)?|対面診療|料金表?|費用|価格表?|요금표|가격표')
TERM=re.compile(r'([1-9]\d?)(?:[~〜–-]([1-9]\d?))?(?:개월|[ヶかカヵ]月)(?:처방|処方|分)?')
RISK=re.compile(r'할인|첫달|한정|정기|예시|割引|定期|一例|保険|税込別|税抜|별도|보험|선착순|[％%]')
def compact(s):
    return re.sub(r'\s+','',clean(s))

def period(label):
    m=TERM.fullmatch(compact(label))
    if not m:return None
    a,b=int(m[1]),int(m[2] or m[1])
    return (a,b) if a<=b else None

def monthly_table(title,rows):
    t=compact(title)
    if not re.fullmatch(r'(?:요금표|가격표|料金表?|価格表?)\(1(?:개월당|[ヶかカヵ]月(?:あたり|当たり))[·・,]?(?:세금포함|税込み?)\)',t):return {}
    if any(p.search(t) for p in (RISK,INTRO,OLD,OTHER)):return {}
    if len(rows)<2 or not rows[0] or compact(rows[0][0]) not in ('용량','用量','容量'):return {}
    terms=[period(v) for v in rows[0][1:]]
    if not all(terms):return {}
    indices=[i for i,(a,b) in enumerate(terms,1) if a<=3<=b]
    if len(indices)!=1:return {}
    j=indices[0]
    result={}
    for row in rows[1:]:
        if len(row)!=len(rows[0]):return {}
        dose=DOSE.fullmatch(clean(row[0]))
        money=YEN.fullmatch(clean(row[j]))
        if not dose or not money:return {}
        d=dose[1].removesuffix('.0')
        raw=int(re.sub(r'\D','',money[0]))
        if d in result or raw<=0:return {}
        result[d]=(raw,rows[0][j],row[0],row[j])
    return result

def option_labels(doc):
    labels=[]
    for node in doc.select(SELECTOR):
        if node.find_parent('form') or node.has_attr('form') or node.get('type','button')!='button':continue
        label=clean((node.find(['span','strong']) or node).get_text(' ',strip=True))
        if CHOICE.fullmatch(label):labels.append(label)
    return labels

def eligible(doc):
    heading=doc.find('h1')
    return bool(heading and BRAND.search(heading.get_text()) and option_labels(doc))

def static_assets(url,doc):
    # Replay only this official response and its static dependencies. No API,
    # booking, form, analytics, or navigation requests can leave the browser.
    from concurrent.futures import ThreadPoolExecutor
    from urllib.parse import urljoin
    import requests
    origin=urlsplit(url)
    assets={}
    for node in doc.select('script[src],link[rel~=stylesheet][href]'):
        u=urljoin(url,node.get('src') or node.get('href') or '')
        parts=urlsplit(u)
        if (parts.scheme,parts.netloc)!=(origin.scheme,origin.netloc):continue
        if not parts.path.endswith(('.css','.js','.mjs')):continue
        assets[u]='text/css' if node.name=='link' else 'application/javascript'
    if len(assets)>32:raise ValueError('too many dependencies')
    def load(u):
        for attempt in range(2):
            try:
                r=requests.get(u,timeout=(15,25),allow_redirects=False)
                if attempt or r.status_code not in (502,503,504):break
            except (requests.Timeout,requests.ConnectionError):
                if attempt:raise
        if r.status_code!=200 or len(r.content)>5000000:raise ValueError('static dependency unavailable')
        return u,(r.content,assets[u])
    with ThreadPoolExecutor(5) as pool:
        return dict(pool.map(load,assets))

def read_view(browser,url,html,assets,labels,width):
    context=browser.new_context(viewport={'width':width,'height':880},is_mobile=width<500,
                                has_touch=width<500,service_workers='block')
    try:
        def serve(route):
            req=route.request
            if req.method=='GET' and req.resource_type in ('script','stylesheet') and req.url in assets:
                body,mime=assets[req.url]
                return route.fulfill(body=body,content_type=mime)
            if req.method=='GET' and req.resource_type=='document' and req.url==url:
                return route.fulfill(body=html,content_type='text/html;charset=utf-8',
                    headers={'Content-Security-Policy':"connect-src 'none'; form-action 'none'; frame-src 'none'; object-src 'none'"})
            route.abort()
        context.route('**/*',serve)
        page=context.new_page()
        page.set_default_timeout(3500)
        if labels is None:return card_view(page,url)
        results={}
        for label in labels:
            page.goto(url,wait_until='load',timeout=10000)
            page.wait_for_timeout(600)
            controls=page.locator(SELECTOR).all()
            choices=[c for c in controls if c.is_visible() and
                     clean(c.inner_text().splitlines()[0])==label and
                     c.evaluate("e=>!e.form && !e.closest('form') && (e.tagName==='SUMMARY'||!e.hasAttribute('type')||e.type==='button')")]
            if len(choices)!=1:return {}
            btn=choices[0]
            if not selected(btn):btn.click()
            page.wait_for_timeout(350)
            if not selected(btn) or page.url!=url:return {}
            heading=page.locator('h1').inner_text()
            if not BRAND.search(heading) or OTHER.search(page.locator('body').inner_text()):return {}
            if any(p.search(heading) for p in (RISK,INTRO,OLD)):return {}
            tables=page.locator('table:visible')
            if tables.count()!=1:return {}
            title,rows=tables.first.evaluate("""t=>{
                const s=t.closest('section,article')||t.parentElement;
                const h=t.caption||s.querySelector('h2,h3,h4');
                return [h && h.getClientRects().length?h.innerText:'',
                        Array.from(t.rows,r=>Array.from(r.cells,c=>c.getClientRects().length?c.innerText:''))];
            }""")
            data=monthly_table(title,rows)
            if not data:return {}
            results[label]=(clean(heading),clean(title),data)
        return results
    finally:context.close()

def selected(btn):
    return btn.evaluate("""e=>e.matches('[aria-pressed=true],[aria-expanded=true],[aria-selected=true],details[open]>summary')""")

def consensus(views,url):
    if len(views)!=2 or not views[0] or views[0]!=views[1]:return {}
    routes=views[0]
    heading,title,data=next(iter(routes.values()))
    if any(other!=data for _,_,other in routes.values()):return {}
    return {d:dict(dose=d,raw_yen=raw,pens=4,equivalent_12=raw*3,source_url=url,
                   source_type=MONTHLY,unit_label='월 단가',period_label=term,route_labels=list(routes),
                   quote=' | '.join([heading,title,term,dose,amount]),tax='세금 포함',
                   method='진료 선택 화면별 월 단가 대조') for d,(raw,term,dose,amount) in data.items()}

def inspect_rates(html,url,doc,diag):
    import requests
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError:
        diag['dynamic_status']='browser_unavailable'
        return {}
    cards=period_cards(doc) and not option_labels(doc)
    labels=None if cards else option_labels(doc)
    diag['dynamic_options']=['3개월'] if cards else labels
    if not cards and (not 1<=len(labels)<=6 or len(set(labels))!=len(labels)):return {}
    try:
        with SLOTS:
            assets=static_assets(url,doc)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_EXECUTABLE'),args=['--no-sandbox'])
                try:
                    views=[read_view(browser,url,html,assets,labels,w) for w in (1366,390)]
                finally:browser.close()
        proof=(views[0] if views[0]==views[1] else {}) if cards else consensus(views,url)
        diag['dynamic_status']='verified' if proof else 'unconfirmed'
        return proof
    except (Error,requests.RequestException,ValueError) as exc:
        diag['dynamic_status']=type(exc).__name__
        return {}


def period_cards(doc):
    h=doc.find('h1')
    return bool(h and BRAND.search(h.get_text()) and doc.select_one('[role=tablist]') and
                re.search(r'3\s*개월',str(doc)) and re.search(r'총액',str(doc)))


def card_view(page,url):
    """Use only a visible duration tab in an offline replay of the official page."""
    page.goto(url,wait_until='load',timeout=10000)
    tabs=page.locator('[role=tablist]:visible')
    if tabs.count()!=1:return {}
    controls=tabs.locator('button[role=tab]:visible').all()
    choices=[c for c in controls if c.evaluate("""e=>!e.form && !e.closest('form,a') &&
        e.childNodes[0]?.nodeType===3 && e.childNodes[0].textContent.trim()==='3개월'""")]
    if len(choices)!=1:return {}
    tab=choices[0]
    if not selected(tab):tab.click()
    tab.page.wait_for_timeout(250)
    if not selected(tab) or page.url!=url:return {}
    title=clean(page.locator('h1').inner_text())
    section=tabs.locator('xpath=ancestor::section[1]')
    if section.count()!=1 or not BRAND.search(title) or OTHER.search(section.inner_text()):return {}
    heading=clean(section.locator('h2').inner_text())
    if not re.search('요금|가격',heading) or any(p.search(title+' '+heading) for p in (RISK,INTRO,OLD)):return {}
    cards=tabs.locator('xpath=following-sibling::*[1]').locator(':scope > :visible').all()
    return card_totals([clean(c.inner_text()) for c in cards],url)


def card_totals(cards,url):
    from price_layouts import evidence,yen
    from linked_tariffs import STRENGTH,dose
    out={}
    for card in cards:
        if any(p.search(card) for p in (RISK,INTRO,OLD,OTHER)):return {}
        m=STRENGTH.search(card)
        amounts=re.findall(r'¥[\d,]+',card)
        if not m or len(STRENGTH.findall(card))!=1 or len(amounts)!=3:return {}
        d=dose(m)
        total=re.search(r'총액\s*(¥[\d,]+)\s*\(12개\)$',card)
        if not total or d in out or not re.search(r'월\s*\(펜 4개\)\s*¥',card) or not re.search(r'1개당\s*¥',card):return {}
        monthly,unit,raw=map(yen,amounts)
        if not all((monthly,unit,raw)) or monthly!=unit*4 or raw!=monthly*3:return {}
        out[d]=dict(evidence(d,12,raw,' | '.join([m[0],'3개월',total[0]]),url,tax='원문 확인'),
                    full_quote=card,method='3개월 선택 · 12펜 총액과 월액·단가 대조')
    return out
