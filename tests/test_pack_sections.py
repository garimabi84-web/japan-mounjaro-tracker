import unittest
from bs4 import BeautifulSoup
from linked_tariffs import card_rates, checked_totals, detailed_rows, labelled_lists, grid
from price_integrity import trusted

URL='https://example.org/menu'


def parse(html,reader=card_rates):
    doc=BeautifulSoup(html,'html.parser')
    offers=reader(doc,URL)
    result={}
    for e in offers:
        d=e['dose']
        row=dict(prices={d:e['equivalent_12']},price_evidence={d:e},price_integrity='strict_v2')
        if not trusted(row,d):
            raise AssertionError(e)
        result[d]=e['equivalent_12']
    return result


class PackSections(unittest.TestCase):
    def test_shared_and_changed(self):
        rows='<p>マンジャロ 1ヶ月分(4本)</p><div>5mg 20,000円</div><div>10mg 35,000円</div>'
        self.assertEqual(parse(rows),{'5':60000,'10':105000})
        self.assertEqual(parse(rows.replace('20,000','24,000'))['5'],72000)
        for bad in [rows.replace('4本','2本'),rows.replace('10mg','5mg'),
                    rows.replace('10mg','他院 10mg'),rows.replace('5mg','初回5mg'),
                    '<h2>保険診療</h2>'+rows, '<section style="display:none">'+rows+'</section>']:
            self.assertFalse(parse(bad))

    def test_two_axes(self):
        rows='<h5>マンジャロ</h5><hr><p><table><tr><td rowspan="2">4本</td><td>5mg</td><td>10mg</td></tr><tr><td>23,000円</td><td>37,000円</td></tr></table></p>'
        self.assertEqual(parse(rows),{'5':69000,'10':111000})
        self.assertFalse(parse(rows.replace('<td>23,000円</td>','')))
        self.assertFalse(parse(rows.replace('10mg','5mg')))
        self.assertFalse(parse(rows.replace('<hr>','<hr>ゼップバウンド')))

    def test_cross_checks(self):
        rows='<table><tr><td>・マンジャロ 5mgX2本 =12,000円(税込み) 1本あたり6,000円(税込み)</td></tr></table>'
        self.assertEqual(parse(rows,checked_totals),{'5':72000})
        self.assertFalse(parse(rows.replace('6,000','7,000'),checked_totals))
        dl='<dl><dt>マンジャロ皮下注5mg (1本5,000円)</dt><dd>1ヶ月分(4本) 20,000円(税込)</dd></dl>'
        self.assertEqual(parse(dl,checked_totals),{'5':60000})
        self.assertFalse(parse(dl.replace('20,000','21,000'),checked_totals))

    def test_tax_and_period(self):
        def read(doc,url):
            return detailed_rows(grid(doc.table),'マンジャロ',url)
        html='<table><tr><th>容量・本数</th><th>価格</th></tr><tr><td>5mg×4本</td><td>21,000円/月(税込23,100円)</td></tr></table>'
        self.assertEqual(parse(html,read),{'5':69300})
        self.assertFalse(parse(html.replace('/月','/週'),read))
        self.assertFalse(parse(html.replace('23,100','23,900'),read))

    def test_scope_stops(self):
        html='<p>マンジャロの価格</p><p>5.0mg1 本:6500円(税込)</p><p>ゼップバウンド</p><p>10mg1 本:8000円(税込)</p>'
        self.assertEqual(parse(html,labelled_lists),{'5':78000})
        self.assertFalse(parse(html.replace('の価格','の価格 初回限定'),labelled_lists))
