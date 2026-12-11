import unittest
from bs4 import BeautifulSoup
from multilingual_pack_tables import multilingual_pack_offers
from website_prices import read_prices

URL='https://example.org/fees'

def offers(html):
    return list(multilingual_pack_offers(BeautifulSoup(html,'html.parser'),URL))

class MultilingualPackTables(unittest.TestCase):
    def test_merged_header(self):
        html='<h2>Mounjaro</h2><table><tr><th rowspan="2">Dose</th><th colspan="2">Price (tax included)</th></tr><tr><th>4 pens</th><th>12 pens</th></tr><tr><td>10 mg</td><td>JPY 32000</td><td>JPY 90000</td></tr></table>'
        self.assertEqual([(e['pens'],e['equivalent_12']) for e in offers(html)],[(4,96000),(12,90000)])
        prices,proof,diag=read_prices(html,URL,'2026-12-11')
        self.assertEqual(prices.get('10'),90000)
    def test_korean_period_and_pens(self):
        html='<table><tr><th>제품</th><th>3개월분 (12펜) 가격</th></tr><tr><td>마운자로 7.5 mg</td><td>84,000엔</td></tr></table>'
        self.assertEqual(offers(html)[0]['equivalent_12'],84000)
    def test_ambiguous_and_non_drug(self):
        for header in ('3 months','3 months (4 pens)','4 pens shipping','4 pens monthly','4 pens discount','4 pens tax excluded'):
            with self.subTest(header=header):
                html=f'<h2>Mounjaro</h2><table><tr><th>Dose</th><th>{header}</th></tr><tr><td>10 mg</td><td>JPY 32000</td></tr></table>'
                self.assertEqual(offers(html),[])
    def test_mixed_and_hidden(self):
        mixed='<h2>Mounjaro</h2><table><tr><th>Dose</th><th>4 pens</th></tr><tr><td>10 mg</td><td>JPY 32000</td></tr><tr><td>Wegovy 5 mg</td><td>JPY 30000</td></tr></table>'
        self.assertEqual(offers(mixed),[])
        hidden='<div style="display: none"><h2>Mounjaro</h2><table><tr><th>Dose</th><th>4 pens</th></tr><tr><td>10 mg</td><td>JPY 32000</td></tr></table></div>'
        self.assertEqual(offers(hidden),[])
    def test_no_currency_or_product(self):
        for h,amount in [('Mounjaro','32000'),('Price','JPY 32000')]:
            self.assertEqual(offers(f'<h2>{h}</h2><table><tr><th>Dose</th><th>4 pens</th></tr><tr><td>10 mg</td><td>{amount}</td></tr></table>'),[])

    def test_public_evidence(self):
        from price_integrity import trusted
        ev=offers('<h2>Mounjaro</h2><table><tr><th>Dose</th><th>12 pens</th></tr><tr><td>10 mg</td><td>JPY 90000</td></tr></table>')[0]
        row={'prices':{'10':90000},'price_evidence':{'10':ev},'price_integrity':'strict_v2'}
        self.assertTrue(trusted(row,'10'))
        ev['quote']=ev['quote'].replace('12 pens','4 pens')
        self.assertFalse(trusted(row,'10'))

    def test_pdf_section_boundaries(self):
        from price_assets import pdf_lines_html
        rows=['マンジャロ 料金表','5mg 4本 20,000円','別の治療','10mg 4本 30,000円']
        result=pdf_lines_html(rows)
        self.assertEqual(len(result),1)
        self.assertIn('マンジャロ',result[0])
        self.assertIn('20,000円',result[0])
