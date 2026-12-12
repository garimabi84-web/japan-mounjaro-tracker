import json
import unittest
from pathlib import Path
from unittest.mock import patch

import requests
from bs4 import BeautifulSoup

from clinic_notices import record_x
from discover import merge_into_catalog, fetch_yahoo
from observations import facts_in_text, project_conditions, replace_web_facts
from price_integrity import published_price
from tracker_scan import queue, run
from x_image_ocr import consensus_offers

URL='https://clinic.example/price'
DAY='2026-12-01T09:00:00+09:00'
NEXT='2026-12-02T09:00:00+09:00'

class ClinicTests(unittest.TestCase):
    def setUp(self):
        self.row={'id':'fixture','name':'Example Clinic','status':'active','prices':{},
                  'official_url_hint':URL,'identity_verified':True,'discovery':'national'}

    def check(self,body,at=DAY):
        content=('<h1>Example Clinic</h1><h2>マンジャロ</h2>'+body).encode()
        page=URL,content,BeautifulSoup(content,'html.parser',from_encoding='utf-8')
        with patch('tracker_scan.fetch_page',return_value=page), patch('tracker_scan.sitemap_links',return_value=[]):
            return run([self.row],[self.row],at)[0]

    def test_price_changes_and_outage(self):
        body='<p>マンジャロ 5mg 4本 20,000円</p>'
        self.check(body)
        self.assertEqual(published_price(self.row,'5'),60000)
        self.check(body.replace('20,000','24,000'),NEXT)
        self.assertEqual(published_price(self.row,'5'),72000)
        self.assertEqual(self.row['price_history'][-1]['fields']['prices']['5'],60000)
        count=len(self.row['price_history'])
        self.check(body.replace('20,000','24,000'),NEXT)
        self.assertEqual(len(self.row['price_history']),count)
        with patch('tracker_scan.fetch_page',side_effect=requests.Timeout('timeout')):
            report=run([self.row],[self.row],NEXT)[0]
        self.assertEqual(report['status'],'error')
        self.assertEqual(self.row['status'],'active')
        self.assertIsNone(published_price(self.row,'5'))
        self.assertEqual(self.row['last_checked_prices']['5'],72000)
        self.check('<p>お問い合わせください</p>',NEXT)
        self.assertIsNone(published_price(self.row,'5'))
        self.assertEqual(self.row['status'],'active')

    def test_changed_conditions_and_receipt_links(self):
        self.check('<p>マンジャロの供給を停止</p><p>マンジャロの新規予約は休止</p><p>マンジャロ 初診料 2,300円</p><a href="/book">WEB予約</a>')
        self.assertEqual(self.row['prescribing_state'],'paused')
        self.assertIn('2,300',self.row['fees'])
        self.assertTrue(self.row['booking_url'].endswith('/book'))
        self.check('<p>マンジャロの供給を再開</p><p>マンジャロの新規予約は受付中</p><p>マンジャロは全国配送可能</p><p>マンジャロ 外国人旅行者は対応不可</p>')
        self.assertEqual(self.row['prescribing_state'],'active')
        self.assertIn('受付中',self.row['reservation_status'])
        self.assertEqual(self.row['ship'],'yes')
        self.assertEqual(self.row['foreign'],'no')
        self.assertEqual(self.row['fees'],'')
        self.assertEqual(self.row['booking_url'],'')
        self.assertTrue(any(f.get('superseded_at') for f in self.row['condition_observations']))
        self.assertFalse(facts_in_text('マンジャロ 新規患者のみ処方停止',URL,DAY,'website'))

    def test_previous_layouts_on_an_unrelated_domain(self):
        from website_prices import read_prices
        cases=json.loads(Path(__file__).with_name('layout_cases.json').read_text())
        for index,fixture in enumerate(cases):
            with self.subTest(case=index):
                prices,proof,_=read_prices(fixture['html'],URL,fixture['date'])
                row=dict(prices=prices,price_evidence=proof,price_integrity='strict_v2')
                self.assertEqual({d:v for d,v in prices.items() if published_price(row,d)},fixture['expected'])

    def test_replaced_fields_and_parser_failure(self):
        self.row['price_variants']=[{'label':'prior contract'}]
        self.check('<p>マンジャロ 5mg 4本 20,000円</p>')
        self.assertNotIn('price_variants',self.row)
        self.assertTrue(self.row['price_history'][-1]['fields']['price_variants'])
        with patch('tracker_scan.read_prices',side_effect=RuntimeError('broken page')):
            report=self.check('<p>マンジャロ 5mg 4本 21,000円</p>',NEXT)
        self.assertEqual(report['status'],'error')
        self.assertIsNone(published_price(self.row,'5'))
        self.assertEqual(self.row['last_checked_prices']['5'],60000)

    def test_quantity_limit(self):
        self.check('<p>マンジャロの処方は最大4本</p>')
        self.assertEqual(self.row['purchase_limit_pens'],4)
        self.check('<p>マンジャロの処方は最大12本</p>',NEXT)
        self.assertEqual(self.row['purchase_limit_pens'],12)

    def test_price_conflict_then_resolution(self):
        row='<p>マンジャロ 5mg 4本 20,000円</p>'
        self.check(row+row.replace('20,000','24,000'))
        self.assertIsNone(published_price(self.row,'5'))
        self.assertEqual(self.row['price_conflicts']['5']['amounts'],[60000,72000])
        self.check(row,NEXT)
        self.assertFalse(self.row['price_conflicts'])
        self.assertEqual(published_price(self.row,'5'),60000)

    def test_latest_dated_supply_channels(self):
        a=facts_in_text('2026年11月30日 マンジャロの供給を停止',URL,DAY,'website')
        replace_web_facts(self.row,URL,a,DAY)
        post='https://x.com/fixture/status/2127222346239152323'
        record_x(self.row,'wrong',post,'マンジャロの供給を再開',NEXT)
        self.assertFalse(self.row.get('notices'))
        record_x(self.row,'fixture',post,'マンジャロの供給を再開',NEXT)
        project_conditions(self.row)
        self.assertTrue(self.row['current_conditions']['supply']['conflict'] or self.row['prescribing_state'] in ('active','paused'))
        self.assertEqual(len(self.row['condition_observations']),2)

    def test_queue_revisits_in_order(self):
        rows=[dict(self.row,id=str(i),website_attempted_at=str(i)) for i in range(4)]
        self.assertEqual([r['id'] for r in queue(rows,0,2)],['0','1'])
        for r in rows[:2]:r['website_attempted_at']='9'
        self.assertEqual([r['id'] for r in queue(rows,0,2)],['2','3'])

    def test_default_queue_covers_every_registered_row(self):
        verified=[dict(self.row,id=f'v{i}') for i in range(300)]
        linked=[dict(self.row,id=f'l{i}',status='candidate',identity_verified=False) for i in range(400)]
        names=[dict(self.row,id=f'n{i}',status='candidate',identity_verified=False,
                    official_url_hint='',discovery='national') for i in range(450)]
        conflicts=[dict(self.row,id=f'c{i}',identity_conflict=True) for i in range(30)]
        other=[dict(self.row,id='sns-only',status='candidate',official_url_hint='',
                    identity_verified=False,discovery='sns'),
               dict(self.row,id='paused',status='paused')]
        rows=verified+linked+names+conflicts+other
        batch=queue(rows)
        self.assertEqual(len(batch),len(rows))
        self.assertCountEqual([r['id'] for r in batch],[r['id'] for r in rows])

    def test_identity_conflict_is_reported_without_attributing_prices(self):
        self.row['identity_conflict']=True
        with patch('tracker_scan.fetch_page') as fetch, patch('tracker_scan.official_link') as resolve:
            report=run([self.row],queue([self.row]),DAY)[0]
        fetch.assert_not_called()
        resolve.assert_not_called()
        self.assertEqual(report['status'],'unresolved')
        self.assertEqual(self.row['website_collection']['checked_at'],DAY)
        self.assertFalse(any(self.row['prices'].values()))

    def test_explicit_recovery_new_layouts(self):
        from price_explicit_recovery import recover_explicit
        from price_integrity import trusted
        examples=[
            ('<table><tr><td>マンジャロ5.0mg 1ヶ月分</td><td>20,000円</td></tr></table>','5',4,20000),
            ('<table><tr><td>マンジャロ 5.0㎎</td><td>1本￥5,500(2本～購入可)</td></tr></table>','5',1,5500),
            ('<table><tr><td>マンジャロ5mg 1か月 30日分：4本</td><td>￥20,000<br>（税込￥22,000）</td></tr></table>','5',4,22000),
            ('<div><h3>マンジャロ 5.0mg （維持用量）</h3><p>1ヶ月分（4本）</p><p>20,000円（税込） (1本あたり 5,000円)</p></div>','5',4,20000),
        ]
        for html,d,pens,raw in examples:
            with self.subTest(html=html):
                ev=list(recover_explicit(BeautifulSoup(html,'html.parser'),URL))
                self.assertTrue(ev)
                self.assertEqual((ev[0]['dose'],ev[0]['pens'],ev[0]['raw_yen']),(d,pens,raw))
                row=dict(prices={d:ev[0]['equivalent_12']},price_evidence={d:ev[0]},price_integrity='strict_v2')
                self.assertTrue(trusted(row,d))
        for html in [
            '<table><tr><td>ゼップバウンド5mg 1ヶ月分</td><td>20,000円</td></tr></table>',
            '<table><tr><td>マンジャロ5mg 3ヶ月分</td><td>20,000円/月</td></tr></table>',
            '<table><tr><td>マンジャロ5mg</td><td>20,000円</td></tr></table>',
            '<table><tr><td>マンジャロ5mg 1ヶ月分</td><td>20,000円〜</td></tr></table>',
        ]:
            self.assertFalse(list(recover_explicit(BeautifulSoup(html,'html.parser'),URL)))

    def test_official_navigation_reaches_second_level_and_partial_doses(self):
        first=URL
        menu='https://clinic.example/treatment'
        target='https://clinic.example/mounjaro'
        home='https://clinic.example/'
        pages={
            first:'<h1>Example Clinic</h1><p>マンジャロ 5mg 4本 20,000円</p><a href="/treatment">診療案内</a>',
            menu:'<a href="/mounjaro">マンジャロ</a>',
            target:'<p>マンジャロ 10mg 4本 40,000円</p>',
            home:'<p>Example Clinic</p>',
        }
        def fetch(session,url,root):
            html=pages[url].encode()
            return url,html,BeautifulSoup(html,'html.parser',from_encoding='utf-8')
        with patch('tracker_scan.fetch_page',side_effect=fetch):
            result=run([self.row],[self.row],DAY)[0]
        self.assertEqual(result['status'],'checked')
        self.assertEqual(result['pages_checked'],4)
        self.assertEqual(published_price(self.row,'5'),60000)
        self.assertEqual(published_price(self.row,'10'),120000)

    def test_missing_product_and_price_are_distinct(self):
        from website_prices import read_prices
        for html,reason in [('<p>診療案内</p>','product_not_found'),
                            ('<h2>マンジャロ</h2><p>お問い合わせください</p>','price_not_found')]:
            self.assertEqual(read_prices(html,URL,DAY)[2]['reason'],reason)

    def test_yahoo_structured_media(self):
        from unittest.mock import Mock
        post={'id':'123','screenName':'clinic','url':'https://x.com/clinic/status/123','displayText':'マンジャロ',
              'media':[{'type':'image','item':{'mediaUrl':'https://pbs.twimg.com/media/test.jpg'}}]}
        timeline={'timeline':{'entry':[post,dict(post,id='999')]}}
        data={'props':{'pageProps':{'pageData':timeline}}}
        session=Mock()
        session.get.return_value.text='<script id="__NEXT_DATA__">'+json.dumps(data)+'</script>'
        rows=list(fetch_yahoo(session,'from:clinic',include_media=True))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0][3],[post['media'][0]['item']['mediaUrl']])

    def test_x_candidates_not_replayed(self):
        from discover import entry
        u='https://x.com/example/status/2127222346239152323'
        h=entry(u,'新星クリニック','マンジャロ 10mg 4本 30,000円','yahoo_x','test')
        cat={'clinics':[]}
        found,archive=merge_into_catalog(cat,[h],{})
        self.assertFalse(found)
        self.assertFalse(cat['clinics'])
        self.assertFalse(merge_into_catalog(cat,[],archive)[0])

    def test_comparison_publisher_cannot_be_clinic(self):
        from enrich_official import branded_identity
        article='<meta property="og:site_name" content="Price Review"><h1>Example Clinic</h1><p>Example Clinic マンジャロ</p>'
        self.assertFalse(branded_identity(self.row,article))
        self.assertTrue(branded_identity(self.row,'<header>Example Clinic</header><main>マンジャロ</main>'))
        page=URL,article.encode(),BeautifulSoup(article,'html.parser')
        with patch('tracker_scan.fetch_page',return_value=page), patch('tracker_scan.official_link',return_value=None):
            result=run([self.row],[self.row],DAY)[0]
        self.assertEqual(result['status'],'unresolved')
        self.assertFalse(self.row['identity_verified'])

    def test_failed_conflict_is_archived(self):
        from price_integrity import public_catalog
        self.row['price_conflicts']={'10':{'amounts':[12000,14400],'sources':[],'checked_at':DAY}}
        self.assertFalse(public_catalog({'clinics':[self.row]})['clinics'][0]['price_conflicts'])
        with patch('tracker_scan.fetch_page',side_effect=requests.Timeout('timeout')):
            run([self.row],[self.row],NEXT)
        self.assertFalse(self.row['price_conflicts'])
        self.assertEqual(self.row['price_history'][-1]['fields']['price_conflicts']['10']['amounts'],[12000,14400])

    def test_ocr_disagreement(self):
        a='Mounjaro 10mg 4 pens ¥30,000'
        self.assertEqual(consensus_offers([a,a])[0]['equivalent_12'],90000)
        self.assertFalse(consensus_offers([a,a.replace('30,000','80,000')]))

    def test_shared_route_not_attributed_to_siblings(self):
        second=dict(self.row,id='other')
        page='<h1>Example Clinic</h1><p>マンジャロ 5mg 4本 20,000円</p>'
        with patch('tracker_scan.fetch_page',return_value=(URL,page.encode(),BeautifulSoup(page,'html.parser'))):
            run([self.row,second],[self.row,second],DAY)
        self.assertIsNone(published_price(self.row,'5'))
        self.assertIsNone(published_price(second,'5'))

if __name__=='__main__':
    unittest.main()
