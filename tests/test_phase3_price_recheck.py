import unittest
from phase3_price_recheck import targets, active_targets, current_layout_targets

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

    def test_current_backlog(self):
        row=dict(status='active',price_review_code='table_format_unconfirmed')
        rows=[dict(row,id='a'),dict(row,id='b',status='candidate'),dict(row,id='c',price_verified=True),
              dict(row,id='d',price_conflicts={'5':{}})]
        self.assertEqual(current_layout_targets(rows,True),{'a'})
        self.assertEqual(current_layout_targets(rows),{'a','b'})

    def test_duplicate_and_retired_targets(self):
        cat={'clinics':[{'id':'current'}],
             'retired_duplicate_leads':{'old':{'retained_ids':['current']}},
             'retired_product_leads':{'removed':{}}}
        self.assertEqual(active_targets({'old','removed','missing'},cat),{'current'})
