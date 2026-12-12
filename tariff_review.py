"""Compare current evidence with the previous published snapshot; never restore old amounts."""
from concurrent.futures import ThreadPoolExecutor
import requests
from official_navigation import safe_link
from price_integrity import DOSES, trusted
from registry_price_scope import scoped_entries


def changes(old,new):
    return {d:('missing' if not new.get(d) else 'increase') for d,v in old.items()
            if d in DOSES and isinstance(v,int) and v>0 and (not new.get(d) or new[d]*4>v*5)}


def previous_tariffs(row,base):
    for snapshot in reversed(row.get('price_history',[])):
        fields=snapshot.get('fields',{})
        links=[]
        for d,e in fields.get('price_evidence',{}).items():
            u=e.get('source_url')
            if (u and safe_link(base,u)==u and e.get('source_type')!='공식 이미지 OCR'
                    and trusted(dict(fields,price_integrity='strict_v2'),d) and u not in links):
                links.append(u)
        if links:return links
    return []


def probe_history(rows,at):
    from tracker_scan import website,fetch_page,official_host,UA
    from website_prices import read_prices
    scopes=scoped_entries(rows,website)
    def inspect(row):
        history=row.get('price_history')
        if not history:return
        old=history[-1].get('fields',{})
        flags=changes(old.get('prices',{}),row.get('prices',{}))
        if not flags:return
        report=dict(id=row['id'],flags=flags,match=False,checks=[])
        base=website(row)
        if not base or row.get('identity_conflict') or scopes.get(row['id'])=='branch':
            return dict(report,status='identity_review')
        urls=[base]+previous_tariffs(row,base)
        for u in dict.fromkeys(urls):
            if safe_link(base,u)!=u:continue
            check=dict(url=u)
            report['checks'].append(check)
            try:
                with requests.Session() as session:
                    session.headers.update({'User-Agent':UA,'Accept-Language':'ja,ko;q=0.8'})
                    try:
                        url,html,_=fetch_page(session,u,official_host(base))
                    except requests.Timeout:
                        url,html,_=fetch_page(session,u,official_host(base))
                p,ev,diag=read_prices(html,url,at,row.get('mode',''),scopes.get(row['id'])=='route')
                check.update(status=diag.get('reason') or 'checked',doses=list(p),conflicts=diag.get('conflicts',[]))
                # Only newly supported, independently corroborated totals can trigger a write.
                if (diag.get('dynamic_status')=='verified' and not check['conflicts'] and not row.get('price_conflicts')
                    and set(flags)<=set(p) and all(e.get('pens')==12 for e in ev.values())
                    and all(not v or (d in p and p[d]<=v) for d,v in row.get('prices',{}).items())):
                    report.update(match=True,url=url,expected=p)
            except (requests.RequestException,ValueError) as exc:
                check.update(status='error',error=str(exc)[:130])
        return report
    with ThreadPoolExecutor(max_workers=5) as pool:
        return [x for x in pool.map(inspect,rows) if x]
