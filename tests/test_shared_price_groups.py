import copy
import unittest
from shared_price_groups import group_public_rows

class SharedPriceGroupTests(unittest.TestCase):
    def setUp(self):
        self.guide='https://clinic.example/price/'
        self.group={'name':'Example Group','source_url':self.guide,
                    'city':'Tokyo / Osaka','regions':['Kanto','Kansai'],
                    'member_ids':['a','b']}
        self.rows=[{'id':'a','name':'Tokyo','city':'Tokyo','region':'Kanto',
                    'prices':{'5':None},'foreign':'yes'},
                   {'id':'b','name':'Osaka','city':'Osaka','region':'Kansai',
                    'prices':{'5':None},'foreign':'no'},
                   {'id':'c','name':'Separate group','prices':{'5':None}}]

    def test_group_preserves_sources_and_regions(self):
        original=copy.deepcopy(self.rows)
        result=group_public_rows(self.rows,[self.group])
        self.assertEqual(len(result),2)
        self.assertEqual(result[0]['city'],'Tokyo / Osaka')
        self.assertEqual(result[0]['regions'],['Kanto','Kansai'])
        self.assertEqual(result[0]['foreign'],'unknown')
        self.assertEqual({r['id'] for r in result[0]['price_group_members']},{'a','b'})
        self.assertEqual(result[1],self.rows[2])
        self.assertEqual(self.rows,original)

    def test_common_price_kept_with_original_evidence(self):
        self.rows[1]['prices']['5']=12000
        self.rows[1]['price_evidence']={'5':{'source_url':self.guide}}
        result=group_public_rows(self.rows,[self.group])
        self.assertEqual(len(result),2)
        self.assertEqual(result[0]['id'],'b')
        self.assertEqual(result[0]['prices']['5'],12000)

    def test_branch_specific_price_is_not_grouped(self):
        self.rows[1]['prices']['5']=12000
        self.rows[1]['price_evidence']={'5':{'source_url':'https://clinic.example/osaka/price/'}}
        self.assertEqual(group_public_rows(self.rows,[self.group]),self.rows)

    def test_conflicting_price_and_offer_are_not_hidden(self):
        for i,r in enumerate(self.rows[:2]):
            r['prices']['5']=12000+i
            r['price_evidence']={'5':{'source_url':self.guide}}
        self.assertEqual(group_public_rows(self.rows,[self.group]),self.rows)
        self.rows[0]['prices']['5']=12001
        self.rows[1]['events']=[{'name':'branch offer'}]
        self.assertEqual(group_public_rows(self.rows,[self.group]),self.rows)
