import unittest
from bs4 import BeautifulSoup
from comparable_packs import comparable_offers
from contact_review import inspect_screened
from review_schedule import due,tier
from website_prices import read_prices

URL='https://clinic.example/'
AT='2026-12-12'


def offers(html):
    return list(comparable_offers(BeautifulSoup(html,'html.parser'),URL,AT))


class ComparableTests(unittest.TestCase):
    def test_bulk_only(self):
        html="""<title>マンジャロ(料金)</title><h2>料金プラン</h2>
        <table><tr><th>購入プラン</th><th>5mg</th></tr>
        <tr><td>定期便</td><td>12,000円</td></tr>
        <tr><th colspan="2">単回購入</th></tr>
        <tr><td>単回購入 1箱 (2本入)</td><td>15,000円</td></tr>
        <tr><td>まとめ買い 6箱セット (12本入)</td><td>82,000円</td></tr></table>
        <div style="display:none"><table><tr><td>5mg</td><td>1,000円</td></tr></table></div>"""
        self.assertEqual(read_prices(html,URL,AT)[0],{'5':82000})
        self.assertEqual(offers(html.replace('82,000','83,000'))[0]['raw_yen'],83000)
        self.assertFalse(offers(html.replace('12本入','24本入')))
        self.assertFalse(offers(html.replace('単回購入','定期便')))
        self.assertFalse(offers(html.replace('<table>','<table hidden>')))

    def test_rounded_monthly_price(self):
        html="""<title>マンジャロ|料金</title><div><div><table>
        <tr><td>容量</td><td>1ヶ月分</td><td>2ヶ月分</td><td>3ヶ月分</td></tr>
        <tr><td>5mg</td><td>22,000円</td><td>43,000円</td><td>61,000円 (1ヶ月あたり20,400円)</td></tr>
        </table></div>百円単位で切り上げ</div>"""
        self.assertEqual(offers(html)[0]['equivalent_12'],61000)
        self.assertFalse(offers(html.replace('百円単位で切り上げ','')))
        self.assertFalse(offers(html.replace('20,400','20,500')))
        self.assertFalse(offers(html.replace('マンジャロ','ゼップバウンド')))

    def test_pack_and_visit_are_distinct(self):
        html="""<table><tr><th>施術内容/回数</th><th>1回</th></tr>
        <tr><td>マンジャロ5mg(2週間分)</td><td>¥14,000</td></tr>
        <tr><td>マンジャロ5mg(4週間分)</td><td>¥26,000</td></tr></table>"""
        self.assertEqual(read_prices(html,URL,AT)[0],{'5':78000})
        self.assertFalse(offers(html.replace('4週間分','期間限定')))

    def test_minimum_purchase(self):
        html="""<table><tr><th>薬品名</th><th>料金</th><th>備考</th></tr>
        <tr><td>マンジャロ 5mg</td><td>1本 ¥7,500</td><td>※ 2本 1セット(¥15,000)〜</td></tr></table>"""
        self.assertEqual(offers(html)[0]['equivalent_12'],90000)
        self.assertFalse(offers(html.replace('15,000','14,000')))

    def test_foreign_contacts_and_archive(self):
        row=dict(id='sample',website_collection=dict(url=URL,checked_at=AT,status='checked'),
                 price_review_code='table_format_unconfirmed')
        def check(html):
            row['contact_review']=inspect_screened([(URL,None,BeautifulSoup(html,'html.parser'))],AT,URL,AT)
            return tier(row)
        self.assertEqual(check('マンジャロ <a href="https://lin.ee/sample">LINE 予約</a>'),'archive')
        self.assertFalse(due(row,AT))
        self.assertEqual(check('If you are not Japanese, please contact us via LINE or email.'),'inquiry')
        self.assertTrue(due(row,AT))
        self.assertEqual(check('카카오톡 · LINE 문의'),'inquiry')
        self.assertEqual(check('카카오톡 문의 불가 · 기존 환자 전용'),'archive')
        self.assertEqual(tier(dict(row,prices={'5':120000})),'normal')
        row['website_collection']['checked_at']='2026-12-13'
        self.assertEqual(tier(row),'normal')
