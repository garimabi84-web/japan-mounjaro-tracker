import unittest
from copy import deepcopy
from product_evidence_policy import ARCHIVE, eligible, quarantine_products, explicit_offer

def row():
    return dict(id='test-clinic',name='Test Clinic',official_url_hint='https://clinic.example/',
        verified_source_host='clinic.example',identity_verified=True,prices={},price_verified=False,
        website_collection=dict(url='https://clinic.example/',status='checked',checked_at='2026-01-01',
            price_review_code='product_not_found',pages_checked=3,extra_navigation_checked=2,
            page_errors=[],navigation_truncated=False,image_candidates=[],image_candidates_truncated=False))

class ProductPolicyTests(unittest.TestCase):
    def test_archive_and_block_rediscovery(self):
        r=row();cat={'clinics':[r]}
        self.assertEqual(quarantine_products(cat,'now'),1)
        self.assertEqual(cat['clinics'],[])
        alias=dict(id='another',name='Test Clinic',official_url_hint='https://clinic.example/')
        cat['clinics']=[alias,dict(alias,id='other',official_url_hint='https://other.example/')]
        self.assertEqual(quarantine_products(cat,'later'),1)
        self.assertEqual([x['id'] for x in cat['clinics']],['other'])
        self.assertEqual(cat[ARCHIVE]['test-clinic']['blocked_alias_ids'],['another'])
    def test_inadequate_scan_or_positive_evidence(self):
        for k,v in [('pages_checked',1),('page_errors',[{}]),('navigation_truncated',True),('image_candidates',[{}]),('price_review_code','price_not_found')]:
            r=row();r['website_collection'][k]=v
            self.assertFalse(eligible(r),k)
        r=row();r['prices']={'5':100}
        self.assertFalse(eligible(r))
        r=row();r['website_collection'].pop('extra_navigation_checked')
        self.assertFalse(eligible(r))
    def test_history_preserved(self):
        r=row();r['price_history']=[{'old':'observation'}];cat={'clinics':[r]}
        quarantine_products(cat,'now')
        self.assertEqual(cat[ARCHIVE]['test-clinic']['reason'],'historical_price_observation')
        self.assertEqual(cat[ARCHIVE]['test-clinic']['row']['price_history'],r['price_history'])
    def test_restored_archive_no_longer_blocks(self):
        cat={'clinics':[row()]};quarantine_products(cat,'now')
        cat[ARCHIVE]['test-clinic']['restored_at']='later'
        cat['clinics']=[dict(id='test-clinic',name='Test Clinic')]
        self.assertEqual(quarantine_products(cat,'later'),0)
    def test_offer_requires_affirmative_context(self):
        self.assertTrue(explicit_offer('当院ではマンジャロを処方しています。'))
        self.assertFalse(explicit_offer('マンジャロの副作用について'))
        self.assertFalse(explicit_offer('マンジャロは処方していません。'))

if __name__=='__main__':unittest.main()
