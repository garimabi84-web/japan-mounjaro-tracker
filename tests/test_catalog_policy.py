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
