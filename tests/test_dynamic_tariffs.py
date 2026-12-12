import unittest
import importlib.util
from copy import deepcopy
from bs4 import BeautifulSoup
from dynamic_tariffs import monthly_table,consensus,option_labels,eligible
from price_integrity import trusted
from website_prices import read_prices

TITLE='요금표 (1개월당·세금 포함)'
URL='https://clinic.example/ko'
ROWS=[['용량','6개월 처방','2~5개월','1개월'],['5mg','14,900엔','16,900엔','18,900엔']]

class DynamicTests(unittest.TestCase):
    def test_range_reordered_and_changed(self):
        self.assertEqual(monthly_table(TITLE,ROWS)['5'][0],16900)
        rows=[['用量','3ヶ月処方','4〜6ヶ月'],['5mg','13,700円','10,300円']]
        self.assertEqual(monthly_table('料金表（1ヶ月あたり・税込）',rows)['5'][0],13700)

    def test_ambiguous_and_conditional(self):
        for change in ['4~5개월','2~5개월 할인','정기 3개월','5~2개월','1개월']:
            rows=deepcopy(ROWS)
            rows[0][2]=change
            self.assertFalse(monthly_table(TITLE,rows))
        self.assertFalse(monthly_table(TITLE,[['용량','2~4개월','3개월','6개월'],ROWS[1]]))
        for t in ['요금표','요금표 (세금 포함)','첫달 '+TITLE,'요금표(1개월당·세금 별도)']:
            self.assertFalse(monthly_table(t,ROWS))
        self.assertFalse(monthly_table(TITLE,[ROWS[0],ROWS[1],ROWS[1]]))

    def test_route_disagreement_and_amount(self):
        data=monthly_table(TITLE,ROWS)
        view={label:('마운자로',TITLE,data) for label in ['대면 진료','온라인 진료']}
        proof=consensus([view,view],URL)
        row=dict(prices={'5':50700},price_evidence=proof,price_integrity='strict_v2')
        self.assertTrue(trusted(row,'5'))
        proof['5']['period_label']='6개월'
        self.assertFalse(trusted(row,'5'))
        changed=deepcopy(view)
        changed['온라인 진료']=('마운자로',TITLE,{'5':(12000,'2~5개월','5mg','12,000엔')})
        self.assertFalse(consensus([changed,changed],URL))
        self.assertFalse(consensus([view,changed],URL))
        self.assertFalse(consensus([view,{}],URL))

    def test_no_submission_buttons(self):
        doc=BeautifulSoup('<h1>마운자로</h1><form><button aria-pressed="false">온라인 진료</button></form><button aria-pressed="false">예약 확정</button><button type="submit" role="tab">내원</button>','html.parser')
        self.assertFalse(eligible(doc))
        self.assertEqual(option_labels(doc),[])

    @unittest.skipUnless(importlib.util.find_spec("playwright"),"browser dependency not installed")
    def test_dynamic_browser_with_hidden_initial_markup(self):
        html="""<html><body><div hidden id="app"><h1>마운자로</h1>
        <button aria-pressed="false" onclick="this.setAttribute('aria-pressed','true');document.querySelector('section').hidden=false">온라인 진료</button>
        <section hidden><h2>요금표 (1개월당·세금 포함)</h2>
        <table><tr><th>용량</th><th>1개월</th><th>2~4개월</th></tr>
        <tr><td>5mg</td><td>18,900엔</td><td>16,900엔</td></tr></table></section></div>
        <script>document.getElementById('app').hidden=false</script></body></html>"""
        prices,proof,diag=read_prices(html,URL,'2026-12-12')
        self.assertEqual(prices,{'5':50700},diag)
        self.assertEqual(proof['5']['route_labels'],['온라인 진료'])

    def test_revisit_matched_source_on_homepage_fallback(self):
        from unittest.mock import patch
        from tracker_scan import run
        home='https://clinic.example/'
        row=dict(id='fixture',name='Example Clinic',status='active',prices={},
                 official_url_hint=URL,identity_verified=True,discovery='national')
        def page(url,body):
            html='<h1>Example Clinic</h1>'+body
            return url,html.encode(),BeautifulSoup(html,'html.parser')
        with patch('tracker_scan.fetch_entry',return_value=page(home,'')), \
             patch('tracker_scan.fetch_page',return_value=page(URL,'<p>マンジャロ 5mg 4本 23,400円</p>')), \
             patch('tracker_scan.sitemap_links',return_value=[]):
            run([row],[row],'2026-12-12T12:00:00+09:00',review_urls={'fixture':URL})
        self.assertEqual(row['prices']['5'],70200)
        # Daily scans have no explicit review URL. An entry fallback must still retry.
        row=dict(id='fixture',name='Example Clinic',status='active',prices={},
                 official_url_hint=URL,identity_verified=True,discovery='national')
        with patch('tracker_scan.fetch_entry',return_value=page(home,'')), \
             patch('tracker_scan.fetch_page',return_value=page(URL,'<p>マンジャロ 5mg 4本 24,400円</p>')), \
             patch('tracker_scan.sitemap_links',return_value=[]):
            run([row],[row],'2026-12-13T12:00:00+09:00')
        self.assertEqual(row['prices']['5'],73200)
