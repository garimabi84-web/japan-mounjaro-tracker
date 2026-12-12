"""Preserve link labels and revisit lower-priority pages across capped scans."""
import re
from official_navigation import ASSET, LANG, rank, safe_link

def priority(label):
    score=rank(label)
    if score==6 and (LANG.search(label) or re.search(r'診療案内|重要なお知らせ|診療内容|treatment|menu',label,re.I)):
        return 5
    return score

def link_scores(soup,url):
    links={}
    for node in soup.select('a[href], link[rel="alternate"][hreflang][href], iframe[src], embed[src], object[data]'):
        href=node.get('href') or node.get('src') or node.get('data')
        u=safe_link(url,href)
        if not u or u==url:continue
        label=' '.join([node.get_text(' ',strip=True),node.get('title',''),
                        node.get('aria-label',''),*(img.get('alt','') for img in node.select('img[alt]')),u])
        score=priority(label)
        if score is None and ASSET.search(u) and rank(url) in (0,1,2,3,4):score=3
        if score is not None:links[u]=min(score,links.get(u,score))
    return links

def order_key(url,score,previous):
    # Preserve high-value links. Rotate lower-priority pages when the prior visit hit its cap.
    return (score,score>1 and url in previous,len(url),url)
