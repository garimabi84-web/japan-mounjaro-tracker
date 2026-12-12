import unittest
from bs4 import BeautifulSoup
from conditional_tariffs import conditional_offers
from price_integrity import trusted
from website_prices import read_prices

URL='https://clinic.example/fees'
AT='2026-12-12'


def offers(html, at=AT):
    return list(conditional_offers(BeautifulSoup(html,'html.parser'),URL,at))


class ConditionalTariffs(unittest.TestCase):
    def test_merged_headers_and_intro(self):
        html="""<h2>マンジャロ</h2><table>
        <tr><th rowspan="2">項目</th><th colspan="2">定期配送価格</th><th>単回 購入</th></tr>
        <tr><td>1ヶ月</td><td>3ヶ月</td><td>1ヶ月</td></tr>
        <tr><td>【初月キャンペーン】マンジャロ 5mg</td><td>1,000円</td><td>2,000円</td><td>3,000円</td></tr>
        <tr><td>マンジャロ 5mg</td><td>19,000円</td><td>51,000円</td><td>22,000円</td></tr></table>"""
        self.assertEqual([e['equivalent_12'] for e in offers(html)],[66000])
        self.assertEqual(offers(html.replace('22,000','24,000'))[0]['equivalent_12'],72000)
        for altered in [html.replace('単回 購入','定期配送価格'),html.replace('22,000円',''),
                        html.replace('22,000円','22,000円〜'),html.replace('<table>','<table hidden>')]:
            self.assertFalse(offers(altered))
        prices,proof,_=read_prices(html,URL,AT)
        self.assertEqual(prices,{'5':66000})
        self.assertTrue(trusted(dict(prices=prices,price_evidence=proof,price_integrity='strict_v2'),'5'))

    def test_revision_date(self):
        html="""<article><p>2026年9月1日より、マンジャロの価格を改定しました。</p>
        <p>■マンジャロ1ヵ月 新料金(税込)</p><table><tr><th>用量</th><th>変更前</th><th>変更後</th></tr>
        <tr><td>5mg</td><td>19,000円</td><td>22,000円</td></tr></table></article>"""
        self.assertFalse(offers(html,'2026-08-31'))
        self.assertEqual(offers(html,'2026-09-01')[0]['raw_yen'],22000)
        self.assertEqual(offers(html.replace('22,000','16,000'))[0]['raw_yen'],16000)
        self.assertFalse(offers(html.replace('9月1日','2月30日')))
        self.assertFalse(offers(html.replace('変更後','変更前')))
        self.assertFalse(read_prices(html,URL,'2026-08-31')[0])

    def test_announcement_boundary(self):
        html='<article><p>【新料金】(2026年9月21日~)</p><p>マンジャロ5mg 4本:28,000円(税込)→ 21,000円(税込)</p><p>別の案内</p><p>マンジャロ10mg 4本:35,000円→32,000円</p></article>'
        self.assertEqual([x['raw_yen'] for x in offers(html)],[21000])
        self.assertFalse(offers(html,'2026-08-31'))
        self.assertFalse(offers(html.replace('21,000','2,1000')))
        self.assertFalse(read_prices(html,URL,'2026-08-31')[0])

    def test_plan_and_unit(self):
        html='<div>マンジャロ5mg</div><table><tr><th>定期配送</th><td>15,000円</td></tr><tr><th>1ヵ月(4本)</th><td>20,000円 (5,000円/本)</td></tr></table>'
        self.assertEqual(offers(html)[0]['equivalent_12'],60000)
        self.assertFalse(offers(html.replace('5,000円/本','4,000円/本')))
        self.assertFalse(offers(html.replace('1ヵ月','定期1ヵ月')))

    def test_campaign_price_does_not_replace_regular_price(self):
        html='<li>マンジャロ 5mg 今なら 3,000円 通常価格 1本あたり 6,000円 (税込) 1ヶ月分4本24,000円</li>'
        self.assertEqual(offers(html)[0]['equivalent_12'],72000)
        self.assertFalse(offers(html.replace('24,000','25,000')))
        self.assertFalse(offers(html.replace('通常価格','初月価格')))

    def test_membership_and_first_visit(self):
        html='<div><h2>マンジャロ5mg</h2><p>1本 6,000円(税込)/ 初回 4本 17,000円(税込)</p></div>'
        self.assertEqual([e['equivalent_12'] for e in offers(html)],[72000])
        self.assertEqual(offers(html.replace('初回 ',''))[0]['equivalent_12'],51000)
        self.assertFalse(offers(html.replace('初回','会員限定')))

    def test_inclusive_fee_and_date(self):
        html="""<dl><dt>マンジャロの値下げ</dt><dd>
        マンジャロ 5mg(1セット/2本入り):(旧)15,000円 → (新)13,000円
        ※料金は、すべて診察料・税込です。 適用開始日:2026年8月10日</dd></dl>"""
        self.assertEqual(offers(html)[0]['equivalent_12'],78000)
        self.assertIn('진찰료',offers(html)[0]['review_note'])
        self.assertFalse(offers(html,'2026-08-09'))
        self.assertFalse(offers(html.replace('適用開始日','掲載日')))

    def test_blank_cell_starts_a_new_dose(self):
        html="""<table><tr><th>単位</th><th>価格</th></tr>
        <tr><th colspan="2">マンジャロ ※1本から購入可能 マンジャロ年間定期便</th></tr>
        <tr><td colspan="2">5mg</td></tr>
        <tr><td>1本</td><td>6,000円(税込)</td></tr>
        <tr><td>4本セット</td><td>21,000円(税込) 定期:19,000円(税込)</td></tr>
        <tr><td>10mg</td><td></td></tr>
        <tr><td>4本セット</td><td>36,000円(税込) 定期:33,000円(税込)</td></tr></table>"""
        self.assertEqual([(x['dose'],x['raw_yen']) for x in offers(html)],[('5',21000),('10',36000)])
        self.assertEqual(len(offers(html.replace('10mg','他の薬'))),1)
