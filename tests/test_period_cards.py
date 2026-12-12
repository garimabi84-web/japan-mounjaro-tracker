import unittest
from copy import deepcopy
from dynamic_tariffs import card_totals
from website_prices import read_prices
from registry_price_scope import priced_aliases
from tariff_review import changes,previous_tariffs
from catalog_policy import quarantine

URL='https://clinic.example/price'
CARD='5mg 월 (펜 4개) ¥16,000 1개당 ¥4,000 총액 ¥48,000 (12개)'


class PeriodCards(unittest.TestCase):
    def test_changed_and_ambiguous(self):
        self.assertEqual(card_totals([CARD],URL)['5']['equivalent_12'],48000)
        changed=CARD.replace('16,000','20,000').replace('4,000','5,000').replace('48,000','60,000')
        self.assertEqual(card_totals([changed],URL)['5']['raw_yen'],60000)
        for wrong in (CARD.replace('12개','24개'),CARD.replace('48,000','47,000'),
                      '첫달 '+CARD,'7.5mg '+CARD,'위고비 '+CARD):
            self.assertFalse(card_totals([wrong],URL))
        self.assertFalse(card_totals([CARD,changed],URL))

    def test_duration_tab(self):
        html="""<h1>마운자로</h1><section><h2>처방 요금</h2><div role="tablist">
        <button role="tab" onclick="this.setAttribute('aria-selected','true');document.querySelector('article').hidden=false">3개월<small>단가</small></button>
        </div><div><article hidden>"""+CARD+"""</article></div></section>"""
        self.assertEqual(read_prices(html,URL,'2026-12-13')[0],{'5':48000})
        self.assertFalse(read_prices(html.replace('3개월','6개월'),URL,'2026-12-13')[0])

    def test_previous_requires_same_host_and_evidence(self):
        old={'prices':{'5':48000},'price_evidence':card_totals([CARD],URL)}
        row={'price_history':[{'fields':old}]}
        self.assertEqual(previous_tariffs(row,URL),[URL])
        self.assertFalse(previous_tariffs(row,'https://other.example/'))
        old['prices']['5']=49000
        self.assertFalse(previous_tariffs(row,URL))
        self.assertEqual(changes({'5':100,'10':100,'15':100},{'5':125,'10':126}),{'10':'increase','15':'missing'})

    def test_priced_identity(self):
        a=dict(id='curated',name='의원',status='active',online='yes',mode='온라인',
               verified_source_host='clinic.example',price_verified=True,price_source_verified_url=URL,
               prices={'5':48000,'10':96000},address='東京都中央区銀座1丁目2-3 ABC中央ビル4F',
               discovery='korean_official',price_evidence={'5':{'quote':'a'},'10':{'quote':'b'}})
        gov=dict(id='reg',address='東京都中央区銀座１－２－３ ABCビル４階',url=URL)
        b=dict(deepcopy(a),id='lead',name='医院',status='candidate',discovery='auto',mhlw_id='reg',
               official_identity_audit=dict(registry=gov,status='confirmed',candidate_url=URL))
        for mod in [dict(mode='방문'),dict(prices={'5':48000}),dict(address=a['address'].replace('4F','3F')),
                    dict(identity_conflict=True),dict(verified_source_host='other.example')]:
            self.assertFalse(priced_aliases([dict(a,**mod),b]))
        cat={'clinics':[a,b]}
        self.assertEqual(quarantine(cat,'2026-12-13',priced_only=True),1)
        self.assertEqual(a['search_aliases'],['医院'])
        self.assertEqual(cat['retired_duplicate_leads']['lead']['row'],b)
