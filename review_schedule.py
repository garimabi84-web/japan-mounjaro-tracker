"""Common comparison visibility and refresh rules. Never grant price trust here."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from urllib.parse import urlsplit
from shared_price_groups import POLICY
from contact_review import decision

KST=timezone(timedelta(hours=9))
GROUP_MEMBERS={i for g in json.loads(POLICY.read_text())['groups'] for i in g['member_ids']}
TIERS={'normal','inquiry','recovery','weekly','archive'}


def history(row):
    for observation in row.get('price_history') or []:
        values=observation.get('fields',observation).get('prices') or {}
        if any(type(v) in (int,float) and v>0 for v in values.values()):
            return True
    return False


def tier(row):
    collection=row.get('website_collection') or {}
    if ((collection.get('status')=='error' and row.get('price_review_code')=='collection_unconfirmed')
            or (collection.get('status')=='checked' and row.get('price_review_code')=='navigation_incomplete')):
        if not any((row.get('prices') or {}).values()) and not row.get('price_conflicts'):
            prior=history(row) or any(type(v) in (int,float) and v>0
                                      for v in (row.get('last_checked_prices') or {}).values())
            return 'weekly' if prior else 'archive'
    if collection.get('status')=='error' and row.get('last_unresolved_tier') in TIERS:
        previous=row['last_unresolved_tier']
        return 'weekly' if previous=='inquiry' else previous
    if collection.get('status')!='unresolved' and not row.get('identity_conflict'):
        result=decision(row,history(row))
        return result[0] if result else 'normal'
    if history(row):
        return 'recovery'
    if (row.get('mhlw_id') or row.get('price_source_verified_url') or
            row.get('shared_price_scope') or row.get('id') in GROUP_MEMBERS or
            row.get('retained_source_hint')):
        return 'weekly'
    return 'archive'


def day(value):
    stamp=datetime.fromisoformat(value)
    return (stamp if stamp.tzinfo is None else stamp.astimezone(KST)).date()


def due(row,at):
    group=tier(row)
    if not (row.get('website_collection') or {}).get('status'):
        return True  # Always record a first observation, including conflicts.
    if group in ('normal','recovery','inquiry') or row.get('review_trigger'):
        return True
    if group=='archive':
        return False
    stamp=(row.get('website_collection') or {}).get('checked_at') or row.get('website_attempted_at')
    try:
        return (day(at)-day(stamp)).days>=7
    except (TypeError,ValueError):
        return True


def offer_hint(row,url,stamp,*,registry_id='',product=False):
    """A new discovery is a one-shot verification request, never an identity assertion."""
    if tier(row) in ('normal','inquiry'):
        return False
    try:
        parsed=urlsplit(url)
        if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:
            return False
    except ValueError:
        return False
    if registry_id and row.get('mhlw_id') and row['mhlw_id']!=registry_id:
        return False
    if not registry_id and not product:
        return False
    url=parsed._replace(fragment='').geturl()
    if not product and row.get('mhlw_id')==registry_id and url in (
            row.get('official_url_hint'),(row.get('website_collection') or {}).get('url')):
        return False
    key=hashlib.sha256(json.dumps([url,registry_id,product]).encode()).hexdigest()
    if key in row.get('attempted_review_hints',{}):
        return False
    previous=row.get('review_trigger')
    if previous and (previous['key']==key or previous.get('registry_id') or not registry_id):
        return False
    row['review_trigger']=dict(key=key,url=url,found_at=stamp,registry_id=registry_id,product=product)
    return True


def finish_review(row,previous,at):
    """Consume only attempted discoveries. Keep earlier evidence across temporary failures."""
    result=row['website_collection']
    trigger=row.pop('review_trigger',None)
    if trigger:
        row.setdefault('attempted_review_hints',{})[trigger['key']]=dict(
            url=trigger['url'],found_at=trigger['found_at'],checked_at=at,status=result['status'])
    if result['status']=='checked':
        row.pop('last_unresolved_tier',None)
        row.pop('retained_source_hint',None)
    elif previous!='normal':
        row['last_unresolved_tier']=previous
        if previous=='weekly':
            row['retained_source_hint']=True
