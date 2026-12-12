"""Independent layout mutations and negative controls, all synthetic."""
import itertools
import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
from multilingual_pack_tables import structured_offers
from phase3_price_recheck import candidate_sources
from price_layouts import column_price_tables
from price_integrity import trusted
from website_prices import read_prices

URL='https://clinic.example/fees'

def table(headers, *rows):
    return '<table>'+''.join('<tr>'+''.join(f'<td>{c}</td>' for c in row)+'</tr>' for row in (headers,*rows))+'</table>'

def offers(html):
    return list(structured_offers(BeautifulSoup(html,'html.parser'),URL,{}))

def published(html):
    p,e,_=read_prices(html,URL,'2026-12-12')
    row=dict(prices=p,price_evidence=e,price_integrity='strict_v2')
    return {k:v for k,v in p.items() if trusted(row,k)}

class SemanticLayoutTests(unittest.TestCase):
    def test_permutations(self):
        columns=[('品名','マンジャロ10.0㎎'),('注意事項','在庫確認'),('個数','１か月分 ４キット'),('金額','２８，６００円')]
        for variant in itertools.permutations(columns):
            h,r=zip(*variant)
            with self.subTest(header=h):
                self.assertEqual(published(table(h,r)),{'10':85800})

    def test_rephrased_notes(self):
        data=table(['税込価格','投与量'],['18,700円','5mg'])
        for note in ('全て税込。以下は4本の価格です。','以下の料金は４本（４週間分）の税込価格です。','税込料金は 4本 (1ヶ月分) です。'):
            html='<p>'+note+'</p>'+data+'<small>使用する医薬品はマンジャロです。</small>'
            self.assertEqual(published(html),{'5':56100})
            self.assertIn('4本',offers(html)[0]['quote'])
        for note in ('4本(8週)の料金','1本あたりの価格','4本以上の価格','4本または8本の料金','4本の旧料金'):
            self.assertFalse(offers('<p>'+note+'</p>'+data+'<small>マンジャロ</small>'))

    def test_list_pairs_follow_their_quantity(self):
        for h in ('수량별 총액 (8개 / 4개)','구매 가격','총액 (4펜, 8펜)'):
            html=f'<article><h1>마운자로</h1><h3>{h}</h3><ol><li>5mg 8펜 44,200엔 · 4펜 24,100엔</li></ol></article>'
            self.assertEqual(published(html),{'5':66300})
            for bad in ('월 납부액','1개당 가격','가격 4개 12개','회원 가격'):
                self.assertFalse(published(html.replace(h,bad)))

    def test_mixed_fee_and_conditional(self):
        h=['명칭','판매단위','분류','가격']
        for label in ('モニター','送料','旧価格','初回','毎月','월 납부액','회원가','진찰료','위고비','月額','최소 4펜 이상'):
            html=table(h,['마운자로 5mg','4펜',label,'22,000엔'])
            self.assertFalse(offers(html),label)
        self.assertFalse(offers(table(h,['마운자로 5mg','4펜','2개월','22,000엔'])))
        self.assertFalse(offers(table(h,['마운자로 5mg','4펜','8,000엔','22,000엔'])))
        self.assertFalse(offers(table(h,['마운자로 5mg','4펜','일반','95,00엔'])))
        self.assertFalse(offers(table(h,['마운자로 5mg','4펜','일반','22,000엔~'])))

    def test_conditional_or_hidden_row(self):
        for value in ('-22,000엔','<span style="display: none">22,000엔</span>','회원 전용 22,000엔'):
            self.assertFalse(offers(table(['제품','금액'],['마운자로 5mg 4펜',value])))

    def test_bullet_scope(self):
        html='<p>リベルサス 5mg 4本 9,000円<br>●マンジャロ皮下注射5mg 4本 26,500円<br>マンジャロ10mg 1本 65,00円</p>'
        self.assertEqual([(x['dose'],x['raw_yen']) for x in offers(html)],[('5',26500)])
        self.assertFalse(offers(html.replace('26,500円','26,500円/月')))

    def test_total_monthly_crosscheck(self):
        h=['合計(税込)','数量','月額(税込)','期間']
        html='<section><h2>マンジャロ</h2><h3>10mg</h3>'+table(h,['96,000円','12本','32,000円/月','3ヶ月分'])+'</section>'
        self.assertEqual(column_price_tables(html,URL)[0],{'10':96000})
        self.assertFalse(column_price_tables(html.replace('32,000','12,000'),URL)[0])

    def test_column_scope_and_negative_price(self):
        html=table(['薬剤名','1本 (5mg)','4本 (10mg)'],['マンジャロ','6,000円','31,000円'],['ウゴービ','4,000円','21,000円'])
        self.assertEqual(published(html),{'5':72000,'10':93000})
        self.assertFalse(offers(html.replace('マンジャロ','ウゴービ')))

    def test_probe_hosts_and_duplicates(self):
        row={'website_collection':{'page_diagnostics':[{'url':u} for u in (URL,URL,'https://other.example/','http://clinic.example/')]}}
        with patch('phase3_price_recheck.website',return_value=URL):
            self.assertEqual(candidate_sources(row),[URL])
            self.assertFalse(candidate_sources(dict(row,identity_conflict=True)))
