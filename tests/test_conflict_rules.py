import unittest
from bs4 import BeautifulSoup
from conflict_rules import exact_rows,external_review
from conflict_recheck import consolidate
from linked_tariffs import text
from price_integrity import trusted
from price_layouts import evidence

URL='https://clinic.example/price'
DAY='2026-12-13'


def table(*rows):
    return '<table>'+''.join('<tr>'+''.join('<td>'+v+'</td>' for v in row)+'</tr>' for row in rows)+'</table>'


class ConflictTests(unittest.TestCase):
    def amounts(self,html):
        doc=BeautifulSoup(html,'html.parser')
        entries=list(exact_rows(doc,URL,DAY,text(doc)))
        for e in entries:
            d=e['dose']
            self.assertTrue(trusted(dict(prices={d:e['equivalent_12']},price_evidence={d:e},
                                        price_integrity='strict_v2'),d))
        return [e['equivalent_12'] for e in entries]

    def test_parallel(self):
        h=table(['マンジャロ5mg4本 4週間分 マンジャロ10mg4本 4週間分','21000円 42000円'])
        self.assertEqual(self.amounts(h),[63000,126000])
        self.assertEqual(self.amounts(h.replace('42000','45000')),[63000,135000])
        self.assertFalse(self.amounts(h.replace('42000円','')))

    def test_tax(self):
        h='<h2>マンジャロ</h2>'+table(['内容','本数','税別','税込'],['5mg','1か月分(4本)','20,000円','22,000円'])
        self.assertEqual(self.amounts(h),[66000])
        self.assertEqual(self.amounts(h.replace('20,000','30,000').replace('22,000','33,000')),[99000])
        self.assertFalse(self.amounts(h.replace('税込','別料金')))

    def test_delta(self):
        h='適用期間 2026年12月1日〜2027年1月1日'+table(['項目','今の料金','新しい料金','値下げ額'],
                                           ['マンジャロ 5mg 4本/4週間分','30,000円','25,000円','−5,000円'])
        self.assertEqual(self.amounts(h),[75000])
        self.assertEqual(self.amounts(h.replace('30,000','31,000').replace('25,000','26,000')),[78000])
        self.assertFalse(self.amounts(h.replace('2027','2025')))
        self.assertFalse(self.amounts(h.replace('−5,000','−4,000')))

    def test_comparison(self):
        h='<title>マンジャロ おすすめクリニック</title><p>クリニック名 A クリニック名 B</p>'
        self.assertTrue(external_review(BeautifulSoup(h,'html.parser')))
        self.assertFalse(external_review(BeautifulSoup(h.replace('おすすめ',''),'html.parser')))

    def test_pack(self):
        h=table(['용량','1펜','4펜','8펜 2개월분','12펜 3개월분'],
                ['5mg','6,000엔','24,000엔','46,000엔','60,000엔 1펜당 5,000엔'])
        h=h.replace('<table>','<table><caption>마운자로 새 요금표 (세금 포함) 2026년 11월 1일</caption>')
        self.assertEqual(self.amounts(h),[60000])
        self.assertFalse(self.amounts(h.replace('5,000','6,000')))
        self.assertFalse(self.amounts(h.replace('2026','2027')))

    def test_alias(self):
        reg=dict(id='ref',url=URL,address='building A')
        a=dict(id='one',mhlw_id='ref',discovery='national',price_conflicts={'5':{'sources':[evidence('5',4,28000,'5mg 4本 28000円',URL)]}},
               official_identity_audit={'status':'confirmed','candidate_url':URL,'registry':reg})
        b=dict(a,id='two',discovery='auto')
        self.assertFalse(consolidate({'clinics':[a,dict(b,mode='방문')]},DAY))
        self.assertFalse(consolidate({'clinics':[a,dict(b,mhlw_id='other')]},DAY))
        self.assertEqual(consolidate({'clinics':[a,b]},DAY),{'two':'one'})
