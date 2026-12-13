import unittest
from catalog_policy import active_rows, retired_ids, quarantine, public_discovery

class CatalogPolicyTests(unittest.TestCase):
    def test_social_quarantine_preserves_independent_clinic_and_history(self):
        unknown={'id':'unknown-fixture','name':'Unconfirmed','x_discovered':True,'url':'https://directory.example/item'}
        old={'id':'old-fixture','discovery':'sns','status':'active','prices':{'5':123}}
        official={'id':'confirmed-fixture','x_discovered':True,'identity_verified':True,'verified_source_host':'clinic.example'}
        web={'id':'web-fixture','discovery':'national','status':'candidate'}
        cat={'clinics':[unknown,old,official,web]}
        self.assertEqual([r['id'] for r in active_rows(cat)],['confirmed-fixture','web-fixture'])
        self.assertEqual(quarantine(cat,'2026-01-01'),2)
        self.assertEqual(cat['retired_social_leads']['old-fixture']['row']['prices']['5'],123)
        self.assertEqual(quarantine(cat,'2026-01-02'),0)
        self.assertEqual(retired_ids(cat),['old-fixture','unknown-fixture'])
        cat['clinics'].append(dict(unknown,identity_verified=True,verified_source_host='other.example'))
        self.assertEqual(retired_ids(cat),['old-fixture'])

    def test_public_discovery_excludes_social_archive(self):
        data={'archive':[{'hit':{'url':'https://mobile.twitter.com/foo/status/1'}},{'hit':{'url':'https://clinic.example'}}]}
        self.assertEqual(len(public_discovery(data)['archive']),1)

    def test_retired_ids_handles_identity_free_parser_fixtures(self):
        cat={'clinics':[{'discovery':'national'}, {'discovery':'sns'},
                        {'id':'retired-fixture','discovery':'sns'},
                        {'id':'active-fixture','discovery':'national'}],
             'retired_social_leads':{'active-fixture':{}, 'archived-fixture':{}}}
        self.assertEqual(retired_ids(cat), ['archived-fixture','retired-fixture'])

    def test_duplicate_comparison_suffix_and_distinct_branches(self):
        root='https://clinic.example/'
        clean={'id':'clean-fixture','name':'東京クリニック新宿院','official_url_hint':root,'prices':{'5':123}}
        duplicate={'id':'duplicate-fixture','name':'東京クリニック新宿院は 1本4,000円','official_url_hint':root}
        other={'id':'other-branch-fixture','name':'東京クリニック渋谷院','official_url_hint':root}
        cat={'clinics':[clean,duplicate,other]}
        self.assertEqual([r['id'] for r in active_rows(cat)],['clean-fixture','other-branch-fixture'])
        self.assertEqual(quarantine(cat,'2026-01-01'),1)
        self.assertEqual(cat['retired_duplicate_leads']['duplicate-fixture']['row'],duplicate)
        self.assertEqual(cat['retired_duplicate_leads']['duplicate-fixture']['retained_ids'],['clean-fixture'])
        self.assertEqual(quarantine(cat,'2026-01-02'),0)
        cat['clinics'].append(dict(duplicate,id='rediscovered-fixture'))
        self.assertEqual(quarantine(cat,'2026-01-03'),1)
        self.assertIn('rediscovered-fixture',retired_ids(cat))
        self.assertEqual(clean['prices']['5'],123)

    def test_conflicting_government_id_and_price_protected(self):
        root='https://clinic.example/'
        clean={'id':'a-fixture','name':'東京クリニック','official_url_hint':root,'mhlw_id':'a'}
        distinct={'id':'b-fixture','name':'東京クリニックは 1本4,000円','official_url_hint':root,'mhlw_id':'b'}
        priced={'id':'c-fixture','name':'東京クリニックは 1本4,000円','official_url_hint':root,'prices':{'5':123}}
        self.assertEqual(len(active_rows({'clinics':[clean,distinct,priced]})),3)

    def test_priced_aliases_require_independent_identity_and_equal_terms(self):
        from copy import deepcopy
        url='https://clinic.example/menu/'
        name='試験医院'
        gov=dict(id='gov1',name=name,address='東京一丁目',url=url)
        audit=dict(status='confirmed',registry=gov,candidate_url=url)
        base=dict(name=name,discovery='national',id='primary',mhlw_id='gov1',
                  address=gov['address'],mhlw_identity_matched=True,official_url_hint=url,
                  verified_source_host='clinic.example',price_verified=True,
                  website_collection={'status':'checked'},price_source_verified_url=url,
                  prices={'5':123},price_evidence={'5':dict(quote='same',source_url=url)})
        other=dict(deepcopy(base),id='alias',discovery='auto',official_identity_audit=audit)
        for diff in (dict(address='東京二丁目'),dict(mode='방문'),dict(booking_url=url),dict(prices={'5':321}),
                     dict(mhlw_id='different'),dict(price_conflicts={'5':{}}),dict(events=[{}]),
                     dict(price_evidence={'5':dict(quote='other',source_url=url)})):
            self.assertEqual(len(active_rows(dict(clinics=[base,{**other,**diff}]))),2)
        cat=dict(clinics=[base,other])
        self.assertEqual(quarantine(cat,'2026-01-01'),1)
        self.assertEqual(cat['clinics'],[base])
        self.assertEqual(quarantine(cat,'2026-01-02'),0)
        self.assertEqual(cat['retired_duplicate_leads']['alias']['row'],other)
        translated=dict(base,id='translated',name='시험 의원',discovery='prior_web',
                        status='active',mode='온라인',address='',mhlw_id=None,official_identity_audit=None)
        other['status']='candidate'
        cat=dict(clinics=[translated,other])
        self.assertEqual(quarantine(cat,'2026-01-01'),0)
        translated['current_conditions']={'fees':{'sources':[dict(
            channel='website',source_url=url,quote=name+'のマンジャロ')]}}
        self.assertEqual(quarantine(cat,'2026-01-02'),1)
        self.assertEqual(translated['address'],gov['address'])
        self.assertEqual(translated['search_aliases'],[name])
        self.assertEqual(translated['mhlw_id'],gov['id'])
