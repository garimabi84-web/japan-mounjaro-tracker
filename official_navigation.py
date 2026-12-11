"""Bounded same-origin navigation for unresolved official price sources."""
import re
import xml.etree.ElementTree as ET
from collections import deque
from urllib.parse import unquote, urlencode, urljoin, urlsplit, urlunsplit

import requests

PRODUCT=re.compile(r'mounjaro|manjaro|マンジャロ|마운자로|tirzepatide|チルゼパチド|替尔泊肽|替爾泊肽',re.I)
TREATMENT=re.compile(r'glp.?1|medical.?diet|メディカルダイエット|医療ダイエット|肥満|减重|減重|비만|ダイエット|weight.?loss',re.I)
PRICE=re.compile(r'料金|価格|費用|price|fee|cost|가격|비용|价格|價格|自費|自由診療',re.I)
MENU=re.compile(r'診療案内|診療内容|treatment|menu|service|お知らせ|新着|news|notice|information|공지|안내|公告',re.I)
LANG=re.compile(r'/(?:en|ko|kr|zh|cn|tw|english|korean|chinese)(?:/|$)|한국어|中文|english|한국|language',re.I)
ASSET=re.compile(r'\.pdf(?:$|\?)',re.I)
BAD=re.compile(r'/(?:wp-admin|wp-json|login|logout|cart|checkout|calendar|tag|author|feed)(?:/|$)',re.I)
MAX_MAPS=6
MAX_XML_BYTES=2_000_000
MAX_MAP_LINKS=60
MAX_SEARCHES=2

def host(url):
    return (urlsplit(url).hostname or '').lower().removeprefix('www.')

def safe_link(base, href):
    if not href:return None
    try:
        u=urljoin(base,href).split('#')[0]
        p=urlsplit(u)
        if p.scheme!='https' or host(u)!=host(base) or p.username or p.password or p.port not in (None,443):
            return None
        if BAD.search(p.path) or re.search(r'(?:^|&)(?:preview|preview_id|preview_nonce)=',p.query):
            return None
        return u
    except ValueError:
        return None

def rank(label):
    label=unquote(label)
    product=bool(PRODUCT.search(label))
    treatment=bool(TREATMENT.search(label))
    price=bool(PRICE.search(label))
    if product and price:return 0
    if product:return 1
    if treatment and price:return 2
    if price:return 3
    if treatment:return 4
    if MENU.search(label) or LANG.search(label):return 6
    return None

def page_links(soup,url):
    links={}
    for node in soup.select('a[href], link[rel="alternate"][hreflang][href], iframe[src], embed[src], object[data]'):
        href=node.get('href') or node.get('src') or node.get('data')
        u=safe_link(url,href)
        if not u or u==url:continue
        label=' '.join([node.get_text(' ',strip=True),node.get('title',''),u])
        score=rank(label)
        if score is None and ASSET.search(u) and rank(url) in (0,1,2,3,4):score=3
        if score is not None:links[u]=min(score,links.get(u,score))
    return sorted(links,key=lambda u:(links[u],len(u),u))

def search_links(soup,url):
    """Use only explicit public GET search forms, never submit booking forms."""
    out=[]
    for form in soup.select('form'):
        if form.get('method','get').lower()!='get':continue
        field=form.select_one('input[type="search"][name], input[name="s"], input[name="q"], input[name="search"], input[name="keyword"]')
        if not field:continue
        if not (field.get('type')=='search' or re.search(r'検索|search|検索フォーム',str(form.get('role',''))+' '+str(form.get('class',''))+' '+str(form.get('id','')),re.I)):
            continue
        action=safe_link(url,form.get('action') or url)
        if not action:continue
        p=urlsplit(action)
        query=urlencode({field['name']:'マンジャロ'})
        target=urlunsplit((p.scheme,p.netloc,p.path,query,''))
        if target not in out:out.append(target)
    return out[:MAX_SEARCHES]

def small_get(session,url):
    with session.get(url,timeout=(4,8),stream=True,allow_redirects=False) as response:
        if response.status_code!=200:return b''
        out=bytearray()
        for chunk in response.iter_content(65536):
            out.extend(chunk)
            if len(out)>MAX_XML_BYTES:return b''
        return bytes(out)

def sitemap_links(session,url):
    """Find relevant paths through robots and nested XML maps; do not crawl every URL."""
    p=urlsplit(url)
    home=urlunsplit((p.scheme,p.netloc,'/','',''))
    maps=[]
    try:
        robots=small_get(session,urljoin(home,'robots.txt')).decode('utf-8','replace')
        maps=[safe_link(home,m.group(1).strip()) for m in re.finditer(r'(?im)^\s*sitemap:\s*(\S+)',robots)]
    except (requests.RequestException,ValueError):pass
    todo=deque(dict.fromkeys([u for u in maps if u]+[urljoin(home,'sitemap.xml'),urljoin(home,'wp-sitemap.xml')]))
    seen=set()
    found={}
    while todo and len(seen)<MAX_MAPS:
        m=todo.popleft()
        if m in seen:continue
        seen.add(m)
        try:
            data=small_get(session,m)
            if not data or b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():continue
            root=ET.fromstring(data)
        except (requests.RequestException,ValueError,ET.ParseError):continue
        entries=[]
        for child in root:
            loc=next((x.text for x in child if x.tag.rsplit('}',1)[-1]=='loc'),None)
            u=safe_link(home,loc)
            if u:entries.append(u)
        if root.tag.rsplit('}',1)[-1]=='sitemapindex':
            todo.extend(sorted(entries,key=lambda u:(rank(u) if rank(u) is not None else 5, 'post' not in u and 'page' not in u,u)))
        elif root.tag.rsplit('}',1)[-1]=='urlset':
            for u in entries:
                score=rank(u)
                if score is not None and score<=4:found[u]=score
    return sorted(found,key=lambda u:(found[u],len(u),u))[:MAX_MAP_LINKS]
