import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup
from discover import official_entry, merge_into_catalog
from national_sources import add_leads
from review_schedule import tier, due, offer_hint
from tracker_scan import queue, run, website

AT='2026-12-01T23:30:00+09:00'
URL='https://fixture-clinic.jp/price'


def candidate(**fields):
    return dict(id='fixture',name='新星クリニック',status='candidate',prices={},
                website_collection=dict(status='unresolved',checked_at=AT),**fields)


class ScheduleTests(unittest.TestCase):
    def test_due_dates_and_history_priority(self):
        archived=candidate()
        weekly=candidate(mhlw_id='registry')
        recovery=candidate(mhlw_id='registry',price_history=[{'fields':{'prices':{'5':12000}}}])
        self.assertEqual([tier(r) for r in (archived,weekly,recovery)],['archive','weekly','recovery'])
        self.assertEqual(queue([archived,weekly,recovery],at='2026-12-07T14:59:59Z'),[recovery])
        self.assertTrue(due(weekly,'2026-12-07T15:00:00Z'))
        self.assertFalse(due(archived,'2027-01-01'))
        self.assertTrue(due(candidate(price_source_verified_url=URL),'2026-12-08'))
        self.assertEqual(tier(candidate(price_history=[{'prices':{'5':None}}])),'archive')

    def test_new_source_rechecks_once_without_granting_trust(self):
        row=candidate()
        hit=official_entry(URL,'新星クリニック マンジャロ','マンジャロ 価格','test')
        cat=dict(clinics=[row])
        self.assertFalse(merge_into_catalog(cat,[hit],{})[0])
        self.assertEqual(website(row),URL)
        self.assertFalse(row.get('identity_verified'))
        with patch('tracker_scan.fetch_entry',side_effect=ValueError('offline')):
            run([row],queue([row],at=AT),AT)
        self.assertEqual(tier(row),'archive')
        self.assertFalse(offer_hint(row,URL,AT,product=True))
        self.assertFalse(queue([row],at=AT))
        self.assertTrue(offer_hint(row,URL+'/new',AT,product=True))

    def test_verified_website_returns_to_comparison(self):
        row=candidate()
        row['name']='Example Clinic'
        offer_hint(row,URL,AT,product=True)
        content='<h1>Example Clinic</h1><p>マンジャロ 5mg 4本 20,000円</p>'.encode()
        page=URL,content,BeautifulSoup(content,'html.parser',from_encoding='utf-8')
        with patch('tracker_scan.fetch_page',return_value=page),patch('tracker_scan.sitemap_links',return_value=[]),patch('tracker_scan.official_link',return_value=''):
            run([row],queue([row],at=AT),AT)
        self.assertEqual(tier(row),'normal',row['website_collection'])
        self.assertEqual(row['prices']['5'],60000)
        self.assertNotIn('review_trigger',row)

    def test_registry_id_and_name_collisions(self):
        row=candidate(mhlw_id='r1',official_url_hint=URL)
        lead=dict(official_url=URL,name=row['name'],gov_matched=True,mhlw_id='r1')
        cat=dict(clinics=[row])
        add_leads(cat,[lead],10)
        self.assertFalse(due(row,AT))
        add_leads(cat,[dict(lead,official_url=URL+'/new')],10)
        self.assertTrue(due(row,AT))
        self.assertFalse(offer_hint(row,URL,AT,registry_id='r2'))
        unlinked=candidate()
        add_leads(dict(clinics=[unlinked]),[lead],10)
        self.assertTrue(due(unlinked,AT))
        self.assertFalse(unlinked.get('mhlw_identity_matched'))
        twins=[candidate(),dict(candidate(),id='other')]
        hit=official_entry(URL,'新星クリニック マンジャロ','マンジャロ 価格','test')
        merge_into_catalog(dict(clinics=twins),[hit],{})
        self.assertFalse(any(due(r,AT) for r in twins))
