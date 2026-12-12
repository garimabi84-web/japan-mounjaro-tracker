import unittest
from bs4 import BeautifulSoup
from comparable_packs import checked_units
from price_integrity import trusted


class CheckedUnits(unittest.TestCase):
    def parse(self,html):
        doc=BeautifulSoup(html,'html.parser')
        found=list(checked_units(doc,'https://clinic.example/fees'))
        for e in found:
            d=e['dose']
            self.assertTrue(trusted(dict(prices={d:e['equivalent_12']},price_evidence={d:e},
                                         price_integrity='strict_v2'),d))
        return [e['equivalent_12'] for e in found]

    def test_pretax_bundle(self):
        html='<h3>費用</h3><dl><dt>マンジャロ 5mg</dt><dd>1本 8,000 円(税抜) 4本 30,000 円(税抜)</dd></dl>'
        self.assertEqual(self.parse(html),[99000])
        self.assertEqual(self.parse(html.replace('30,000','29,000')),[95700])
        for edit in ('初回限定','2本','1ヶ月あたり'):
            self.assertFalse(self.parse(html.replace('4本',edit)))

    def test_local_section(self):
        html=('<h2>マンジャロ</h2><div><h3>価格(税別)</h3><p>※2本単位での販売となります。</p>'
              '<table><tr><th>用量</th><th>料金(1本あたり)</th></tr>'
              '<tr><td>5mg</td><td>6,000円</td></tr></table><p>※マンジャロは</p></div>')
        self.assertEqual(self.parse(html),[79200])
        self.assertEqual(self.parse(html.replace('6,000','6,500')),[85800])
        self.assertFalse(self.parse(html.replace('1本','2本')))
        self.assertFalse(self.parse(html.replace('マンジャロ','ウゴービ',1)))

    def test_endpoints(self):
        html=('<h3>料金(税込)</h3><table><tr><td>マンジャロ 5mg</td>'
              '<td>1か月分(4本入り) 20,000円〜12ヶ月分(48本入り) 240,000円</td></tr></table>')
        self.assertEqual(self.parse(html),[60000])
        self.assertEqual(self.parse(html.replace('20,000','21,000').replace('240,000','252,000')),[63000])
        self.assertFalse(self.parse(html.replace('240,000','230,000')))
        self.assertFalse(self.parse(html.replace('48本','24本')))

    def test_independent_pen(self):
        html='<p>GLP-1皮下注射(マンジャロ)5mg 1本6,000円(税込)1か月2,4000円※別途自己注射の指導料あり</p>'
        self.assertEqual(self.parse(html),[72000])
        self.assertEqual(self.parse(html.replace('6,000','6,500').replace('2,4000','26,000')),[78000])
        self.assertFalse(self.parse(html.replace('6,000','6,500')))
        self.assertFalse(self.parse(html.replace('1本','初回1本')))
