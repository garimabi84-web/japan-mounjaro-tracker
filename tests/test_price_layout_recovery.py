import unittest
from price_integrity import trusted
from price_engine_v2 import quantity
from website_prices import read_prices
from tracker_scan import price_diagnosis
from price_layouts import yen

def extract(html,shared=False):
    prices,proof,_=read_prices(html,'https://clinic.example/prices','2026-12-12','방문',shared)
    row=dict(prices=prices,price_evidence=proof,price_integrity='strict_v2')
    return {d:p for d,p in prices.items() if trusted(row,d)}

class PriceRecovery(unittest.TestCase):
    def test_month_and_pens(self):
        self.assertEqual(quantity('4펜(1개월분)')[0],4)
        self.assertIsNone(quantity('4펜(2개월분)')[0])
        html='<table><tr><td>마운자로 5mg 4펜(1개월분)</td><td>23,100円</td></tr></table>'
        self.assertEqual(extract(html),{'5':69300})
        self.assertFalse(extract(html.replace('1개월','2개월')))
        self.assertIsNone(yen(',円'))

    def test_mixed_rows(self):
        html="""<p>対面診療でもオンライン診療でもどちらでも対応可能です。</p>
        <table><tr><th>種類</th><th>備考</th><th colspan="2">料金</th></tr>
        <tr><td>マンジャロ10.0mg</td><td>受注発注</td><td>1ヵ月分<br>4キット</td><td>28,200円</td></tr>
        <tr><td>リベルサス5mg</td><td></td><td>4キット</td><td>7,000円</td></tr></table>"""
        self.assertEqual(extract(html),{'10':84600})
        self.assertFalse(extract(html,True))
        self.assertFalse(extract(html.replace('4キット','8キット')))

    def test_bounded_footer(self):
        html="""<p>表示価格はすべて税込で、4本（4週分）あたりの金額です。</p>
        <table><tr><th>用量</th><th>料金（税込）</th></tr><tr><td>5mg</td><td>17,800円</td></tr></table>
        <p>※使う薬剤は、マンジャロ（チルゼパチド）です。</p>"""
        self.assertEqual(extract(html),{'5':53400})
        self.assertFalse(extract(html.replace('4週','8週')))
        self.assertFalse(extract(html.replace('マンジャロ','ウゴービ')))
        self.assertFalse(extract(html.replace('<table>','<table hidden>')))

    def test_separate_pack_totals(self):
        html="""<article><h1>마운자로 가격</h1><h2>용량별 가격(4개·8개·12개)</h2>
        <ul><li><strong>7.5mg:</strong> 4개 32,000엔 / 8개 60,000엔 / 12개 81,000엔</li></ul></article>"""
        self.assertEqual(extract(html),{'7.5':81000})
        self.assertFalse(extract(html.replace('용량별','1개당')))
        self.assertFalse(extract(html.replace('12개 81','8개 81')))
        self.assertFalse(extract(html.replace('마운자로','위고비')))
        self.assertFalse(extract(html.replace('<ul>','<ul style="display:none">')))

    def test_rejection_diagnostic(self):
        self.assertIn('검증 실패',price_diagnosis([({'5':1},{},{})],[])[1])

    def test_month_in_price_cell(self):
        html="""<table><tr><th>マンジャロ</th><td>2.5mg 1ヶ月分(4本) ¥18,300 (税込)</td></tr>
        <tr><th>ウゴービ</th><td>5mg 1ヶ月分(4本) ¥33,000 (税込)</td></tr></table>"""
        self.assertEqual(extract(html),{'2.5':54900})
        self.assertFalse(extract(html.replace('4本','8本')))
        self.assertFalse(extract(html.replace('税込','税抜')))

    def test_scoped_month_table(self):
        html="""<h4>マンジャロ費用</h4><table><tr><th>項目</th><th>費用</th></tr>
        <tr><td>5mg×4本 1か月分</td><td>24,300円(税込)</td></tr>
        <tr><td>マンジャロ 10mg(1ヶ月分4本:週1回注射)</td><td>31,700円(税込)</td></tr></table>"""
        self.assertEqual(extract(html),{'5':72900,'10':95100})
        self.assertFalse(extract(html.replace('マンジャロ費用','ウゴービ費用')))
