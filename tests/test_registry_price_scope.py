import unittest
from registry_price_scope import registry_duplicates, scoped_entries, route

def row(i,gov='g',mode='미확인',price=False):
    url='https://clinic.example/'
    return dict(id=i,name='例示クリニック',mode=mode,mhlw_id=gov,mhlw_identity_matched=True,
                address='東京都例示区1丁目',official_url_hint=url,prices={'5':123 if price else None},
                official_identity_audit={'status':'confirmed','candidate_url':url,
                     'registry':{'id':gov,'url':url,'address':'東京都例示区1丁目'}})

class ScopeTests(unittest.TestCase):
    def test_same_registry_alias_not_a_route(self):
        a,b=row('a',price=True),row('b')
        self.assertEqual(registry_duplicates([a,b],lambda x:bool(x['prices']['5'])),{'b':['a']})
        self.assertEqual(scoped_entries([a,b],lambda r:r['official_url_hint']),{'a':'ordinary','b':'ordinary'})

    def test_different_routes_and_branches_remain(self):
        a,b,c=row('a',mode='방문'),row('b',mode='온라인'),row('c',gov='other')
        self.assertEqual(registry_duplicates([a,b,c],lambda x:False),{})
        self.assertEqual(scoped_entries([a,b],lambda r:r['official_url_hint']),{'a':'route','b':'route'})
        self.assertEqual(scoped_entries([a,c],lambda r:r['official_url_hint']),{'a':'branch','c':'branch'})

    def test_different_conditions_and_priced_rows_preserved(self):
        a,b=row('a',price=True),row('b',price=True)
        self.assertEqual(registry_duplicates([a,b],lambda x:bool(x['prices']['5'])),{})
        a['foreign']='yes'
        b['foreign']='no'
        self.assertEqual(registry_duplicates([a,b],lambda x:False),{})

    def test_unknown_route_not_equivalent_to_explicit_mode(self):
        a,b=row('a'),row('b',mode='온라인')
        self.assertEqual(registry_duplicates([a,b],lambda x:False),{})
