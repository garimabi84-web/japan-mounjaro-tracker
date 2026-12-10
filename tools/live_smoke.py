"""Exercise real sources without persisting responses as production data."""
import json
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tracker_scan import REGISTRY, run, now
from clinic_notices import scan
from x_image_ocr import status_id

def main():
    catalog=json.loads((ROOT/'catalog.json').read_text())
    rows=catalog['clinics']
    website_samples=[]
    for language in ('prior_web','korean_official'):
        options=[r for r in rows if r['id'] in REGISTRY and r.get('discovery')==language and r.get('price_evidence')]
        # Prefer independent URLs (exclude duplicate visit/online routes).
        seen=set()
        for r in options:
            if r['url'] in seen:
                continue
            seen.add(r['url']);website_samples.append(r)
            if len(seen)==3:break
    reports=run(rows,website_samples,now())
    lines=[]
    verified=0
    for r,report in zip(website_samples,reports):
        count=len(r.get('price_evidence',{})) if report['status']=='checked' else 0
        verified+=bool(count)
        lines.append(f"- {r['id']} | {report['status']} | {count} doses | {report['url']}")
    handles=[r['id'] for r in rows if r['id'] in REGISTRY and any(status_id(n.get('url','')) for n in r.get('notices',[]))]
    for r in scan(handles[:2],dry_run=True) if handles else []:
        lines.append(f"- X {r['id']} | {r.get('sns_collection_state','no account')} | {r.get('sns_posts_seen',0)} posts | {r.get('sns_notice_error','')}")
    result='\n'.join(lines)
    print(result)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:f.write('### Public source observations\n'+result+'\n')
    if not verified:
        raise SystemExit('No attributable official page yielded a dose/quantity/price observation')
if __name__=='__main__':
    main()
