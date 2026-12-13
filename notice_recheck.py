"""Recheck official article bodies separately from tariff extraction."""
import json
import requests
from collections import Counter
from clinic_notices import add
from official_navigation import safe_link
from prescription import DRUG, FOREIGN, classify, article_facts, project, source_ok
from tracker_scan import ROOT,CATALOG,now,save,fetch_page,official_host,UA


def targets(row):
    base=row.get('website_collection',{}).get('url','')
    for n in row.get('notices',[]):
        url=n.get('url','')
        text=n.get('text','')
        if (n.get('link_type')=='article' and DRUG.search(text) and
                (classify(text) or (FOREIGN.search(text) and '診療' in text)) and
                '¥' not in text and '￥' not in text and
                source_ok(row,url) and safe_link(base,url)==url):
            yield url


def main():
    cat=json.loads(CATALOG.read_text())
    at=now()
    cache={}
    failed=[]
    counts=Counter()
    with requests.Session() as session:
        session.headers.update({'User-Agent':UA})
        for row in cat['clinics']:
            for url in set(targets(row)):
                if url not in cache:
                    try:
                        try:
                            final,_,doc=fetch_page(session,url,official_host(url))
                        except (requests.Timeout, requests.ConnectionError):
                            final,_,doc=fetch_page(session,url,official_host(url))
                        cache[url]=list(article_facts(doc,final,at))
                    except (requests.RequestException,ValueError) as exc:
                        failed.append(dict(url=url,error=type(exc).__name__))
                        cache[url]=[]
                for fact in cache[url]:
                    add(row,fact)
            project(row,at)
            if row.get('prescription_notice'):
                counts[row['prescribing_state']]+=1
    report=dict(phase='prescription_notices',ran_at=at,checked=len(cache),failed=failed,states=counts)
    print(report)
    save(CATALOG,cat)
    save(ROOT/'phase3_price_audit.json',report)
