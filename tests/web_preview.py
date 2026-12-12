"""Compare live-style lazy web rendering with the offline snapshot."""
import functools
import os
import http.server
import json
import re
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from build_web import make

def main():
    with TemporaryDirectory() as temp:
        dest=make(temp)
        handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(dest))
        server=http.server.ThreadingHTTPServer(('127.0.0.1',0),handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_EXECUTABLE'),args=['--no-sandbox'])
                page=browser.new_page(viewport={'width':412,'height':915})
                errors=[];requests=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.on('request',lambda r:requests.append(r.url))
                offline=browser.new_page()
                offline.goto((ROOT/'index.html').as_uri())
                page.goto('http://127.0.0.1:'+str(server.server_port)+'/index.html')
                page.locator('#tbody tr.record').first.wait_for()
                assert page.locator('#tbody tr.record').count()<=20
                groups=offline.evaluate("JSON.parse(document.querySelector('#seed').textContent).clinics.map(x=>x.management_tier)")
                for ctx in (page,offline):
                    assert ctx.locator('#management').input_value()==''
                    for group in ('normal','inquiry','recovery','weekly','archive','all'):
                        ctx.locator('#management').select_option('' if group=='normal' else group)
                        expected=len(groups) if group=='all' else groups.count(group)
                        summary=ctx.locator('#review-summary').inner_text()
                        assert sum(map(int,re.findall(r'(\d+)곳',summary)))==expected,(group,summary)
                        assert ctx.locator('#summary').inner_text().startswith(f'검색 결과 {expected}건'),group
                    ctx.locator('#resetfilters').click()
                    assert ctx.locator('#management').input_value()==''
                for dose in ('2.5','5','7.5','10','12.5','15'):
                    for ctx in (page,offline):
                        ctx.locator('#dose').select_option(dose)
                    assert page.locator('#tbody').inner_text()==offline.locator('#tbody').inner_text(),dose
                    assert page.locator('#metric-cheapest').inner_text()==offline.locator('#metric-cheapest').inner_text(),dose
                assert not any('/assets/clinic-' in url for url in requests)
                if page.locator('#pagenext').is_enabled():
                    first=page.locator('#tbody tr.record').first.inner_text()
                    page.locator('#pagenext').click()
                    assert page.locator('#tbody tr.record').count()<=20
                    assert page.locator('#tbody tr.record').first.inner_text()!=first
                    page.locator('#pageprev').click()
                page.locator('#tbody tr.record button[data-open]').first.click()
                page.locator('.detail-row .details').wait_for()
                assert any('/assets/clinic-' in url for url in requests)
                assert not any('/assets/backup-' in url for url in requests)
                assert not errors,errors
                browser.close()
        finally:
            server.shutdown()
    print('Web preview: pricing parity, pagination, and lazy clinic detail passed')

if __name__=='__main__':
    main()
