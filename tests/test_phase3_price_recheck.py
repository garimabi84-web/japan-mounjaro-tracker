import unittest
from phase3_price_recheck import targets, active_targets

class Phase3Targets(unittest.TestCase):
    def test_only_unresolved_layout_targets(self):
        report={'results':[
            {'clinic_ids':['a'],'price_review_code':'table_format_unconfirmed','verified_doses':[]},
            {'clinic_ids':['b'],'price_review_code':'conflict','verified_doses':['5']},
            {'clinic_ids':['c'],'price_review_code':'product_not_found','verified_doses':[]},
            {'clinic_ids':['d'],'page_diagnostics':[{'reason':'price_evidence_unresolved'}]},
            {'clinic_ids':['e'],'image_candidates':[{'status':'error'}]},
            {'clinic_ids':['f'],'price_review_code':'conflict','verified_doses':[]}]}
        self.assertEqual(targets(report),{'a','d','e','f'})

    def test_duplicate_and_retired_targets(self):
        cat={'clinics':[{'id':'current'}],
             'retired_duplicate_leads':{'old':{'retained_ids':['current']}},
             'retired_product_leads':{'removed':{}}}
        self.assertEqual(active_targets({'old','removed','missing'},cat),{'current'})
