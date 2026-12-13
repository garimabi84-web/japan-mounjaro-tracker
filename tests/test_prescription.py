import unittest
from bs4 import BeautifulSoup
from prescription import classify, project, article_facts

URL='https://clinic.example/news/'
DAY='2026-08-10'


class PrescriptionTests(unittest.TestCase):
    def test_scope(self):
        for text,state in [
            ('マンジャロの新規受注を一時停止','new_paused'),
            ('海外旅行者へのマンジャロ処方一時停止','foreign_paused'),
            ('毎週木曜日はマンジャロの処方を休止','limited'),
            ('マンジャロ2週間分処方の中止','limited'),
            ('マンジャロ5mgの処方を中止','limited'),
            ('マンジャロの処方を休止','paused'),
            ('마운자로 처방 재개','active')]:
            self.assertEqual(classify(text)[0],state)
        for text in ['マンジャロの無許可販売を中止','マンジャロの処方再開予定',
                     'マンジャロの処方を中止しない','マンジャロの処方中止後','別の薬の受付中止']:
            self.assertIsNone(classify(text))

    def test_article_and_date(self):
        title=dict(text='マンジャロの供給停止',date='2026-08-05',url=URL,link_type='article')
        doc=BeautifulSoup('<p>当院でのマンジャロの新規処方を休止します。</p>','html.parser')
        row=dict(notices=[title,*article_facts(doc,URL,DAY)])
        project(row,DAY)
        self.assertEqual(row['prescribing_state'],'new_paused')
        self.assertEqual(row['prescription_notice']['date'],title['date'])
        row['notices'].append(dict(text='マンジャロの処方再開',url=URL+'2',date=DAY))
        project(row,DAY)
        self.assertEqual(row['prescribing_state'],'active')

    def test_verified_undated(self):
        row=dict(id='example',verified_source_host='clinic.example',notices=[
            dict(text='マンジャロの処方停止',date='2027-01-01',url=URL),
            dict(text='マンジャロの供給停止',date=DAY,url='https://other.example/'),
            dict(text='マンジャロの本数制限',seen=DAY,url=URL)])
        project(row,DAY)
        self.assertEqual(row['prescription_notice']['date'],'')
        self.assertEqual(row['prescription_notice']['seen'],DAY)
        self.assertEqual(row['prescribing_state'],'limited')
