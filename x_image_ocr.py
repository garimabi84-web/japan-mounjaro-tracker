"""Read public X photo attachments only. No account login or private data.
A media URL must be tied to a specific post; OCR results remain labelled."""
import re, json, tempfile, subprocess, unicodedata, datetime as dt
from pathlib import Path
from urllib.parse import urlsplit, urljoin, urlencode
from bs4 import BeautifulSoup
from collect_promotions import detect_offers

def status_id(url):
    u=urlsplit(url)
    if u.hostname not in ('x.com','www.x.com','twitter.com','www.twitter.com','mobile.twitter.com'):return ''
    m=re.fullmatch(r'/[A-Za-z0-9_]+/status/(\d+)(?:/photo/\d+)?/?',u.path)
    return m[1] if m else ''

def valid_media(url):
    try:
        u=urlsplit(url)
        return u.scheme=='https' and ((u.hostname=='pbs.twimg.com' and bool(re.fullmatch(r'/media/[A-Za-z0-9_.-]+',u.path))) or (u.hostname=='rts-pctr.c.yimg.jp' and bool(re.fullmatch(r'/[A-Za-z0-9_=-]{32,}',u.path))))
    except ValueError:return False

def media_from_block(block,post):
    if block is None or not status_id(post):return []
    ids={status_id(urljoin('https://x.com',a.get('href',''))) for a in block.select('a[href]')}-{''}
    if ids!={status_id(post)}:return []
    out=[]
    for img in block.select('img'):
        for attr in ('src','data-src','data-original','data-lazy-src'):
            u=img.get(attr,'')
            if valid_media(u) and u not in out:out.append(u)
        for item in img.get('srcset','').split(','):
            u=item.strip().split(' ')[0]
            if valid_media(u) and u not in out:out.append(u)
    return out[:4]

def embedded_photos(session,post):
    # X's public embedded tweet JSON, if accessible. Verify exact ID and author.
    sid=status_id(post)
    if not sid:return []
    handle=urlsplit(post).path.split('/')[1].lower()
    # Public embed token is derived from the public status ID, not credentials.
    # Use public HTML embed only; do not attempt to bypass restrictions.
    r=session.get('https://platform.twitter.com/embed/Tweet.html?'+urlencode({'id':sid}),timeout=(4,8))
    r.raise_for_status()
    soup=BeautifulSoup(r.content,'html.parser')
    data=soup.select_one('script#__NEXT_DATA__')
    if not data:return []
    d=json.loads(data.get_text())
    out=[]
    def walk(v):
        if isinstance(v,dict):
            user=v.get('user') or {}
            if isinstance(user,dict) and str(v.get('id_str',v.get('id','')))==sid and str(user.get('screen_name','')).lower()==handle:
                photos=v.get('photos') or v.get('mediaDetails') or []
                for p in photos:
                    if p.get('type','photo')!='photo':continue
                    u=p.get('media_url_https') or p.get('url') or ''
                    if valid_media(u) and u not in out:out.append(u)
            for k in v.values():walk(k)
        elif isinstance(v,list):
            for k in v:walk(k)
    walk(d)
    return out[:4]

def ocr_image(session,url):
    if not valid_media(url):raise ValueError('not X public photo')
    with session.get(url,timeout=(4,12),stream=True,allow_redirects=False) as r:
        r.raise_for_status()
        if r.status_code!=200 or not r.headers.get('Content-Type','').startswith('image/'):raise ValueError('not an image')
        data=bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data)>10_000_000:raise ValueError('image exceeds 10 MB')
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'photo'
        path.write_bytes(data)
        texts=[]
        for psm in ('6','11'):
            p=subprocess.run(['tesseract',str(path),'stdout','-l','jpn+kor+eng','--psm',psm],capture_output=True,text=True,timeout=25,check=True)
            texts.append(p.stdout)
    return texts

def table_offers(text):
    """Strict multi-column table: explicit 12/4-pen header + aligned yen cells.
    Only accept a unique 12-pen column or a unique 4-pen column; reject ambiguity."""
    text=unicodedata.normalize('NFKC',text)
    lines=[s.strip() for s in text.splitlines() if s.strip()]
    header=None
    out=[]
    dose_re=re.compile(r'^\s*(2\.5|5(?:\.0)?|7\.5|10(?:\.0)?|12\.5|15(?:\.0)?)\s*mg\b',re.I)
    units=re.compile(r'(?<!\d)(1|2|4|8|12)\s*(?:本|펜|ペン|キット)')
    yen=re.compile(r'(?<!\d)([\d]{1,3}(?:,\d{3})+|\d{4,6})\s*(?:円|엔|¥)?')
    for line in lines:
        m=dose_re.search(line)
        if not m:
            ns=[int(x) for x in units.findall(line)]
            if len(ns)>=2 and len(set(ns))==len(ns) and (12 in ns or 4 in ns):header=ns
            continue
        if not header:continue
        vals=[int(x.replace(',','')) for x in yen.findall(line[m.end():])]
        if len(vals)!=len(header) or any(v<=0 for v in vals):continue
        pens=12 if 12 in header else 4
        raw=vals[header.index(pens)]
        out.append({'dose':str(float(m[1])).removesuffix('.0'),'pens':pens,'price_yen':raw,'equivalent_12':raw*12//pens,'basis':'이미지 표 '+str(pens)+'펜 열'})
    return out

def consensus_offers(texts):
    def extract(s):
        rows=table_offers(s)
        # Text list prices are allowed only on explicit single-dose lines.
        for l in s.splitlines():
            rows+=detect_offers(l)
        return {(p['dose'],p['pens'],p['price_yen']):p for p in rows}
    if len(texts)<2:return []
    a,b=extract(texts[0]),extract(texts[1])
    common=[a[k] for k in a.keys()&b.keys()]
    return [p for p in common if len({v['equivalent_12'] for v in common if v['dose']==p['dose']})==1]

def self_test():
    h='マンジャロ 価格\n1本 4本 8本 12本\n10mg 7,500円 29,000円 56,000円 82,500円\n'
    assert table_offers(h)[0]['equivalent_12']==82500
    assert consensus_offers([h,h])[0]['equivalent_12']==82500
    assert not consensus_offers([h,h.replace('82,500','82,600')])
    assert not table_offers(h.replace('12本',''))
    p='https://x.com/clinic/status/123'
    soup=BeautifulSoup('<article><a href="'+p+'">post</a><img src="https://pbs.twimg.com/media/ABC.jpg"></article>','html.parser')
    assert media_from_block(soup.article,p)==['https://pbs.twimg.com/media/ABC.jpg']
    soup.article.append(BeautifulSoup('<a href="https://x.com/other/status/456">other</a>','html.parser'))
    assert not media_from_block(soup.article,p)
    print('X image attribution and OCR table parser self-test passed')
if __name__=='__main__':self_test()
