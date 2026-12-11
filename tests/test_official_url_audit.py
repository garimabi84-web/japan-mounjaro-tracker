import unittest
from bs4 import BeautifulSoup
from official_url_audit import names, registry_index, registry_matches, identity, site, home

class OfficialUrlAuditTests(unittest.TestCase):
    def test_legal_name_and_price_suffix(self):
        self.assertIn('例示クリニック',names('医療法人社団 例示会 例示クリニック'))
        self.assertIn('例示クリニック',names('例示クリニックは 1本4,000円'))

    def test_wrong_prior_registry_id_not_accepted(self):
        records=[{'id':'one','name':'別のクリニック','url':'https://different.example/','address':'東京都別の住所12345'}]
        self.assertEqual(registry_matches({'name':'例示クリニック','mhlw_id':'one'},registry_index(records)),[])

    def test_same_host_not_identity_by_itself(self):
        row={'name':'例示クリニック'}
        gov={'name':'例示クリニック','url':'https://clinic.example/','address':'東京都例示区一丁目12345'}
        self.assertEqual(identity(row,gov,BeautifulSoup('<h1>他の病院</h1>','html.parser'),gov['url'])[0],'registry_site_identity_pending')
        self.assertEqual(identity(row,gov,BeautifulSoup('<h1>例示クリニック</h1>','html.parser'),gov['url'])[0],'confirmed')
        self.assertEqual(identity(row,None,BeautifulSoup('<h1>例示クリニック</h1>','html.parser'),gov['url'])[0],'site_found_identity_pending')

    def test_affiliate_and_shared_host_path(self):
        self.assertFalse(site('https://px.a8.net/svt/ejp'))
        self.assertEqual(home('https://hosting.example/~clinic/a.pdf'),'https://hosting.example/~clinic/')
