import unittest
from bs4 import BeautifulSoup
from price_failure_diagnostics import diagnose_layout
from audit_price_failures import jobs

def codes(html):
    return diagnose_layout(BeautifulSoup(html,'html.parser'))

class FailureDiagnostics(unittest.TestCase):
    def test_missing_pack(self):
        self.assertIn('missing_or_ambiguous_pack',codes('<p>マンジャロ 5mg 20,000円</p>'))
    def test_explicit_pack(self):
        self.assertIn('explicit_pack_unparsed',codes('<p>マンジャロ 5mg 4本 20,000円</p>'))
    def test_unrelated_amount(self):
        self.assertIn('product_dose_amount_not_locally_linked',codes('<p>マンジャロ 5mg</p><p>診察料 5,000円</p>'))
    def test_product_switch(self):
        self.assertIn('product_change_or_stop_mention',codes('<p>マンジャロの処方を中止します。</p>'))
    def test_jobs_scope(self):
        audit={'results':[{'clinic_ids':['a','b'],'page_diagnostics':[{'url':'https://example.org/fees','reason':'price_evidence_unresolved'},{'url':'https://other.example/fees','reason':'price_evidence_unresolved'}]}]}
        cat={'clinics':[{'id':'a','verified_source_host':'example.org'},{'id':'b','identity_conflict':True}]}
        self.assertEqual(jobs(audit,cat),{('example.org','https://example.org/fees'):{'a'}})
