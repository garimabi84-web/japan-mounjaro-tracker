import unittest
from bs4 import BeautifulSoup
from linked_tariffs import linked_offers
from price_integrity import trusted
from website_prices import read_prices

URL='https://clinic.example/fees'

def parse(html):
    results=set()
    for e in linked_offers(BeautifulSoup(html,'html.parser'),URL):
        d=e['dose']
        row=dict(prices={d:e['equivalent_12']},price_evidence={d:e},price_integrity='strict_v2')
        assert trusted(row,d),e
        results.add((d,e['pens'],e['raw_yen']))
    return results

def table(*rows):
    return '<table>'+''.join('<tr>'+''.join('<td>'+c+'</td>' for c in row)+'</tr>' for row in rows)+'</table>'

class LinkedTariffs(unittest.TestCase):
    def test_multiple_products_and_swapped_columns(self):
        for i in (1,2):
            header=['1本の価格','ゼップバウンド','ゼップバウンド']
            header[i]='マンジャロ'
            html=table(header,['5mg','7,100円','8,300円'])
            self.assertEqual(parse(html),{('5',1,7100 if i==1 else 8300)})
            self.assertFalse(parse(html.replace('ゼップバウンド','マンジャロ')))
            self.assertFalse(parse(html.replace('1本の価格','薬価')))
            self.assertFalse(parse('<div style="display:none">'+html+'</div>'))

    def test_title_pack_and_unit_price(self):
        html='<p>マンジャロ4本(4週間)分薬剤費:全て税込み</p><div>'+table(
            ['用量','金額','1本あたり'],['5mg','32,400円','8,100円'])+'</div>'
        self.assertEqual(parse(html),{('5',4,32400)})
        self.assertFalse(parse(html.replace('8,100','7,100')))
        self.assertFalse(parse(html.replace('4週間','2週間')))
        self.assertFalse(parse(html.replace('マンジャロ','ゼップバウンド')))

    def test_dose_heading(self):
        html='<section><h2>マンジャロ料金</h2><h3>10mg</h3>'+table(
            ['1ヶ月分(4本)','3ヶ月分(12本)'],['35,400円','95,600円'])+'</section>'
        self.assertEqual(parse(html),{('10',4,35400),('10',12,95600)})
        self.assertEqual(read_prices(html,URL,'2026-12-12')[0],{'10':95600})
        self.assertFalse(parse(html.replace('12本','8本')))
        self.assertFalse(parse(html.replace('マンジャロ料金','初回マンジャロ料金')))

    def test_local_footer(self):
        html='<p>マンジャロ5mg 7,450円</p><p>マンジャロ10mg 14,500円</p><p>※表示価格は1本あたりの価格です。</p>'
        self.assertEqual(parse(html),{('5',1,7450),('10',1,14500)})
        self.assertFalse(parse(html.replace('※','別途')))
        self.assertFalse(parse(html.replace('<p>※','<p>リベルサス</p><p>※')))

    def test_suffix_and_changed_quantity(self):
        html=table(['マンジャロ 5mg','8,450円/1本 31,600円/4本'])
        self.assertEqual(parse(html),{('5',1,8450),('5',4,31600)})
        self.assertFalse(parse(html.replace('4本','1本')))
        self.assertFalse(parse(html.replace('4本','4本〜')))
        self.assertFalse(parse('<h2>初回限定</h2>'+html))

    def test_tax_pair(self):
        html='<p>マンジャロ 5mg 8,400円(税込9,240円)/本</p>'
        self.assertEqual(parse(html),{('5',1,9240)})
        self.assertFalse(parse(html.replace('9,240','9,720')))
        self.assertFalse(parse(html.replace('/本','')))

    def test_split_cards(self):
        html='<div><p>マンジャロ</p><div>2.5mg/本4本(1ヶ月分) ¥18,700</div><div>5mg/本4本(1ヶ月分) ¥25,700</div></div>'
        self.assertEqual(parse(html),{('2.5',4,18700),('5',4,25700)})
        self.assertFalse(parse(html.replace('4本(1ヶ月分)','2本(1ヶ月分)')))
        self.assertFalse(parse(html.replace('マンジャロ','マンジャロ・リベルサス')))

    def test_multiple_sizes_without_unit_guess(self):
        html='<p>マンジャロ 5mg 2本 12,400円、4本 22,500円、6本 33,000円</p>'
        self.assertEqual(parse(html),{('5',2,12400),('5',4,22500)})
        self.assertFalse(parse(html.replace('4本','4本以上')))
        self.assertFalse(parse(html.replace('4本','2本')))

    def test_footnotes_and_appointment_fees(self):
        html=table(['【初診料・検査料】','初診料:2,100円'],
                   ['マンジャロ','2.5mg(4本):19,400円 5mg(4本):31,200円'],
                   ['リベルサス','5mg(4本):10,000円'])
        self.assertEqual(parse(html),{('2.5',4,19400),('5',4,31200)})
        self.assertFalse(parse('<p>初回限定</p>'+html))

    def test_no_promotion_or_hidden_price(self):
        row='マンジャロ5mg 4本 23,400円<br>マンジャロ10mg 4本 44,800円'
        self.assertFalse(parse('<p>初回価格<br>'+row+'</p>'))
        self.assertFalse(parse('<p hidden>'+row+'</p>'))
        self.assertFalse(parse('<p>マンジャロ 5mg 9,800円〜</p>'))

    def test_reconcile_combined_quote_only_when_both_packs_agree(self):
        from linked_tariffs import isolate_verified_packs
        html=table(['マンジャロ5mg 13,400円/2本','1ヶ月4本 26,800円'])
        raw={'dose':'5','pens':4,'raw_yen':26800,'equivalent_12':80400,
             'source_url':URL,'quote':'マンジャロ5mg 13,400円/2本 | 1ヶ月4本 26,800円'}
        for changed in [html.replace('13,400','12,400'),html.replace('5mg','10mg'),html]:
            proof={'5':raw.copy()}
            isolate_verified_packs(BeautifulSoup(changed,'html.parser'),URL,{'5':80400},proof)
            self.assertEqual('2本' in proof['5']['quote'],changed!=html)
        prices,proof,_=read_prices(html,URL,'2026-12-12')
        self.assertEqual(prices,{'5':80400})
        self.assertTrue(trusted(dict(prices=prices,price_evidence=proof,price_integrity='strict_v2'),'5'))
