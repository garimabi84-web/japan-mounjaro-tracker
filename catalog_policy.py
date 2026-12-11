"""Quarantine social-origin leads unless independent clinic ownership is confirmed."""
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

REGISTRY=json.loads((Path(__file__).resolve().parent/'data/source_registry.json').read_text(encoding='utf-8'))
SOCIAL={'x.com','twitter.com','instagram.com','facebook.com','threads.net'}

def hostname(url):
    try:
        return (urlsplit(url or '').hostname or '').lower().removeprefix('www.')
    except (TypeError,ValueError):
        return ''

def social_url(url):
    h=hostname(url)
    return any(h==d or h.endswith('.'+d) for d in SOCIAL)

def social_origin(row):
    return bool(row.get('x_discovered') or row.get('x_discovery_sources') or
        row.get('discovery')=='sns' or social_url(row.get('url')) or
        (row.get('discovery')=='auto' and 'sns' in str(row.get('channel','')).lower()) or
        row.get('candidate_quality')=='uncorroborated_social_name')

def independently_confirmed(row):
    if row.get('identity_conflict'):
        return False
    registered=REGISTRY.get(row.get('id'),{}).get('website')
    if registered and hostname(registered) and not social_url(registered):
        return True
    root=row.get('verified_source_host')
    return bool(root and not social_url('https://'+root) and
                (row.get('identity_verified') or row.get('mhlw_identity_matched')))

def should_retire(row):
    return social_origin(row) and not independently_confirmed(row)

# Dated identity observations are data, not clinic-specific runtime rules.
IDENTITY_REVIEW=Path(__file__).resolve().parent/'data/duplicate_identity_review.json'
SUFFIX=re.compile(r'は\s*1\s*本\s*[\d,]+\s*円.*

def retired_ids(cat):
    # Parser-only fixtures may omit identity; only concrete IDs can be retired.
    current={r['id'] for r in active_rows(cat) if r.get('id')}
    return sorted((set(cat.get('retired_social_leads',{})) | set(cat.get('retired_duplicate_leads',{})) | set(duplicate_targets(cat)) |
                   {r['id'] for r in cat.get('clinics',[]) if r.get('id') and should_retire(r)})-current)

def quarantine(cat, at):
    """Persist the original rows outside the working catalog; idempotent."""
    archive=cat.setdefault('retired_social_leads',{})
    duplicates=duplicate_targets(cat)
    duplicate_archive=cat.setdefault('retired_duplicate_leads',{})
    active=[]
    for row in cat.get('clinics',[]):
        if should_retire(row):
            archive.setdefault(row['id'],{'retired_at':at,'reason':'social_origin_without_independent_identity','row':row})
        elif row.get('id') in duplicates:
            duplicate_archive.setdefault(row['id'],{'retired_at':at,'reason':'duplicate_identity','retained_ids':duplicates[row['id']],'row':row})
        else:
            active.append(row)
    removed=len(cat.get('clinics',[]))-len(active)
    cat['clinics']=active
    return removed

def public_discovery(report):
    """Keep historical raw findings in the repository, not in the public UI."""
    out=dict(report)
    out['archive']=[x for x in report.get('archive',[]) if
        x.get('hit',{}).get('channel')!='sns' and not social_url(x.get('hit',{}).get('url'))]
    out['new_candidates']=[x for x in report.get('new_candidates',[]) if
        x.get('channel')!='sns' and not social_url(x.get('source_url'))]
    out['source_status']=[x for x in report.get('source_status',[]) if
        x.get('channel')!='sns' and not str(x.get('source','')).lower().startswith(('x_','sns'))]
    out['channel_counts']={k:v for k,v in report.get('channel_counts',{}).items() if k!='sns'}
    return out
)

def normalized_name(name):
    return re.sub(r'[\s・･]+','',SUFFIX.sub('',unicodedata.normalize('NFKC',str(name or '')).lower()))

def contaminated(name):
    return bool(SUFFIX.search(unicodedata.normalize('NFKC',str(name or ''))))

def clinic_hosts(row):
    vals=[row.get('official_url_hint'),row.get('website_collection',{}).get('url'),
          row.get('url'),REGISTRY.get(row.get('id'),{}).get('website')]
    vals.extend('https://'+str(row[k]) for k in ('verified_source_host','official_domain') if row.get(k))
    return {hostname(x) for x in vals if hostname(x) and not social_url(x)}

def has_price(row):
    return any(isinstance(v,(int,float)) and not isinstance(v,bool) and v>0 for v in (row.get('prices') or {}).values())

def duplicate_targets(cat):
    rows=[r for r in cat.get('clinics',[]) if not should_retire(r)]
    by_id={r['id']:r for r in rows if r.get('id')}
    reviewed=json.loads(IDENTITY_REVIEW.read_text(encoding='utf-8')).get('rows',[]) if IDENTITY_REVIEW.exists() else []
    result={}
    aliases=defaultdict(list)
    for item in reviewed:
        targets=[i for i in item['retained_ids'] if i in by_id]
        if not targets:
            continue
        aliases[(hostname(item['source_url']),normalized_name(item['duplicate_name']))].append((item,targets))
        r=by_id.get(item['duplicate_id'])
        if r and not has_price(r) and hostname(item['source_url']) in clinic_hosts(r):
            result[r['id']]=targets
    # Same normalized institution name and official host; only remove malformed
    # comparison text entries. Never collapse two clean branches or care routes.
    clean=defaultdict(list)
    for r in rows:
        if r.get('id') and r['id'] not in result and not contaminated(r.get('name')):
            for h in clinic_hosts(r):
                clean[(h,normalized_name(r.get('name')))].append(r)
    for r in rows:
        rid=r.get('id')
        if not rid or rid in result or has_price(r):
            continue
        n=normalized_name(r.get('name'))
        for h in clinic_hosts(r):
            # A rediscovery with a different generated ID still matches dated
            # alias evidence when both the institution name and host agree.
            for item,targets in aliases.get((h,n),[]):
                if rid in targets or any(normalized_name(by_id[t].get('name'))==n for t in targets):
                    continue
                if normalized_name(r.get('name'))==normalized_name(item['duplicate_name']):
                    result[rid]=targets
                    break
            if rid in result:
                break
            if contaminated(r.get('name')):
                candidates=[x for x in clean.get((h,n),[]) if x['id']!=rid and
                    not (r.get('mhlw_id') and x.get('mhlw_id') and r['mhlw_id']!=x['mhlw_id']) and
                    not (r.get('address') and x.get('address') and r['address']!=x['address'])]
                if len(candidates)==1:
                    result[rid]=[candidates[0]['id']]
                    break
    return result

def active_rows(cat):
    duplicates=duplicate_targets(cat)
    return [r for r in cat.get('clinics',[]) if not should_retire(r) and r.get('id') not in duplicates]

def retired_ids(cat):
    # Parser-only fixtures may omit identity; only concrete IDs can be retired.
    current={r['id'] for r in active_rows(cat) if r.get('id')}
    return sorted((set(cat.get('retired_social_leads',{})) |
                   {r['id'] for r in cat.get('clinics',[]) if r.get('id') and should_retire(r)})-current)

def quarantine(cat, at):
    """Persist the original rows outside the working catalog; idempotent."""
    archive=cat.setdefault('retired_social_leads',{})
    active=[]
    for row in cat.get('clinics',[]):
        if should_retire(row):
            archive.setdefault(row['id'],{'retired_at':at,'reason':'social_origin_without_independent_identity','row':row})
        else:
            active.append(row)
    removed=len(cat.get('clinics',[]))-len(active)
    cat['clinics']=active
    return removed

def public_discovery(report):
    """Keep historical raw findings in the repository, not in the public UI."""
    out=dict(report)
    out['archive']=[x for x in report.get('archive',[]) if
        x.get('hit',{}).get('channel')!='sns' and not social_url(x.get('hit',{}).get('url'))]
    out['new_candidates']=[x for x in report.get('new_candidates',[]) if
        x.get('channel')!='sns' and not social_url(x.get('source_url'))]
    out['source_status']=[x for x in report.get('source_status',[]) if
        x.get('channel')!='sns' and not str(x.get('source','')).lower().startswith(('x_','sns'))]
    out['channel_counts']={k:v for k,v in report.get('channel_counts',{}).items() if k!='sns'}
    return out

if __name__=='__main__':
    from datetime import datetime, timezone
    path=Path(__file__).resolve().parent/'catalog.json'
    cat=json.loads(path.read_text(encoding='utf-8'))
    before=len(cat['clinics'])
    removed=quarantine(cat,datetime.now(timezone.utc).isoformat())
    if removed:
        path.write_text(json.dumps(cat,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'Catalog cleanup: {before} -> {len(cat["clinics"])} ({removed} archived)')
