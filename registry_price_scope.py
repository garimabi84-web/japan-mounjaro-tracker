"""Identity-aware price scopes: never infer a care route from URL multiplicity."""
from collections import defaultdict
from urllib.parse import urlsplit
import re
import unicodedata
import json
from pathlib import Path

def host(url):
    return (urlsplit(url or '').hostname or '').lower().removeprefix('www.')

def norm(s):
    return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',str(s or '')).lower())

def route(row):
    mode=norm(row.get('mode'))
    name=unicodedata.normalize('NFKC',str(row.get('name','')))
    # A service name alone is not a route label; explicit display qualifiers are.
    suffix=re.search(r'(?:[·・]|[（(])\s*(온라인|방문|オンライン|来院|対面)\s*[)）]?\s*$',name)
    if suffix:
        mode=norm(suffix[1])
    if mode in ('온라인','オンライン','online','비대면'):
        return 'online'
    if mode in ('방문','来院','対面','visit','대면'):
        return 'visit'
    if mode in ('방문온라인','オンライン対面','both'):
        return 'both'
    return 'unknown'

def registry_key(row):
    if row.get('identity_conflict') or not row.get('mhlw_id'):
        return None
    proof=row.get('official_identity_audit') or {}
    gov=proof.get('registry') or {}
    if proof.get('status')=='confirmed' and gov.get('id')==row['mhlw_id']:
        source=host(proof.get('candidate_url'))
        if source and source==host(gov.get('url')) and norm(gov.get('address')):
            return (gov['id'],source,norm(gov['address']))
    if row.get('mhlw_identity_matched') and norm(row.get('address')):
        source=host(row.get('official_url_hint'))
        if source:
            return (row['mhlw_id'],source,norm(row['address']))
    return None

def has_audit(row):
    return (row.get('official_identity_audit') or {}).get('status')=='confirmed'

def registry_duplicates(rows, has_price, excluded=()):
    """Archive only unpriced aliases with corroborated registry/address/host.
    Retain different care modes, different conditions, all priced records,
    and records with independent offers/conflicts. At least one audited row
    must corroborate a group; no decision is based on domain alone.
    """
    groups=defaultdict(list)
    for r in rows:
        if r.get('id') and r['id'] not in excluded:
            k=registry_key(r)
            if k:
                groups[(k,route(r))].append(r)
    out={}
    policy=Path(__file__).resolve().parent/'data/shared_price_groups.json'
    reviewed=json.loads(policy.read_text()).get('groups',[]) if policy.exists() else []
    group_membership={i:g['name'] for g in reviewed for i in g['member_ids']}
    for group in groups.values():
        if len(group)<2 or not any(has_audit(r) for r in group):
            continue
        # Conflicting modes or conditions are evidence to retain separate rows.
        fields=('foreign','online','ship','prescribing_state','booking_type')
        if any(len({str(r.get(f)) for r in group if r.get(f) not in (None,'','unknown','미확인','none')})>1 for f in fields):
            continue
        if len({str(r.get('fees')) for r in group if r.get('fees') not in (None,'','미확인','unknown')})>1:
            continue
        primary=max(group,key=lambda r:(has_price(r),r['id'] in group_membership,has_audit(r),bool(r.get('identity_verified')),not bool(re.search(r'は\s*1\s*本',str(r.get('name')))),r.get('id','')))
        for r in group:
            if r is primary or has_price(r) or r.get('price_conflicts') or r.get('events') or r.get('promotions'):
                continue
            if r['id'] in group_membership and group_membership.get(primary['id'])!=group_membership[r['id']]:
                continue
            # Keep independently scoped price-source pages even for one institution.
            a,b=r.get('price_source_verified_url'),primary.get('price_source_verified_url')
            if a and b and a!=b:
                continue
            out[r['id']]=[primary['id']]
    return out

def scoped_entries(rows, website):
    groups=defaultdict(list)
    for r in rows:
        u=website(r)
        if u:
            p=urlsplit(u)
            groups[(host(u),p.path.rstrip('/'),p.query)].append(r)
    result={}
    policy=Path(__file__).resolve().parent/'data/shared_price_groups.json'
    reviewed=json.loads(policy.read_text()).get('groups',[]) if policy.exists() else []
    common_members=[set(g['member_ids']) for g in reviewed]
    for group in groups.values():
        routes={route(r) for r in group}
        ids={r.get('mhlw_id') for r in group if r.get('mhlw_identity_matched') and r.get('mhlw_id')}
        members={r['id'] for r in group}
        common=any(members<=g for g in common_members)
        keys={registry_key(r) for r in group}
        same_institution=len(keys)==1 and None not in keys
        for r in group:
            # Distinct legal institutions at one URL require branch evidence.
            # Common guide groups retain the existing conservative review rule.
            if len(ids)>1 and not common:
                result[r['id']]='branch'
            elif {'online','visit'}<=routes:
                result[r['id']]='route'
            elif len(group)>1 and not (same_institution or common):
                # An uncorroborated shared site must not assign prices to siblings.
                result[r['id']]='branch'
            else:
                result[r['id']]='ordinary'
    return result
