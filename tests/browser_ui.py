"""Exercise the shipped page, offline edits/imports, ranking, and actual Tesseract."""
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from x_image_ocr import consensus_offers, ocr_image

def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_EXECUTABLE'),args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':412,'height':915},device_scale_factor=2)
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto((ROOT/'index.html').as_uri())
        assert page.locator('#tbody tr.record').count()>0
        item=page.evaluate("JSON.parse(document.querySelector('#seed').textContent).clinics[0]")
        custom=dict(item,id='custom-fixture',name='Custom Fixture')
        stale=dict(item,name='Stale local data')
        payload=dict(overrides={item['id']:stale,'custom-fixture':custom},log=[])
        page.evaluate("(data)=>localStorage.setItem('mounjaro_tracker_v3', JSON.stringify(data))",payload)
        page.reload()
        page.locator('#q').fill(item['name'])
        assert item['name'] in page.locator('#tbody').inner_text()
        page.locator('#q').fill(custom['name'])
        assert custom['name'] in page.locator('#tbody').inner_text()
        page.once('dialog',lambda dialog:dialog.accept())
        page.locator('#importinput').set_input_files({'name':'backup.json','mimeType':'application/json',
           'buffer':json.dumps({'schema':2,'clinics':[stale,custom]}).encode()})
        page.locator('#q').fill(item['name'])
        assert item['name'] in page.locator('#tbody').inner_text()
        # Verify chart and table behavior at the normal UI entry point.
        current=page.evaluate("JSON.parse(document.querySelector('#seed').textContent)")
        post=dict(url='https://x.com/example/status/123',posted_date='2026-01-01',attributed_account=True,
                  offers=[dict(dose='10',pens=4,price_yen=28000,equivalent_12=84000)])
        base=dict(item,id='fixture',name='가격검증',status='active',prescribing_state='active',
                  identity_conflict=False,purchase_limit_pens=None,discovery='national',prices={},promotions=[post])
        second=dict(post,url='https://x.com/example/status/456',
                        offers=[dict(dose='10',pens=4,price_yen=31000,equivalent_12=93000)])
        base['promotions'].append(second)
        official=dict(dose='10',raw_yen=24000,pens=4,equivalent_12=72000,quote='マンジャロ 10mg 4本 24,000円',
                      source_url='https://clinic.example/prices',source_date='2025-12-01')
        dated=dict(base,id='dated-fixture',name='날짜비교',prices={'10':72000},price_review_pending=False,
                   price_integrity='strict_v2',official_price_audit_status='checked',price_evidence={'10':official},
                   promotions=[post],price_conflicts={})
        web_newer=dict(dated,id='updated-website',name='홈페이지갱신',
                       price_evidence={'10':dict(official,source_date='2026-06-01')})
        unverified=dict(base,id='unverified-x',name='미확인 신규병원',status='candidate',identity_verified=False,
                        mhlw_identity_matched=False,x_discovered=True,price_verified=False,
                        candidate_quality='uncorroborated_social_name',promotions=[dict(post,attributed_account=False)],
                        x_discovery_sources=[post['url']])
        restricted=dict(dated,id='restricted-fixture',name='구매제한 테스트',purchase_limit_pens=4,
                        prices={'10':30000},price_evidence={'10':dict(official,raw_yen=10000,equivalent_12=30000)},promotions=[])
        paused=dict(restricted,id='paused-fixture',name='처방중단 테스트',status='paused',prescribing_state='paused',
                    prices={'10':33000},price_evidence={'10':dict(official,raw_yen=11000,equivalent_12=33000)})
        missing=dict(base,id='missing-fixture',name='가격없음 테스트',prices={},promotions=[],price_conflicts={})
        restricted['notices']=[
            dict(date='2025-01-01',text='マンジャロ 価格 OLD PRICE',url='https://clinic.example/old',link_type='article'),
            dict(date='2025-02-01',text='マンジャロ 価格 NEW PRICE',url='https://clinic.example/new',link_type='article'),
            dict(date='2025-03-01',text='マンジャロ 処方 NEW SUPPLY',url='https://clinic.example/supply',link_type='article'),
            dict(date='2099-01-01',text='マンジャロ 価格 FUTURE',url='https://clinic.example/future'),
            dict(date='',seen='2026-12-01',text='マンジャロ 価格 UNDATED',url='https://clinic.example/undated')]
        current['clinics']=[base,dated,web_newer,unverified,restricted,paused,missing]
        html=(ROOT/'index.html').read_text()
        import re
        html=re.sub(r'(<script[^>]*\bid="seed"[^>]*>).*?(</script>)',
                    lambda m:m[1]+json.dumps(current)+m[2],html,flags=re.S)
        with TemporaryDirectory() as temp:
            fixture=Path(temp)/'fixture.html';fixture.write_text(html)
            page.goto(fixture.as_uri())
            page.locator('#dose').select_option('10')
            page.locator('#q').fill(base['name'])
            text=page.locator('#tbody').inner_text()
            assert '84,000' in text and '공홈 미확인' in text,text
            assert '가격 충돌' in text and '93,000' in text,text
            page.locator('#q').fill(dated['name'])
            assert '84,000' in page.locator('#tbody tr.record td:nth-child(3)').inner_text()
            assert '72,000' in page.locator('#tbody tr.record td:nth-child(4)').inner_text()
            assert '최신 X 게시가' in page.locator('#tbody').inner_text()
            page.locator('#q').fill(web_newer['name'])
            assert '72,000' in page.locator('#tbody tr.record td:nth-child(4)').inner_text()
            assert '84,000' in page.locator('#tbody tr.record td:nth-child(3)').inner_text()
            assert '이전 X 게시가' in page.locator('#tbody').inner_text()
            assert page.locator('#thead th').all_text_contents()==['병원명','위치','SNS 가격','공홈 가격','원문 링크','최신 공지']
            assert page.locator('#tbody tr.record td').count()==6
            assert page.locator('#tbody tr.record td:nth-child(5) a').count()==2
            page.locator('#allmg').check()
            assert page.locator('#tbody tr.record td').count()==6
            page.locator('#allmg').uncheck()
            page.locator('#q').fill('')
            assert '미확인 신규병원' in page.locator('#tbody').inner_text()
            names=page.locator('#tbody tr.record td:first-child').all_text_contents()
            assert '구매제한 테스트' in names[0] and '1회 최대 4펜' in names[0],names
            assert '처방중단 테스트' in names[1] and '처방 중단' in names[1],names
            assert '가격없음 테스트' in names[-1],names
            assert page.locator('#clinic-notices').count()==0
            cell=page.locator('#tbody tr.record').first.locator('td:last-child')
            notice=cell.inner_text()
            assert 'NEW PRICE' in notice and 'NEW SUPPLY' in notice,notice
            assert 'OLD PRICE' not in notice and 'FUTURE' not in notice and 'UNDATED' not in notice,notice
            assert cell.locator('a').count()==2
            assert cell.locator('a').nth(0).get_attribute('href')=='https://clinic.example/new'
            assert cell.locator('a').nth(1).get_attribute('href')=='https://clinic.example/supply'
            page.locator('#sort').select_option('pricehi')
            assert '가격없음 테스트' in page.locator('#tbody tr.record td:first-child').all_text_contents()[-1]
            page.locator('#sort').select_option('price')
            page.locator('#active').check()
            assert '처방중단 테스트' not in page.locator('#tbody').inner_text()
            page.locator('#active').uncheck()
            page.locator('#q').fill(unverified['name'])
            assert '미인증' in page.locator('#tbody').inner_text()
            assert '84,000' in page.locator('#tbody tr.record td:nth-child(3)').inner_text()
            assert '미확인' in page.locator('#tbody tr.record td:nth-child(4)').inner_text()
            # Exercise the image bytes -> two Tesseract runs -> consensus path.
            page.set_viewport_size({'width':1400,'height':180})
            page.set_content('<body style="margin:10px;font:48px DejaVu Sans Mono;color:black;background:white">Mounjaro   10 mg   4 pens   30,000 JPY</body>')
            data=page.screenshot()
            class Response:
                status_code=200
                headers={'Content-Type':'image/png'}
                def __enter__(self):return self
                def __exit__(self,*args):pass
                def raise_for_status(self):pass
                def iter_content(self,size):yield data
            class Session:
                def get(self,*args,**kwargs):return Response()
            texts=ocr_image(Session(),'https://pbs.twimg.com/media/fixture.png')
            assert any(o['equivalent_12']==90000 for o in consensus_offers(texts)),texts
        assert not errors,errors
        browser.close()
    print('Mobile rendering, v3 stale edit, custom row, backup import, X-only ranking and two-pass image OCR passed')
if __name__=='__main__':
    main()
