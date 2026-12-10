#!/usr/bin/env python3
"""Discover publicly advertised Japanese Mounjaro clinics, emphasizing Korean travelers.

Sources: three independent discovery channels: indexed clinic official
websites, indexed public SNS, and clinic directories (name-only leads).
Public Yahoo Japan X, Japanese/Korean web and news RSS are supplemental.
Neither private posts nor platform APIs are accessed. Candidates remain
unverified until their clinic identity and official price source are confirmed.
Prescription eligibility is never inferred from advertisements.
"""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import html
import json
import re
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / "catalog.json"
OUTPUT = ROOT / "discoveries.json"
DOSES = ["2.5", "5", "7.5", "10", "12.5", "15"]
UA = "Mozilla/5.0 (compatible; JapanMounjaroPublicPriceResearch/2.0)"
TERM = re.compile(r"マンジャロ|マウンジャロ|Mounjaro|마운자로|チルゼパチド", re.I)
SOCIAL_HOSTS = ("x.com", "twitter.com", "instagram.com", "facebook.com", "threads.net")
EVENT_TERMS = ("キャンペーン", "期間限定", "割引", "特価", "クーポン", "イベント", "행사", "할인", "한정", "今だけ")
SUFFIX = r"(?:オンラインクリニック|美容クリニック|クリニック|CLINIC|Clinic|医院|美容皮膚科|皮膚科)"
NAME_RE = re.compile(r"(?<![0-9A-Za-zぁ-んァ-ヴ一-龥])([A-Za-zＡ-Ｚａ-ｚ0-9ぁ-んァ-ヴ一-龥&・ー\-]{2,27}" + SUFFIX + r")")
BAD_PARTS = (
    "のある", "今回", "教えて", "ホームページ", "オンライン診療可能", "こちらの",
    "そういう", "おすすめ", "安全な", "新しい", "いろんな", "たくさん", "東京の",
    "日本の", "地元の", "近くの", "激安な", "値下げ", "価格", "効果",
    "マウンジャロ", "マンジャロ", "ランキング", "ご紹介", "比較", "購入",
    "炎上", "口コミ", "料金", "医師が", "患者が", "臨床", "知りたい",
    "まとめ", "解説", "使い方", "質問", "数字", "最高", "サイト",
)
GENERIC = {"クリニック", "オンラインクリニック", "美容クリニック", "医療ダイエットクリニック",
           "マンジャロクリニック", "安全なクリニック", "日本のクリニック"}
# English/Korean transliterations of already verified providers.
_names = json.loads((ROOT / 'data/discovery_names.json').read_text(encoding='utf-8'))
ALIASES = _names['aliases']
KNOWN_DIRECTORY_SLUGS = _names['directory_slugs']
# Focus on inbound/Korean promotional material, not all Japanese primary-care facilities.
CORE = [
    "韓国人 観光客 マンジャロ クリニック 予約",
    "訪日韓国人 マンジャロ 処方 価格",
    "マウンジャロ 韓国人 旅行者 ホテル 配送 クリニック",
    "マンジャロ 12本 3ヶ月 外国人 処方",
    "マンジャロ 韓国語 予約 クリニック",
    "마운자로 일본 병원 예약 할인 3개월",
    "일본 마운자로 한국인 처방 클리닉 호텔 배송",
    "일본 마운자로 병원 SNS 이벤트 10mg",
    "マンジャロ 10mg 12本 クリニック キャンペーン",
    "マンジャロ 観光客 価格改定 クリニック",
    "일본 마운자로 신규 클리닉 개원",
    "도쿄 마운자로 클리닉 가격",
    "일본 마운자로 병원 신규 예약",
]
X_DAILY = [
    "site:x.com マンジャロ クリニック 価格",
    "site:x.com マンジャロ 価格改定 クリニック",
    "site:x.com 마운자로 일본 가격",
    "site:x.com 마운자로 가격 인상 클리닉",
    "site:x.com マンジャロ 10mg 12本 料金",
    "site:x.com マンジャロ 4本 価格",
]
SOCIAL = [
    "site:x.com マンジャロ 韓国人 クリニック",
    "site:x.com マンジャロ 期間限定 クリニック 価格",
    "site:x.com マンジャロ 外国人 観光客 処方",
    "site:instagram.com マンジャロ クリニック 韓国人",
    "site:instagram.com マンジャロ 3ヶ月 予約",
    "site:instagram.com 마운자로 일본 클리닉 예약",
    "site:facebook.com マンジャロ 韓国人 クリニック",
    "site:facebook.com 마운자로 일본 병원 할인",
    "site:threads.net マンジャロ クリニック 価格",
]
REGIONS = [
    "福岡", "大阪", "東京", "対馬", "名古屋", "鳥取", "広島", "札幌",
    "京都", "神戸", "那覇", "長崎", "横浜", "金沢", "米子", "高松",
]
REGIONS = list(dict.fromkeys(json.loads((ROOT/'data/prefectures.json').read_text()) + REGIONS))
# Explicit official-website discovery: source results are *leads* until a
# clinic's own page is fetched and its identity/price are independently checked.
# Unrelated comparison sites/news articles cannot become "official" leads.
NON_OFFICIAL_DOMAINS = (
    "sushijaro.app", "mounjarojp.com", "kireireport.com",
    "beauty.hotpepper.jp", "yahoo.co.jp", "yahoo.com", "google.com",
    "google.co.jp", "news.google.com", "instagram.com", "facebook.com",
    "threads.net", "x.com", "twitter.com", "note.com", "reddit.com",
    "youtube.com", "tiktok.com", "ameblo.jp", "hatena.ne.jp",
    "prtimes.jp", "atpress.ne.jp", "value-press.com", "livedoor.jp",
    "note.jp", "sushijaro.jp", "jihi-shohou.com", "seikeitimes.com",
    "manjaro-info.jp", "mounjaro-map.jobby-time.com",
    "kusurigo.vercel.app", "best.e-health.care", "iryodiet-navi.com",
    "bing.com", "bing.cn", "msn.com", "duckduckgo.com", "search.yahoo.co.jp",
)
OFFICIAL_CORE = [
    "マンジャロ 10mg 料金 4本 クリニック",
    "マンジャロ 12本 3ヶ月 料金 クリニック",
    "マンジャロ 自由診療 料金表 クリニック",
    "マンジャロ 2.5mg 5mg 7.5mg 10mg 料金表",
    "マンジャロ 外国人 処方 料金 クリニック",
    "マンジャロ 韓国語 予約 料金 医院",
    "マンジャロ 10mg 価格 月額 医療ダイエット",
    "일본 마운자로 클리닉 가격 공식 홈페이지",
    "도쿄 마운자로 클리닉 가격",
]
OFFICIAL_REGION_PATTERNS = [
    "マンジャロ 料金表 {region} クリニック",
    "マンジャロ 10mg 価格 {region} 医院",
]

def hostname(url):
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""

def potential_official_site(url):
    try:
        parsed = urllib.parse.urlsplit(url)
        host = hostname(url)
        if parsed.scheme != "https" or not host or "." not in host:
            return False
        return not any(host == h or host.endswith("." + h) for h in NON_OFFICIAL_DOMAINS)
    except ValueError:
        return False

def official_queries(full=False):
    # All core price searches daily; rotate prefectures on regular scans.
    day = dt.date.today().toordinal()
    regions = REGIONS if full else [REGIONS[(day * 3 + i) % len(REGIONS)] for i in range(3)]
    return OFFICIAL_CORE + [
        OFFICIAL_REGION_PATTERNS[i % len(OFFICIAL_REGION_PATTERNS)].format(region=region)
        for i, region in enumerate(regions)
    ]

def official_entry(url, title, desc, query):
    if not potential_official_site(url):
        return None
    result = entry(url, title, desc, "official_site_search", query)
    if not result:
        return None
    # Search snippets can still be misleading. This URL is a HINT only;
    # enrich_official.py fetches the actual page before any price is approved.
    result["channel"] = "official"
    result["official_url_hint"] = url
    return result

NEWS = [
    "マンジャロ 韓国人 クリニック 値段 予約",
    "マンジャロ 訪日外国人 クリニック 新規 価格",
    "マンジャロ クリニック 韓国語 ホテル 配送",
]
YAHOO = [
    "マンジャロ 韓国人 クリニック",
    "マンジャロ 外国人 予約",
    "マンジャロ 期間限定 クリニック",
    "マンジャロ 10mg 3ヶ月 価格",
    "マンジャロ 福岡 予約",
    "マンジャロ 価格改定 クリニック",
    "マウンジャロ 料金表",
    "마운자로 일본 가격",
    "마운자로 클리닉 가격 인상",
    "マンジャロ 東京 価格",
    "マンジャロ 大阪 料金",
]

def now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec="seconds")

def norm_name(s):
    return re.sub(r"[^a-z0-9가-힣ぁ-んァ-ヴ一-龥]", "", unicodedata.normalize("NFKC", s).lower())

def candidate_names(text):
    """Extract brand-like institution names, never arbitrary text ending in クリニック."""
    txt = html.unescape(BeautifulSoup(text or "", "html.parser").get_text(" ", strip=True))
    out = []
    # Boundaries prevent the preceding promotional sentence becoming part of the name.
    for section in re.split(r"[「」『』【】《》｜|:：/／（）()\n\t ]+", txt):
        for m in NAME_RE.finditer(section):
            name = unicodedata.normalize("NFKC", m.group(1)).strip("-・")
            norm = norm_name(name)
            if len(name) < 5 or len(name) > 32 or norm in {norm_name(x) for x in GENERIC}:
                continue
            if any(x in name for x in BAD_PARTS):
                continue
            if name.startswith(("の", "が", "で", "と", "は", "を", "に", "も", "お", "その")):
                continue
            # Reject snippets where a long common sentence precedes the word clinic.
            if re.search(r"[。！？、，]", name) or re.search(r"\d{3,}", name):
                continue
            if name not in out:
                out.append(name)
    # Korean branding and multiword Latin branding are not Japanese tokens.
    # Restrict each match to a small brand phrase ending in an institution suffix.
    for section in re.split(r"[「」『』【】《》｜|:：/／（）()\n\t,·]+", txt):
        for pattern in (
            r"(?<![가-힣])((?:[가-힣A-Za-z0-9-]{2,20}\s+){0,3}[가-힣A-Za-z0-9-]{2,20}\s*(?:클리닉|의원|병원))",
            r"(?<![A-Za-z])((?:[A-Za-z][A-Za-z0-9-]{1,19}\s+){1,3}CLINIC)\b",
        ):
            for m in re.finditer(pattern, section, re.I):
                name = unicodedata.normalize("NFKC", m.group(1)).strip()
                if any(w in name.lower() for w in ("마운자로", "일본 병원", "추천", "가격", "할인", "예약", "신규", "mounjaro", "best clinic", "nearby clinic", "price")):
                    continue
                if len(norm_name(name)) >= 5 and name not in out:
                    out.append(name)
    return out[:4]

def event_hints(txt):
    if not any(t in txt for t in EVENT_TERMS):
        return None
    dates = re.findall(r"(?:20\d{2}[-/])?\d{1,2}[-/]\d{1,2}", txt)
    return {"kind": "event_post", "dates_mentioned": dates[:5],
            "snippet": txt[:300], "price_verified": False,
            "note": "행사 언급만 감지. 적용 기간과 12펜 가격은 공식 검증 전"}

def entry(url, title, desc, origin, query):
    txt = BeautifulSoup(html.unescape((title or "") + " " + (desc or "")), "html.parser").get_text(" ", strip=True)
    if not TERM.search(txt):
        return None
    # Prefer the headline, then the short description, but never concatenate them
    # for entity extraction; concatenation is a major cause of false clinic names.
    found = list(dict.fromkeys(candidate_names(title) + candidate_names(desc)))
    domain = (urllib.parse.urlsplit(url).hostname or "").lower()
    social = any(domain == h or domain.endswith("." + h) for h in SOCIAL_HOSTS)
    # Keep a public SNS price post as evidence even if the search snippet
    # cannot establish a clinic name. Do not create a clinic from this alone.
    if not found:
        # Avoid storing generic price-comparison articles or unrelated posts:
        # an unnamed SNS evidence hit must explicitly mention a dosage,
        # four/twelve pens, and a numeric yen price in the same snippet.
        has_dose = bool(re.search(r"(?<!\d)(?:2[.]5|5|7[.]5|10|12[.]5|15)\s*mg", txt, re.I))
        has_pack = bool(re.search(r"(?:4|12)\s*(?:本|펜|개|キット)|(?:1|3)\s*(?:ヶ月|か月|개월)", txt))
        has_yen = bool(re.search(r"(?:[¥￥]\s*[\d,]{4,8}|[\d,]{4,8}\s*(?:円|엔))", txt))
        if not (social and has_dose and has_pack and has_yen):
            return None
    return {"url": url, "title": (title or "")[:160], "snippet": txt[:900],
            "clinic_names": found, "channel": "sns" if social else "web",
            "source": origin, "query": query, "event": event_hints(txt)}

def official_page_lead(url, page_html, query):
    """Derive a clinic name from a fetched page's own branding metadata.

    Search headlines are often "Mounjaro | Prices" without the clinic name.
    This remains a NAME-only candidate, not verified medicine pricing.
    """
    if not potential_official_site(url):
        return None
    soup=BeautifulSoup(page_html, "html.parser")
    footer = " ".join(n.get_text(" ", strip=True) for n in soup.select("footer"))
    for node in soup(["script","style","footer","nav"]):
        node.decompose()
    text=soup.get_text(" ",strip=True)
    if not TERM.search(text):
        return None
    site=soup.select_one('meta[property="og:site_name"]')
    site_name=site.get("content","") if site else ""
    title=soup.title.get_text(" ",strip=True) if soup.title else ""
    top_header=soup.select_one("header")
    header=top_header.get_text(" ",strip=True)[:350] if top_header else ""
    # Only the clinic's *own* branding metadata/header can establish an
    # institution name. An article title can mention a different clinic and
    # must not be treated as the site owner.
    brand=list(dict.fromkeys(candidate_names(site_name)+candidate_names(header)))[:1]
    # A title on its own may name another clinic. Require the same brand
    # in the site's footer when header metadata is missing.
    if not brand:
        repeated = [n for n in candidate_names(title) if norm_name(n) in norm_name(footer)]
        brand = sorted(repeated, key=lambda n: (not n.isascii(), -len(n)))[:1]
    if not brand:
        return None
    return {"url": url, "title": title[:160], "snippet": "Official-site page branding: "+brand[0],
            "clinic_names": brand[:2], "channel": "official",
            "source": "official_site_search", "official_url_hint": url,
            "query": query, "event": None}

def probe_official_site(session, url, query):
    if not potential_official_site(url):
        return None
    try:
        response=session.get(url, timeout=(4, 9), headers={"Accept": "text/html"})
        response.raise_for_status()
        if "html" not in response.headers.get("Content-Type","").lower() and not response.text.lstrip().startswith("<"):
            return None
        return official_page_lead(response.url, response.text[:950000], query)
    except (requests.RequestException, ValueError, UnicodeError):
        return None

def fetch_rss(session, query, provider):
    if provider == "bing":
        url = "https://www.bing.com/search?" + urllib.parse.urlencode({"q": query, "format": "rss", "count": 25})
    else:
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": query, "hl": "ja", "gl": "JP", "ceid": "JP:ja"})
    response = session.get(url, timeout=(6, 16), headers={"Accept": "application/rss+xml,text/xml"})
    response.raise_for_status()
    if "<rss" not in response.text[:600] and "<feed" not in response.text[:600]:
        raise ValueError("Search did not return public RSS")
    root = ET.fromstring(response.content)
    for node in root.findall(".//item")[:25]:
        title = node.findtext("title", "")
        url = node.findtext("link", "")
        desc = node.findtext("description", "")
        if url:
            yield title, url, desc

def fetch_bing_html(session, query):
    """Alternative public index view, used when Bing RSS has zero items."""
    url = "https://www.bing.com/search?" + urllib.parse.urlencode({"q": query, "count": 20})
    res = session.get(url, timeout=(6, 16))
    res.raise_for_status()
    soup = BeautifulSoup(res.text, "html.parser")
    for item in soup.select("li.b_algo")[:20]:
        a = item.select_one("h2 a[href]")
        if not a:
            continue
        desc = item.select_one(".b_caption p")
        yield a.get_text(" ", strip=True), a.get("href", ""), desc.get_text(" ", strip=True) if desc else ""

def fetch_yahoo_web(session, query):
    """Independent public Japanese web-search fallback for clinic site leads.

    Yahoo HTML structure may change; failures are logged and do not stop the
    original Bing or directory collectors. No user account/API is required.
    """
    url = "https://search.yahoo.co.jp/search?" + urllib.parse.urlencode({"p": query, "ei": "UTF-8"})
    response=session.get(url,timeout=(5,13))
    response.raise_for_status()
    soup=BeautifulSoup(response.text,"html.parser")
    seen=set()
    for a in soup.select("a[href]"):
        target=urllib.parse.urljoin(url,a.get("href",""))
        if not potential_official_site(target) or target in seen:
            continue
        title=a.get_text(" ",strip=True)[:200]
        context=a.parent.parent if a.parent and a.parent.parent else a.parent
        desc=context.get_text(" ",strip=True)[:350] if context else title
        if not TERM.search(title+" "+desc):
            continue
        seen.add(target)
        yield title,target,desc
        if len(seen)>=20:
            return

def fetch_yahoo(session, query, require_term=True, include_media=False):
    url = "https://search.yahoo.co.jp/realtime/search?" + urllib.parse.urlencode({"p": query, "ei": "UTF-8"})
    resp = session.get(url, timeout=(6, 16))
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    seen = set()
    # The public results now include same-post structured attachments even
    # when the rendered result card contains no direct image URL.
    data=soup.select_one('script#__NEXT_DATA__')
    if data:
        state=json.loads(data.get_text()).get('props',{}).get('pageProps',{}).get('pageData',{})
        err=state.get('searchError',{}).get('errorType')
        if err and err!='zeromatch':
            raise ValueError('Yahoo realtime search: '+str(err))
        if 'timeline' in state:
            from x_image_ocr import status_id, valid_media
            for post in state['timeline'].get('entry',[]):
                href=post.get('url','')
                sid=status_id(href)
                author=post.get('screenName','').lower()
                if not sid or sid!=str(post.get('id')) or urllib.parse.urlsplit(href).path.split('/')[1].lower()!=author:continue
                if post.get('retweetedStatus') or post.get('quotedStatus') or post.get('inReplyTo'):continue
                body=re.sub(r'\t(?:START|END)\t','',post.get('displayTextBody') or post.get('displayText',''))
                if require_term and not TERM.search(body):continue
                link='https://x.com/'+author+'/status/'+sid
                media=[m['item']['mediaUrl'] for m in post.get('media',[]) if m.get('type')=='image' and valid_media(m.get('item',{}).get('mediaUrl',''))]
                result=(post.get('name',author),link,body)
                yield (*result,media) if include_media else result
            return
    for link in soup.select('a[href]'):
        href = urllib.parse.urljoin(url, link.get("href", ""))
        if "x.com/" not in href and "twitter.com/" not in href:
            continue
        label = link.get_text(" ", strip=True)
        block = link.find_parent("article") or link.find_parent("li") or link.parent
        text = block.get_text(" ", strip=True)[:650] if block else label
        if (require_term and not TERM.search(text)) or href in seen:
            continue
        seen.add(href)
        if include_media:
            from x_image_ocr import media_from_block
            yield label or "X public post", href, text, media_from_block(block,href)
        else:
            yield label or "X public post", href, text
        if len(seen) >= 60:
            return

def x_post_url(url):
    """Canonical public status permalink, not a profile or search page."""
    try:
        p=urllib.parse.urlsplit(url)
        if p.scheme!='https' or p.hostname not in ('x.com','www.x.com','twitter.com','www.twitter.com','mobile.twitter.com'):
            return ''
        m=re.fullmatch(r'/([A-Za-z0-9_]+)/status/(\d+)(?:/photo/\d+)?/?',p.path)
        return 'https://x.com/'+m[1].lower()+'/status/'+m[2] if m else ''
    except (ValueError,TypeError):
        return ''

def x_discovery_queries(full=False):
    # General product/price/notice searches as well as rotating prefectures.
    day=dt.date.today().toordinal()
    regions=REGIONS if full else [REGIONS[(day*4+i)%len(REGIONS)] for i in range(4)]
    return list(dict.fromkeys(YAHOO+[
        'マンジャロ 価格','マンジャロ 料金','マンジャロ 在庫','マンジャロ 処方',
        'マンジャロ 価格表','マンジャロ 予約','マンジャロ 韓国人',
        'マウンジャロ 価格','Mounjaro Japan clinic','마운자로 일본',
        '마운자로 일본 예약','마운자로 일본 가격표',
        *[f'マンジャロ {dose}mg 価格' for dose in DOSES],
        *[f'マンジャロ {region} クリニック' for region in regions]]))

def planned_queries(full=False):
    # Daily: the highest-yield Korean/traveler searches plus rotating SNS and cities.
    day = dt.date.today().toordinal()
    social = SOCIAL if full else [SOCIAL[(day * 4 + i) % len(SOCIAL)] for i in range(4)]
    region = REGIONS if full else [REGIONS[(day * 4 + i) % len(REGIONS)] for i in range(4)]
    return list(dict.fromkeys(CORE + X_DAILY + social + [f"マンジャロ 韓国人 旅行者 クリニック {x} 予約" for x in region]))

def directory_entries(source, base_url, limit=500):
    """Find names/links only in publicly accessible directories.

    These are discovery leads, not price confirmations or endorsements.
    Do not copy directory prices, eligibility labels, reviews or ratings.
    """
    soup = BeautifulSoup(source, "html.parser")
    found, seen = [], set()
    for a in soup.select("a[href]"):
        url = urllib.parse.urljoin(base_url, a.get("href", ""))
        path = urllib.parse.urlsplit(url).path
        if not re.search(r"/(?:ja/|en/)?clinic/[^/#?]+", path, re.I):
            continue
        if hostname(url) != hostname(base_url):
            continue
        # Locale and dose-query links identify the same directory record.
        key = path.rstrip("/").split("/")[-1]
        if key in seen:
            continue
        url = urllib.parse.urlunsplit(("https", urllib.parse.urlsplit(url).netloc, path, "", ""))
        label = a.get_text(" ", strip=True)
        if len(label) < 4:
            parent = a.parent
            label = parent.get_text(" ", strip=True)[:110] if parent else ""
        label = re.split(r"[（(（]|(?:¥|￥|円|엔|詳細|총액|가격|入れる)", label)[0].strip()
        label = re.sub(r"\s+", " ", label).strip("- |")
        label = re.sub(r"^\d{1,3}\s+", "", label)
        label = re.sub(r"\s*(?:チャットボット|予約ページ|公式サイト)$", "", label).strip()
        # Cards often wrap the institution name together with price, region,
        # eligibility and other badges. Strip only recognized card metadata.
        label = re.split(r"\s+(?:東京|大阪|福岡|北海道|神奈川|京都|愛知|兵庫|沖縄|来院|オンライン|韓国語|公式|旅行者|도쿄|오사카|후쿠오카|방문|온라인|한국어|공식|총액|✓|\+[\d]+)(?=\s|$|・)", label, maxsplit=1)[0].strip()
        if not 4 <= len(label) <= 80:
            continue
        # Directory location is precise: /clinic/slug. A readable clinic
        # brand is still required; never infer a name from the slug alone.
        if not re.search(r"(?:クリニック|CLINIC|Clinic|クリ$|美容外科|医院|병원|클리닉)", label):
            continue
        if any(part in label for part in BAD_PARTS):
            continue
        if re.search(r"(?:ランキング|比較|料金|値段|代わり|おすすめ)", label):
            continue
        seen.add(key)
        found.append({"url": url, "title": label[:120], "snippet": "Mounjaro clinic listing (name lead only)",
                      "clinic_names": [label], "channel": "web", "source": "public_directory_lead",
                      "query": "foreign-traveler clinic directory", "event": None})
        if len(found) >= limit:
            break
    return found

def comparison_link_entries(source, base_url, limit=30):
    """Extract institution NAME leads from a public comparison page.

    Only linked clinic labels are retained. Never import the comparison site's
    price, claim of official status, tourist policy or promotional discount.
    """
    soup = BeautifulSoup(source, "html.parser")
    for tag in soup(["script", "style", "footer", "nav"]):
        tag.decompose()
    out, seen_names = [], set()
    for a in soup.select("a[href]"):
        names = candidate_names(a.get_text(" ", strip=True))
        if not names:
            continue
        target = urllib.parse.urljoin(base_url, a.get("href", ""))
        if not target.startswith("https://"):
            continue
        for name in names[:2]:
            norm = norm_name(name)
            if norm in seen_names:
                continue
            seen_names.add(norm)
            out.append({"url": target, "title": name,
                        "snippet": "Comparison directory clinic name lead only; no price copied.",
                        "clinic_names": [name], "channel": "web",
                        "source": "public_directory_lead", "query": base_url, "event": None,
                         "official_url_hint": target if potential_official_site(target) else ""})
            if len(out) >= limit:
                return out
    return out

def fetch_directory_leads(session):
    # Independently published comparisons are a SECONDARY way to find names;
    # their prices and purported eligibility are not imported.
    roots = (
        ("https://sushijaro.app/ja/", "sushijaro"),
        ("https://sushijaro.app/ja/answers/clinics-by-city", "sushijaro"),
        ("https://sushijaro.app/ja/city/online", "sushijaro"),
        ("https://sushijaro.app/ja/?f=korean", "sushijaro"),
        ("https://sushijaro.app/ja/city/fukuoka", "sushijaro"),
        ("https://sushijaro.app/ja/city/tokyo", "sushijaro"),
        ("https://sushijaro.app/ja/city/osaka", "sushijaro"),
        ("https://sushijaro.app/", "sushijaro"),
        ("https://sushijaro.app/city/tokyo", "sushijaro"),
        ("https://manjaro-info.jp/clinic-search/", "comparison"),
        ("https://mounjaro-map.jobby-time.com/ja/", "comparison"),
        ("https://mounjaro-map.jobby-time.com/ja/online/", "comparison"),
        ("https://mounjaro-map.jobby-time.com/ja/city/tokyo/", "comparison"),
        ("https://kusurigo.vercel.app/mounjaro-ja.html", "comparison"),
    )
    results, states, seen = [], [], set()
    for root, kind in roots:
        try:
            response = session.get(root, timeout=(6, 15))
            response.raise_for_status()
            items = (directory_entries(response.text, root, limit=500) if kind == "sushijaro"
                     else comparison_link_entries(response.text, root))
            states.append({"source": "public_directory_lead", "query": root,
                           "ok": True, "items": len(items)})
            for item in items:
                parsed = urllib.parse.urlsplit(item["url"])
                key = (hostname(item["url"]), parsed.path.rstrip("/").split("/")[-1]) if kind == "sushijaro" else (hostname(item["url"]), norm_name(item["clinic_names"][0]))
                if key not in seen:
                    results.append(item)
                    seen.add(key)
        except Exception as exc:
            states.append({"source": "public_directory_lead", "query": root, "ok": False,
                           "reason": str(exc)[:110]})
    return results, states

def discover(session, limit=210, full=False):
    official_hits, public_hits, status, seen = [], [], [], set()
    # Spread official-site identity checks across search queries rather than
    # exhausting them on the first index page.
    probe_budget=60 if full else 30
    probe_by_query={}
    probed_urls=set()

    def ingest(provider, query, entries, fallback=False, official=False):
        items = list(entries)
        qualified = 0
        nonlocal probe_budget
        for title, url, description in items:
            if not url or url in seen:
                continue
            # Search snippets frequently name other clinics in comparison
            # articles. NEVER promote a title to an official clinic identity.
            # An actual fetched site must self-identify through branding.
            item = None if official else entry(url, title, description, provider, query)
            probe_key = (provider, query)
            if (official and not item and probe_budget > 0
                    and probe_by_query.get(probe_key, 0) < 2
                    and url not in probed_urls and potential_official_site(url)):
                probe_budget -= 1
                probe_by_query[probe_key] = probe_by_query.get(probe_key, 0) + 1
                probed_urls.add(url)
                item = probe_official_site(session, url, query)
            if item:
                (official_hits if official else public_hits).append(item)
                seen.add(url)
                qualified += 1 if item.get('clinic_names') else 0
        # Keep compact public index diagnostics in Action logs to distinguish
        # a true zero-result query from changes in search-result markup.
        if provider == "official_site_search" and items and not qualified and query == OFFICIAL_CORE[0]:
            for sample in items[:3]:
                print("OFFICIAL SEARCH SAMPLE:", repr(sample[0][:135]),
                      repr(sample[1][:145]), repr(sample[2][:110]))
        status.append({"source": provider, "query": query, "ok": True,
                       "items": len(items), "qualified": qualified, "fallback": fallback})
        return qualified

    for query in planned_queries(full):
        try:
            entries = list(fetch_rss(session, query, "bing"))
            if entries:
                qualified = ingest("bing_rss", query, entries)
                if not qualified:
                    ingest("bing_html", query, fetch_bing_html(session, query), fallback=True)
            else:
                ingest("bing_html", query, fetch_bing_html(session, query), fallback=True)
        except Exception as exc:
            status.append({"source": "bing", "query": query, "ok": False, "reason": str(exc)[:100]})
    # Keep official clinic sites independent of SNS results. RSS search can
    # change/fail; use public HTML search as a fallback only when RSS is empty.
    for query in official_queries(full):
        try:
            entries = list(fetch_rss(session, query, "bing"))
            if entries:
                qualified = ingest("official_site_search", query, entries, official=True)
                if not qualified:
                    ingest("official_site_search", query, fetch_bing_html(session, query),
                           fallback=True, official=True)
            else:
                ingest("official_site_search", query, fetch_bing_html(session, query),
                       fallback=True, official=True)
        except Exception as exc:
            status.append({"source": "official_site_search", "query": query, "ok": False,
                           "reason": str(exc)[:100]})
    # Independent public Japanese index to reduce single-engine blind spots.
    for query in (OFFICIAL_CORE[0], OFFICIAL_CORE[2], OFFICIAL_CORE[4], *OFFICIAL_CORE[-3:]):
        try:
            ingest("official_site_search_yahoo", query, fetch_yahoo_web(session, query),
                   fallback=True, official=True)
        except Exception as exc:
            status.append({"source": "official_site_search_yahoo", "query": query,
                           "ok": False, "reason": str(exc)[:100]})
    for query in x_discovery_queries(full):
        try:
            # Preserve same-post images and the display name for later price OCR.
            items=list(fetch_yahoo(session,query,include_media=True))
            qualified=0
            for title,url,body,media in items:
                canonical=x_post_url(url)
                if not canonical:continue
                item=entry(canonical,title,body,'yahoo_x',query)
                if not item:continue
                item['image_urls']=media
                item['post_text']=body[:3000]
                item['publisher_name']=title[:160]
                # Upgrade earlier search-engine evidence for this same URL.
                existing=next((i for i,v in enumerate(public_hits) if x_post_url(v['url'])==canonical),None)
                if existing is not None:
                    previous=public_hits[existing]
                    item['clinic_names']=list(dict.fromkeys(previous.get('clinic_names',[])+item['clinic_names']))
                    public_hits[existing]=item
                else:
                    public_hits.append(item)
                seen.add(canonical)
                qualified+=bool(item['clinic_names'])
            status.append({'source':'yahoo_x','query':query,'ok':True,'items':len(items),'qualified':qualified})
        except Exception as exc:
            status.append({"source": "yahoo_x", "query": query, "ok": False, "reason": str(exc)[:100]})
    for query in NEWS:
        try:
            ingest("google_news", query, fetch_rss(session, query, "google_news"))
        except Exception as exc:
            status.append({"source": "google_news", "query": query, "ok": False, "reason": str(exc)[:100]})
    # Directory listings provide NAMES ONLY, never authoritative prices or
    # foreigner eligibility. Maintain an independent budget for this channel.
    directory_hits, directory_status = fetch_directory_leads(session)
    status.extend(directory_status)
    directory_hits = [x for x in directory_hits if x["url"] not in seen]
    # All parsed directory records are cheap name-only leads. Do not truncate
    # before deduplication against the existing catalog.
    # Give public X posts their own budget; other web/SNS hits must not crowd them out.
    x_hits = [h for h in public_hits if hostname(h["url"]) in ("x.com","twitter.com","mobile.twitter.com")]
    other_hits = [h for h in public_hits if hostname(h["url"]) not in ("x.com","twitter.com","mobile.twitter.com")]
    return (official_hits[:70] + x_hits + other_hits[:60] + directory_hits), status

def mention_publisher(url):
    parsed = urllib.parse.urlsplit(url)
    host = hostname(url)
    if host in ('x.com','twitter.com','mobile.twitter.com'):
        match = re.fullmatch(r'/([A-Za-z0-9_]+)/status/\d+/?', parsed.path)
        return 'x:'+match[1].lower() if match else ''
    if host in ('instagram.com','facebook.com','threads.net'):
        # A network or shared post route alone cannot identify independent authors.
        return ''
    return host

def merge_into_catalog(cat, rawhits, archive):
    ids = {x["id"] for x in cat["clinics"]}
    seen = {norm_name(x["name"]) for x in cat["clinics"]}
    # Domain identity prevents re-adding known clinics on every daily
    # official search, while a same-name clinic on a DIFFERENT official
    # domain remains a separately reviewable candidate.
    known_official_hosts = {
        hostname(x.get("url", "")) for x in cat["clinics"]
        if x.get("status") != "candidate" and x.get("url", "").startswith("https://")
    }
    known_official_hosts.update(
        x.get("official_domain", "").lower().removeprefix("www.")
        for x in cat["clinics"] if x.get("status") != "candidate" and x.get("official_domain")
    )
    seen_official_pairs = {
        (hostname(x.get("official_url_hint", "")), norm_name(x["name"]))
        for x in cat["clinics"] if x.get("official_url_hint")
    }
    seen_directory_slugs = set()
    for existing in cat["clinics"]:
        existing_path = urllib.parse.urlsplit(existing.get("url", "")).path
        existing_match = re.search(r"/(?:ja/|en/)?clinic/([^/]+)", existing_path)
        if existing_match:
            seen_directory_slugs.add(existing_match.group(1))
    known_aliases = {norm_name(name): ident for name, ident in ALIASES.items()}
    for row in cat['clinics']:
        u = row.get('official_url_hint') or row.get('url','')
        if hostname(u) in known_official_hosts:
            seen_official_pairs.add((hostname(u),norm_name(row['name'])))
    fresh = []
    stamp = now()
    # Keep every mention even when it cannot establish that an institution exists.
    for hit in rawhits:
        key = hashlib.sha1(hit["url"].encode()).hexdigest()[:20]
        prior = archive.get(key, {})
        archive[key] = {**prior, **hit, "first_seen": prior.get("first_seen", stamp), "last_seen": stamp,
                        "clinic_names": list(dict.fromkeys(prior.get("clinic_names", [])+hit["clinic_names"]))}
    publishers = {}
    for hit in archive.values():
        publisher = mention_publisher(hit["url"])
        if publisher:
            for name in hit.get("clinic_names", []):
                publishers.setdefault(norm_name(name), set()).add(publisher)
    for row in cat['clinics']:
        if (row.get('discovery')=='auto' and row.get('status')=='candidate' and
                hostname(row.get('url','')) in SOCIAL_HOSTS and not row.get('official_url_hint')
                and not row.get('identity_verified') and not row.get('mhlw_identity_matched')):
            row['candidate_quality']=('name_unverified' if len(publishers.get(norm_name(row['name']),()))>=2
                                      else 'uncorroborated_social_name')
    # Replay existing X evidence once or on every run (idempotent) so formerly
    # suppressed single-source candidates are recovered even without new posts.
    candidates=rawhits+[h for h in archive.values() if x_post_url(h.get('url',''))]
    for hit in candidates:
        x_source=x_post_url(hit.get('url',''))
        official = hit.get("channel") == "official" and hit.get("source") == "official_site_search"
        official_domain = hostname(hit.get("official_url_hint") or hit.get("url", "")) if official else ""
        if official and (not official_domain or all((official_domain,norm_name(n)) in seen_official_pairs for n in hit['clinic_names'])):
            # This provider's clinic website has already been verified.
            continue
        path=urllib.parse.urlsplit(hit.get("url","")).path
        match=re.search(r"/(?:ja/|en/)?clinic/([^/]+)",path)
        directory_slug=match.group(1) if match and hostname(hit.get("url",""))=="sushijaro.app" else None
        known_id=KNOWN_DIRECTORY_SLUGS.get(directory_slug) if directory_slug else None
        # Directory listing for a clinic already in the official data is NOT new.
        skip_known_dir = bool(known_id and known_id in ids)
        if directory_slug and (skip_known_dir or directory_slug in seen_directory_slugs):
            # Same provider already catalogued (or on another directory page).
            continue
        for name in hit["clinic_names"]:
            if skip_known_dir:
                continue
            norm = norm_name(name)
            # An exact name is not a unique identifier. Two independent
            # providers can share the same branded name (Tokyo and Fukuoka
            # Mirai are one confirmed case). For directory hits, a different
            # stable clinic slug may represent a different provider and is
            # retained as a *candidate* until official URL/address validation.
            # SNS hits without a stable entity URL remain conservative.
            if hit.get('channel')=='sns' and not x_source and len(publishers.get(norm,()))<2:
                continue
            name_collision = norm in seen
            if official:
                # Do not clone an existing institution merely because an
                # indexed article on another domain cites the same name.
                if name_collision or known_aliases.get(norm) in ids or (official_domain, norm) in seen_official_pairs:
                    continue
            elif not directory_slug and (name_collision or known_aliases.get(norm) in ids):
                continue
            if len(norm) < 5 or any(p in name for p in BAD_PARTS):
                continue
            identity_key = ("official:" + official_domain + ":" + norm) if official else (directory_slug or norm)
            ident = "found-" + hashlib.sha1(identity_key.encode()).hexdigest()[:12]
            if ident in ids:
                continue
            row = {"id": ident, "name": name, "region": "미확인", "city": "미확인",
                   "mode": "미확인", "foreign": "unknown", "online": "unknown", "ship": "unknown",
                   "prices": {k: None for k in DOSES}, "basis": "공식 출처·SNS·비교 사이트에서 발견된 후보 (검증 전)",
                   "url": hit["url"],
                   "official_url_hint": (hit.get("official_url_hint", "") if
                          (official or hit.get("source") == "public_directory_lead") else ""),
                   "notes": "공개 공식 사이트 검색에서 발견된 페이지. 실제 의료기관·기관명·가격 확인 전." if official else "공개 검색에서 발견된 이름으로 실제 의료기관 여부부터 확인해야 합니다.",
                   "fees": "미확인", "status": "candidate", "address": "",
                   "channel": "공식 홈페이지 검색 후보" if official else ("자동 공개 SNS 탐색" if hit["channel"] == "sns" else "비교 사이트·웹 검색 후보"),
                   "updated": stamp[:10], "discovery": "auto", "price_verified": False,
                   "candidate_quality": "same_name_needs_identity_verification" if name_collision else "name_unverified",
                   "identity_conflict": bool(name_collision), "directory_slug": directory_slug or "",
                   "events": [],
                   "booking_method": "예약 방법 미확인", "booking_url": "",
                   "booking_type": "none", "booking_notes": "공식 예약 경로 확인 전",
                   "booking_checked": "", "first_seen": stamp[:10]}
            if x_source:
                row['x_discovered']=True
                row['x_discovery_sources']=[x_source]
                row['url']=x_source
                row['candidate_quality']='uncorroborated_social_name' if len(publishers.get(norm,()))<2 else 'name_unverified'
            cat["clinics"].append(row)
            ids.add(ident)
            seen.add(norm)
            if directory_slug:
                seen_directory_slugs.add(directory_slug)
            if official:
                seen_official_pairs.add((official_domain, norm))
            fresh.append({"id": ident, "name": name, "source_url": hit["url"],
                          "source": hit["source"], "channel": hit["channel"]})
    return fresh, archive

def self_test():
    positive = entry("https://x.com/example/status/123",
        "公式 ミライメディカルクリニック マンジャロ 韓国人予約",
        "12本のマンジャロ予約 キャンペーン", "test", "韓国人 マンジャロ")
    assert positive and positive["clinic_names"] == ["ミライメディカルクリニック"], positive
    for t in ["東京のあるクリニック マンジャロ", "今回教えてもらったクリニック マンジャロ",
              "安全なクリニック マンジャロ", "マンジャロ料金比較オンラインクリニック"]:
        assert not entry("https://x.com/example/status/4", t, "", "test", "test"), t
    html_fixture = '<a href="/ja/clinic/ubclinic-online">1 UBクリニック チャットボット</a><a href="/ja/clinic/x">安全なクリニック</a>'
    fixture = directory_entries(html_fixture, "https://sushijaro.app/")
    assert len(fixture) == 1 and fixture[0]["clinic_names"] == ["UBクリニック"], fixture
    compare_fixture='<a href="https://sample-clinic.jp/mounjaro/">新星クリニック</a><a href="/info">マンジャロ料金比較クリニック</a>'
    compare_items=comparison_link_entries(compare_fixture,"https://manjaro-info.jp/clinic-search/")
    assert len(compare_items)==1 and compare_items[0]["clinic_names"]==["新星クリニック"],compare_items
    assert compare_items[0]["official_url_hint"] == "https://sample-clinic.jp/mounjaro/"
    cat = {"clinics": []}
    found, archive = merge_into_catalog(cat, [positive], {})
    assert len(found)==1 and len(archive)==1
    assert cat['clinics'][0]['x_discovered'] and cat['clinics'][0]['status']=='candidate'
    assert cat['clinics'][0]['candidate_quality']=='uncorroborated_social_name'
    repeated=dict(positive,url="https://x.com/example/status/124")
    assert not merge_into_catalog(cat,[repeated],archive)[0]
    corroborated=dict(positive,url="https://x.com/second_source/status/125")
    found, _ = merge_into_catalog(cat, [corroborated], archive)
    assert not found and len(cat['clinics'])==1
    recovered,_=merge_into_catalog({'clinics':[]},[],archive)
    assert len(recovered)==1
    unnamed = entry("https://x.com/example/status/price", "マンジャロ 10mg 12本 90,000円", "", "test", "test")
    assert unnamed and unnamed["channel"] == "sns" and unnamed["clinic_names"] == []
    assert all(v is None for v in cat["clinics"][0]["prices"].values())
    directory_hit = {"url": "https://sushijaro.app/ja/clinic/new-clinic",
        "clinic_names": ["テスト医療クリニック"], "channel":"web",
        "source":"public_directory_lead"}
    cat2={"clinics":[]}
    leads, _ = merge_into_catalog(cat2, [directory_hit, directory_hit], {})
    assert len(leads)==1 and len(cat2["clinics"])==1, leads
    # Regression test: an established Fukuoka Mirai must NOT hide Tokyo Mirai,
    # even if the Japanese display names are exactly identical.
    tokyo={"url":"https://sushijaro.app/ja/clinic/mirai-medical",
           "clinic_names":["ミライメディカルクリニック"],
           "channel":"web","source":"public_directory_lead"}
    fukuoka={"id":"mirai-medical","name":"ミライメディカルクリニック",
             "url":"https://miraimedical.com/","status":"active"}
    cat3={"clinics":[fukuoka]}
    tokyo_candidates,_=merge_into_catalog(cat3,[tokyo],{})
    assert len(tokyo_candidates)==1 and tokyo_candidates[0]["name"]=="ミライメディカルクリニック",tokyo_candidates
    assert cat3["clinics"][-1]["identity_conflict"] is True
    # An official URL is a distinct DISCOVERY path and not proof of price or
    # identity. Known official domains should not be cloned as new clinics.
    official_hit=official_entry("https://new-clinic.jp/mounjaro/price",
        "マウンジャロの価格 - 新星クリニック", "マンジャロ 10mg 4本 30,000円", "official test")
    assert official_hit and official_hit["channel"]=="official",official_hit
    assert not official_entry("https://sushijaro.app/ja/clinic/new",
        "新星クリニック マンジャロ", "マンジャロ価格", "official test")
    assert not official_entry("https://www.bing.com/ck/a?redirect=1",
        "新星クリニック マンジャロ", "マンジャロ価格", "official test")
    site_fixture='<html><head><title>マンジャロ価格</title><meta property="og:site_name" content="天神スタークリニック"></head><body>マンジャロ 10mg 価格表</body></html>'
    from_site=official_page_lead("https://tenjin-star.jp/mounjaro/",site_fixture,"test")
    assert from_site and from_site["clinic_names"]==["天神スタークリニック"],from_site
    cat_official={"clinics":[{"id":"known","name":"既存クリニック",
        "status":"active","url":"https://known-clinic.jp/mounjaro/"}]}
    duplicate=official_entry("https://known-clinic.jp/new-price",
        "既存クリニック マンジャロ", "マンジャロ 価格", "test")
    assert merge_into_catalog(cat_official,[duplicate],{})[0]==[]
    same_brand=official_entry("https://separate-clinic.jp/fee",
        "既存クリニック マンジャロ", "マンジャロ料金", "test")
    newofficial,_=merge_into_catalog(cat_official,[same_brand,same_brand],{})
    assert not newofficial and len(cat_official["clinics"])==1,newofficial
    # A same-name result on another domain is untrusted until independently
    # proven a separate institution; conservative catalog dedup must hold.
    # When both are verified separately, the known Tokyo directory record
    # must be suppressed as already registered.
    cat3["clinics"].append({"id":"mirai-medical-tokyo","name":"미라이 메디컬(도쿄)","status":"active"})
    dup,_=merge_into_catalog(cat3,[tokyo],{})
    assert not dup,dup
    # Regression: Korean-language brands, multiword English names,
    # localized directory links, and missing header branding.
    assert "도쿄 스시자로 클리닉" in candidate_names("도쿄 스시자로 클리닉 시나가와")
    assert "TOKYO SUSHIJARO CLINIC" in candidate_names("TOKYO SUSHIJARO CLINIC")
    assert norm_name("도쿄 스시자로 클리닉") == "도쿄스시자로클리닉"
    korean_page = '<title>도쿄 마운자로 처방 | 도쿄 스시자로 클리닉 (TOKYO SUSHIJARO CLINIC)</title><main>마운자로 가격 안내</main><footer>TOKYO SUSHIJARO CLINIC</footer>'
    recovered = official_page_lead("https://tokyo-sushi-clinic.pages.dev/", korean_page, "test")
    assert recovered and recovered["clinic_names"] == ["TOKYO SUSHIJARO CLINIC"], recovered
    localized = '<a href="/clinic/tokyo-sushi-clinic?dose=2.5">도쿄 스시자로 클리닉 도쿄 방문 한국어</a><a href="/ja/clinic/tokyo-sushi-clinic?dose=5">東京スシジャロクリニック</a>'
    leads = directory_entries(localized, "https://sushijaro.app/")
    assert len(leads) == 1 and leads[0]["clinic_names"] == ["도쿄 스시자로 클리닉"], leads
    assert all(q in planned_queries(False) for q in X_DAILY)
    print("discovery self-test passed: real name, false-positive rejection, safe candidates")

def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--full-scan", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    cat = json.loads(CATALOG.read_text(encoding="utf-8"))
    prior = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    archive = {x["key"]: x["hit"] for x in prior.get("archive", []) if "key" in x}
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Accept-Language": "ja,ko;q=0.9,en;q=0.7"})
    hits, sources = discover(session, full=args.full_scan)
    fresh, archive = merge_into_catalog(cat, hits, archive)
    if args.dry_run:
        print(json.dumps({"hits": len(hits), "new_candidates": fresh,
                          "sources": sources}, ensure_ascii=False, indent=2))
        return
    cat["updated"] = now()[:10]
    cat["auto_candidate_quality_version"] = 3
    CATALOG.write_text(json.dumps(cat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    channels = {"official": sum(h["channel"]=="official" for h in hits),
                "sns": sum(h["channel"]=="sns" for h in hits),
                "web": sum(h["channel"]=="web" for h in hits)}
    archive_items = sorted(archive.items(), key=lambda kv: kv[1].get("last_seen",""))
    kept = archive_items
    outcome = {"ran_at": now(), "source_status": sources, "hits_this_run": len(hits),
               "channel_counts": channels,
               "new_candidates": fresh,
               "archive": [{"key": k, "hit": v} for k, v in kept],
               "note": "Three leads: official site index, public SNS/web, comparison directories (name-only). 12-week price and visitor eligibility require official evidence."}
    OUTPUT.write_text(json.dumps(outcome, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("New clinic name leads:", " | ".join(x["name"] for x in fresh[:50]))
    print("Discover v3 official+SNS+directories:", len(hits), "named hits;",
          len([x for x in hits if x.get("channel")=="official"]), "official page leads;",
          len(fresh), "new candidates;",
          sum(s["ok"] for s in sources), "of", len(sources), "queries succeeded")

if __name__ == "__main__":
    run()
