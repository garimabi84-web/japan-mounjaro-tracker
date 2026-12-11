"""Quarantine social-origin leads unless independent clinic ownership is confirmed."""
import json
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

def active_rows(cat):
    return [r for r in cat.get('clinics',[]) if not should_retire(r)]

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
