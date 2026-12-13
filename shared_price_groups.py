"""Project reviewed shared-price brands into one public comparison row.

Raw clinic records remain independent for branch checks and audit history.
The review file contains dated official source observations, not prices.
"""
import copy
import json
from pathlib import Path
from urllib.parse import urlsplit

POLICY=Path(__file__).resolve().parent/'data/shared_price_groups.json'

def url_key(url):
    try:
        p=urlsplit(url or '')
        return ((p.hostname or '').lower().removeprefix('www.'),p.path.rstrip('/'))
    except ValueError:
        return ('','')

def group_public_rows(rows, groups=None):
    if groups is None:
        groups=json.loads(POLICY.read_text(encoding='utf-8')).get('groups',[]) if POLICY.exists() else []
    by_id={r.get('id'):r for r in rows}
    replacements={}
    suppressed=set()
    for group in groups:
        members=[by_id[i] for i in group.get('member_ids',[]) if i in by_id]
        if len(members)<2 or any(r['id'] in suppressed or r['id'] in replacements for r in members):
            continue
        guide=group['source_url']
        # Never hide verified branch-specific prices, conflicts, or offers.
        # A price can represent the brand only when it points to the reviewed
        # common guide, and all observed prices for a dose agree.
        values={}
        incompatible=False
        for r in members:
            if r.get('price_conflicts') or r.get('events'):
                incompatible=True
                break
            for d,amount in (r.get('prices') or {}).items():
                if amount is None:
                    continue
                proof=(r.get('price_evidence') or {}).get(d,{})
                if url_key(proof.get('source_url'))!=url_key(guide) or (d in values and values[d]!=amount):
                    incompatible=True
                    break
                values[d]=amount
        if incompatible:
            continue
        # Keep an existing evidence-bearing row instead of synthesizing prices
        # or changing the source identity that price_integrity verifies.
        def rank(r):
            return (sum(v is not None for v in (r.get('prices') or {}).values()),
                    bool(r.get('identity_verified')),bool(r.get('mhlw_identity_matched')),
                    bool(r.get('city') and r.get('city')!='미확인'))
        primary=max(members,key=rank)
        if any(primary.get('prices',{}).get(d)!=v for d,v in values.items()):
            continue
        item=copy.deepcopy(primary)
        item['name']=group['name']
        item['city']=group['city']
        item['regions']=list(dict.fromkeys(group['regions']))
        item['region']=' / '.join(item['regions'])
        item['common_guide_url']=guide
        item['shared_price_scope']='공통 공개 가격표 · 지점별 실제 가격 및 처방 조건은 별도 확인'
        item['price_group_members']=[{'id':r['id'],'name':r['name'],'city':r.get('city',''),
             'region':r.get('region',''),'address':r.get('address',''),
             'source_url':r.get('official_url_hint') or r.get('url',''),
             'foreign':r.get('foreign','unknown'),'online':r.get('online','unknown'),
             'ship':r.get('ship','unknown')} for r in members]
        item['search_aliases']=list(dict.fromkeys([*item.get('search_aliases',[]),*(r['name'] for r in members)]))
        # No branch's reservation link or eligibility is assumed to apply to
        # all other branches; the raw records retain their original values.
        for field in ('foreign','online','ship','prescribing_state'):
            observed={r.get(field,'unknown') for r in members}
            item[field]=observed.pop() if len(observed)==1 else 'unknown'
        for field in ('booking_url','booking_method','booking_notes','fees','purchase_limit_pens'):
            observed=[r.get(field) for r in members]
            if any(v!=observed[0] for v in observed[1:]):
                item[field]=None if field=='purchase_limit_pens' else ''
        if any(r.get('prescription_notice')!=item.get('prescription_notice') for r in members):
            item.pop('prescription_notice',None)
            item['prescribing_state']='unknown'
        item['notes']=' / '.join(filter(None,[item.get('notes',''),item['shared_price_scope']]))
        replacements[primary['id']]=item
        suppressed.update(r['id'] for r in members if r['id']!=primary['id'])
    return [replacements.get(r.get('id'),r) for r in rows if r.get('id') not in suppressed]
