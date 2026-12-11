import unittest
from recheck_confirmed_websites import targets, apply_proof
from tracker_scan import audited_registry, website

class ConfirmedWebsiteRecheckTests(unittest.TestCase):
    def test_target_only_confirmed_previously_unresolved(self):
        review=[{'병원 ID':'a','가격 검증 상태':'공식 URL 미확인'},
                {'병원 ID':'b','가격 검증 상태':'기관 동일성 미확인'},
                {'병원 ID':'c','가격 검증 상태':'가격 확인'}]
        audit={'results':[{'id':'a','status':'confirmed'},{'id':'b','status':'website_not_found'},{'id':'c','status':'confirmed'}]}
        self.assertEqual(set(targets(audit,review)),{'a'})

    def test_binding_to_registry_without_price_mutation(self):
        row={'id':'fixture','name':'Example','prices':{'5':None},'identity_conflict':True}
        proof={'registry':{'id':'fixture-reg','url':'https://clinic.example/'},
               'candidate_url':'https://clinic.example/home/','status':'confirmed','checked_at':'2026-01-01','reason':'fixture'}
        self.assertTrue(apply_proof(row,proof))
        self.assertEqual(website(row),proof['candidate_url'])
        self.assertEqual(row['prices'],{'5':None})
        self.assertFalse(row['identity_conflict'])
        self.assertEqual(audited_registry(row)['id'],'fixture-reg')
        row['mhlw_id']='other'
        self.assertIsNone(audited_registry(row))

    def test_wrong_domain_does_not_mutate(self):
        row={'id':'fixture','name':'Example'}
        proof={'registry':{'id':'fixture-reg','url':'https://clinic.example/'},'candidate_url':'https://other.example/'}
        self.assertFalse(apply_proof(row,proof))
        self.assertEqual(row,{'id':'fixture','name':'Example'})
