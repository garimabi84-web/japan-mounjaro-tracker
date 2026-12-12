import unittest
from bs4 import BeautifulSoup
from scoped_tariffs import tariff_offers
from website_prices import read_prices
from price_integrity import trusted

URL='https://example.org/fees'

def parse(html):
    offers=list(tariff_offers(BeautifulSoup(html,'html.parser'),URL))
    for e in offers:
        d=e['dose']
        assert trusted(dict(prices={d:e['equivalent_12']},price_evidence={d:e},price_integrity='strict_v2'),d)
    return [(e['dose'],e['pens'],e['raw_yen']) for e in offers]


class ScopedTariffs(unittest.TestCase):
    def test_changed_heading_and_amount(self):
        for count,amount in [(2,12800),(4,21700)]:
            html=f'<h2>マンジャロ{count}本の費用</h2><table><tr><td>5mg</td><td>{amount:,}円</td></tr></table>'
            self.assertEqual(parse(html),[('5',count,amount)])
        self.assertEqual(parse(html.replace('4本','')),[])

    def test_pack_total_cross_check(self):
        html='<table><tr><th>マンジャロ</th><th>2本(1箱)</th><th>4本(1か月分)</th></tr><tr><td>10mg</td><td>12,400円 1本あたり 6,200円</td><td>23,200円(5,800円/本)</td></tr></table>'
        self.assertEqual(parse(html),[('10',2,12400),('10',4,23200)])
        self.assertEqual(parse(html.replace('5,800','5,900')),[('10',2,12400)])
        self.assertEqual(parse(html.replace('4本','8本')),[('10',2,12400)])

    def test_multiple_packs_and_tax(self):
        html='<dl><dt>マンジャロ10mg</dt><dd>2本 12,000円(税込13,200円) 4本 22,000円(税込24,200円)</dd></dl>'
        self.assertEqual(parse(html),[('10',2,13200),('10',4,24200)])
        self.assertEqual(parse(html.replace('24,200','25,200')),[])
        prices,ev,_=read_prices(html,URL,'2026-12-12')
        self.assertEqual(prices,{'10':72600})
        self.assertEqual(ev['10']['pens'],4)

    def test_explicit_series(self):
        html='<dl><dt>マンジャロ(2本入)</dt><dd>2.5mg:8,700円 5mg:14,300円</dd><dt>リベルサス</dt><dd>10mg:5,000円</dd></dl>'
        self.assertEqual(parse(html),[('2.5',2,8700),('5',2,14300)])

    def test_ambiguous_rows(self):
        for label in ('初回4本','4本(2ヶ月分)','4本限定','4本 3割負担','4本 送料','4本 薬価','2箱','4本 他院','4本 定期'):
            with self.subTest(label=label):
                self.assertEqual(parse(f'<p>マンジャロ5mg {label} 23,100円</p>'),[])
        for amount in ('約23,100円','23,100円〜','23,100円 5,600円','23,100円/月','2,3100円','23,100円/本'):
            self.assertEqual(parse(f'<p>マンジャロ5mg 4本 {amount}</p>'),[])

    def test_context_isolation(self):
        row='<table><tr><td>10mg</td><td>4本</td><td>33,000円</td></tr></table>'
        for title in ('マンジャロ 初回','マンジャロ 1本','マンジャロとリベルサス','他院のマンジャロ','薬価'):
            self.assertEqual(parse(f'<h3>{title}</h3>'+row),[])
        self.assertEqual(parse('<h3>マンジャロ</h3><div style="display:none">'+row+'</div>'),[])
        self.assertEqual(parse('<h3>マンジャロ</h3><h4>リベルサス</h4>'+row),[])

    def test_example_not_a_tariff(self):
        html='<dl><dt>マンジャロ</dt><dd>5mg1本:9,400円/10mg1本:12,400円 (処方例)5mg 4本 31,000円</dd></dl>'
        self.assertEqual(parse(html),[('5',1,9400),('10',1,12400)])
