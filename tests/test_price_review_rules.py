import unittest
from bs4 import BeautifulSoup
from price_review_rules import image_proof, pair_choice, reconcile
from review_schedule import tier,due,offer_hint

DATE='2026-12-12'
URL='https://sample.example/fees'

class ReviewTests(unittest.TestCase):
    def test_exclusion_and_recovery(self):
        for status,code in [('checked','navigation_incomplete'),('error','collection_unconfirmed')]:
            r=dict(id='fixture',website_collection=dict(status=status,checked_at=DATE),price_review_code=code)
            self.assertEqual(tier(r),'archive')
            self.assertFalse(due(r,'2027-01-01'))
            for old in [dict(price_history=[{'prices':{'5':100}}]),dict(last_checked_prices={'5':100})]:
                with_history=dict(r,**old)
                self.assertEqual(tier(with_history),'weekly')
                self.assertFalse(due(with_history,'2026-12-18'))
                self.assertTrue(due(with_history,'2026-12-19'))
            self.assertTrue(offer_hint(r,URL,DATE,product=True))
            self.assertTrue(due(r,DATE))
        self.assertEqual(tier(dict(r,prices={'5':100})),'normal')
        self.assertEqual(tier(dict(r,price_review_code='table_format_unconfirmed')),'normal')

    def test_revised_date(self):
        old=dict(pens=1,quote='5mg | 3月1日まで | 5,500円')
        new=dict(pens=1,quote='5mg | 3月2日以降 | 6,500円')
        announcement='2026年3月2日 マンジャロの価格を改定 1本あたり'
        self.assertIsNone(pair_choice([old,new],announcement,'2026-03-01'))
        self.assertIsNone(pair_choice([old,new],'',DATE))
        self.assertEqual(pair_choice([new,old],announcement,DATE)['source_date'],'2026-03-02')

    def test_separate_fees(self):
        total=dict(pens=4,quote='支払い総額(再診料1,100円含む・税込)',raw_yen=21100)
        drug=dict(pens=4,quote='お薬代(税込)',raw_yen=20000)
        self.assertEqual(pair_choice([total,drug],'',DATE)['raw_yen'],20000)
        self.assertIsNone(pair_choice([dict(total,raw_yen=23000),drug],'',DATE))

    def test_tax_pair_and_comparison(self):
        proof=dict(raw_yen=20000,pens=4,quote='5mg 4本 ¥20,000')
        for label,expected in [('税込',66000),('再診',60000)]:
            doc=BeautifulSoup('マンジャロ5mg 4本 ¥20,000 ('+label+'¥22,000)','html.parser')
            self.assertEqual(reconcile({'5':60000},{'5':proof},{},doc,DATE)[0]['5'],expected)
        doc=BeautifulSoup('<title>マンジャロ おすすめクリニック7選</title>','html.parser')
        self.assertFalse(reconcile({'5':60000},{'5':proof},{},doc,DATE)[0])

    def test_ocr_needs_consensus_and_unambiguous_units(self):
        line='マンジャロ 5mg 1本 5,500円'
        def asset(a,b):
            return dict(status='price_text_candidate',url=URL,excerpts=[a,b])
        ok=asset(line,line)
        self.assertEqual(image_proof([ok],DATE)['5']['equivalent_12'],66000)
        self.assertFalse(image_proof([ok,ok],DATE))
        for b in [line.replace('5,500','5,600'),line.replace('1本','1箱'),line+' 本院限定',line+' 初回']:
            self.assertFalse(image_proof([asset(line,b)],DATE))

    def test_course_count_not_pen_count(self):
        entries=[dict(pens=1,quote=f'マンジャロ5mg({n}週間分) | 1回 | ¥{n*10000}',equivalent_12=n*120000) for n in (2,4)]
        diag=dict(conflicts=['5'],conflict_evidence={'5':entries},conflict_prices={'5':[240000,480000]})
        p,_,d=reconcile({},{},diag,BeautifulSoup('','html.parser'),DATE)
        self.assertFalse(p)
        self.assertFalse(d['conflicts'])
        self.assertEqual(d['reason'],'price_evidence_unresolved')
