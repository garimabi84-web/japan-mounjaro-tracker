import unittest
from bs4 import BeautifulSoup
from contact_review import inspect, additional, channel, target
from product_evidence_policy import quarantine_products
from review_schedule import due, tier, offer_hint

AT='2026-12-12T10:00:00+09:00'
URL='https://fixture.example/'
def record(text,code='price_not_found'):
    doc=BeautifulSoup(text,'html.parser')
    wc=dict(checked_at=AT,status='checked',url=URL,price_review_code=code,pages_checked=3,
            extra_navigation_checked=2,navigation_truncated=False,image_candidates_truncated=False)
    return dict(id='test',prices={},identity_verified=True,verified_source_host='fixture.example',
                website_collection=wc,price_review_code=code,contact_review=inspect([(URL,text,doc)],AT))


class ContactReviewTests(unittest.TestCase):
    def test_domestic_or_unrelated(self):
        for text in ['マンジャロ 한국어 <a href="https://lin.ee/test">LINE予約</a>',
                     'マンジャロ 受付終了 17時','한국어 내시경 예약 페이지']:
            row=record(text)
            self.assertEqual(tier(row),'archive')
            self.assertFalse(due(row,AT))
            self.assertTrue(offer_hint(row,URL+'new',AT,product=True))
            self.assertTrue(due(row,AT))

    def test_foreign_routes(self):
        for text in ['마운자로 일본 체류 중이신 분 온라인 진료 예약',
                     'マンジャロ <a href="https://lin.ee/test">한국어 상담</a>',
                     'マンジャロ <a href="https://pf.kakao.com/_test">카카오톡 문의</a>']:
            row=record(text)
            self.assertEqual(tier(row),'inquiry')
            self.assertTrue(due(row,AT))
            self.assertFalse(row['prices'])

    def test_exclusions(self):
        body='마운자로 <a href="https://lin.ee/test">한국어 상담</a>'
        for warning in ['기존 환자 전용','신규 예약 중단','新規受付を終了','診察後のお問い合わせ','カカオトークでの受付を終了']:
            self.assertEqual(tier(record(body+warning)),'archive')
        for key,value in [('foreign','no'),('prescribing_state','paused')]:
            self.assertEqual(tier(dict(record(body),**{key:value})),'archive')
        for url in ['https://line.me.example.org/test','https://line.me/share/post',
                    'http://lin.ee/test','https://fake@pf.kakao.com/a']:
            self.assertFalse(channel(url))

    def test_incomplete_and_stale(self):
        for key,value in [('page_errors',[{}]),('image_candidates',[{}]),('navigation_truncated',True)]:
            item=record('マンジャロ')
            item['website_collection'][key]=value
            self.assertEqual(tier(item),'weekly')
            self.assertFalse(due(item,AT))
        item=record('마운자로 한국어 상담')
        for change in [dict(prices={'5':100}),dict(price_review_code='table_format_unconfirmed'),
                       dict(price_conflicts={'5':{}}),dict(website_collection={'status':'error'})]:
            self.assertFalse(target(dict(item,**change)))
        item['website_collection']['checked_at']='next'
        self.assertEqual(tier(item),'normal')

    def test_history_and_archive(self):
        item=record('<a href="https://lin.ee/test">한국어 상담</a>','product_not_found')
        self.assertEqual(tier(item),'weekly')
        item['price_history']=[{'prices':{'5':100}}]
        self.assertEqual(tier(item),'recovery')
        self.assertEqual(quarantine_products({'clinics':[item]},AT),0)
        archived=record('診療案内','product_not_found')
        self.assertEqual(tier(archived),'archive')
        self.assertEqual(quarantine_products({'clinics':[archived]},AT),0)

    def test_only_local_navigation(self):
        doc=BeautifulSoup('<a href="/ko/">한국어</a><a href="https://elsewhere.example/contact">contact</a>','html.parser')
        self.assertEqual(additional([(URL,'',doc)],'fixture.example'),[URL+'ko/'])
