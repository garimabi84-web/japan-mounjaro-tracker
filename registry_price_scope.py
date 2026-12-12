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


def street_floor(address):
    # Keep street numbers, building prefix and floor. Reject missing address parts.
    s=unicodedata.normalize('NFKC',address or '').lower()
    match=re.fullmatch(r'(.+?[区市町村].*?)(\d+)(?:丁目|[-−])(\d+)(?:番地?|[-−])(\d+)号?\s*(.+?)(\d+)(?:階|f)(?:,\s*japan)?',s)
    if not match:return None
    city,a,b,c,building,floor=match.groups()
    building=norm(building.removesuffix('ビル'))
    if len(building)<3:return None
    return norm(city),a,b,c,building,floor


def priced_aliases(rows):
    """Keep curated online records only when registry, address and tariffs corroborate them."""
    by_host=defaultdict(list)
    for r in rows:
        if r.get('id') and r.get('verified_source_host'):
            by_host[r['verified_source_host']].append(r)
    result={}
    for domain,group in by_host.items():
        if len(group)!=2:continue
        kept,alias=sorted(group,key=lambda r:r.get('discovery')=='auto')
        if kept.get('discovery')!='korean_official' or alias.get('discovery')!='auto':continue
        if kept.get('status')!='active' or alias.get('status')!='candidate':continue
        if route(kept)!='online' or route(alias) not in ('unknown','online'):continue
        if any(r.get('online')!='yes' or r.get('identity_conflict') or not r.get('price_verified')
               or r.get('price_conflicts') or r.get('prescribing_state')=='paused' for r in group):continue
        if not registry_key(alias) or registry_key(alias)[1]!=domain or not has_audit(alias):continue
        if kept.get('mhlw_id') and kept['mhlw_id']!=alias['mhlw_id']:continue
        a=street_floor(alias['official_identity_audit']['registry']['address'])
        b=street_floor(kept.get('address'))
        if not a or not b or a[:4]!=b[:4] or a[-1]!=b[-1]:continue
        # A building name may include the locality already given in the street address.
        if b[4] not in (a[4],a[4]+a[0].split('都')[-1].split('区')[0]):continue
        source=kept.get('price_source_verified_url')
        if host(source)!=domain or source!=alias.get('price_source_verified_url'):continue
        if kept.get('prices')!=alias.get('prices') or sum(bool(v) for v in kept.get('prices',{}).values())<2:continue
        if any(kept.get('price_evidence',{}).get(d,{}).get('quote')!=e.get('quote') or not e.get('quote')
               for d,e in alias.get('price_evidence',{}).items()):continue
        result[alias['id']]=[kept['id']]
    return result
