import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
from official_navigation import page_links, search_links, sitemap_links, rank, safe_link

class NavigationTests(unittest.TestCase):
    def test_relevant_and_alternate_links(self):
        base='https://clinic.example/'
        doc=BeautifulSoup('''<a href="/menu">診療案内</a>
            <a href="/documents/a.pdf">マンジャロ料金表</a>
            <link rel="alternate" hreflang="ko" href="/ko/">
            <a href="https://other.example/mounjaro">マンジャロ</a>
            <a href="/wp-admin/price">価格</a>''','html.parser')
        self.assertEqual(page_links(doc,base),[base+'documents/a.pdf',base+'ko/',base+'menu'])
        self.assertIsNone(safe_link(base,'https://clinic.example:81/price'))
        self.assertLess(rank('/mounjaro-price'),rank('/menu'))

    def test_generic_embedded_pdf_on_relevant_page(self):
        doc=BeautifulSoup('<iframe src="/files/a.pdf"></iframe>','html.parser')
        self.assertEqual(page_links(doc,'https://clinic.example/mounjaro'),['https://clinic.example/files/a.pdf'])

    def test_search_get_only(self):
        doc=BeautifulSoup('''<form role="search" action="/search"><input name="q"></form>
            <form method="post" action="/reserve"><input type="search" name="q"></form>
            <form role="search" action="https://other.example/search"><input name="s"></form>''','html.parser')
        links=search_links(doc,'https://clinic.example/')
        self.assertEqual(len(links),1)
        self.assertTrue(links[0].startswith('https://clinic.example/search?q='))

    def test_nested_sitemap_and_origin(self):
        base='https://clinic.example/'
        data={
            base+'robots.txt':b'Sitemap: https://clinic.example/map.xml\nSitemap: https://other.example/map.xml',
            base+'map.xml':b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://clinic.example/pages.xml</loc></sitemap></sitemapindex>',
            base+'pages.xml':b'<urlset><url><loc>https://clinic.example/mounjaro-price</loc></url><url><loc>https://clinic.example/about</loc></url><url><loc>https://other.example/price</loc></url></urlset>',
        }
        with patch('official_navigation.small_get',side_effect=lambda session,u:data.get(u,b'')) as fetch:
            self.assertEqual(sitemap_links(None,base),[base+'mounjaro-price'])
            self.assertTrue(all('other.example' not in args[0][1] for args in fetch.call_args_list))

    def test_reject_xml_entities(self):
        base='https://clinic.example/'
        body=b'<!DOCTYPE x [<!ENTITY x SYSTEM "file:///etc/passwd">]><urlset>&x;</urlset>'
        with patch('official_navigation.small_get',return_value=body):
            self.assertEqual(sitemap_links(None,base),[])

if __name__=='__main__':
    unittest.main()

class RecoveryTests(unittest.TestCase):
    def test_label_priority_and_rotation(self):
        from link_priority import link_scores,order_key
        root='https://clinic.example/'
        scores=link_scores(BeautifulSoup('<a href="/a">費用</a><a href="/b"><img alt="マンジャロ料金表"></a><a href="/c">料金</a>','html.parser'),root)
        self.assertEqual(sorted(scores,key=lambda u:order_key(u,scores[u],{root+'a',root+'b'})),
                         [root+'b',root+'c',root+'a'])

    def test_tls_alias_keeps_https_and_path(self):
        from tracker_scan import fetch_entry
        import requests
        with patch('tracker_scan.fetch_page',side_effect=[requests.exceptions.SSLError(), 'verified']) as get:
            self.assertEqual(fetch_entry(None,'https://www.clinic.example/fees','clinic.example'),'verified')
            self.assertEqual(get.call_args.args[1:],('https://clinic.example/fees','clinic.example'))
        with patch('tracker_scan.fetch_page',side_effect=requests.HTTPError()) as get:
            with self.assertRaises(requests.HTTPError):fetch_entry(None,'https://clinic.example/','clinic.example')
            self.assertEqual(get.call_count,1)

    def test_moved_site_requires_brand_registry_and_address(self):
        from tracker_scan import relocated_site
        old='https://old.example/'
        new='https://new.example/'
        row=dict(id='fixture',name='Sample Clinic',mhlw_id='fixture-id',mhlw_identity_matched=True)
        record=dict(candidate_url=new,registry=dict(id='fixture-id',url=old,address='東京都新宿区新宿１丁目２番３号 ビル'))
        with patch('tracker_scan.audited_sites',return_value={'fixture':record}),patch('tracker_scan.fetch_page') as get:
            for brand,lot,accepted in [('Sample Clinic','1-2-3',True),('Other Clinic','1-2-3',False),('Sample Clinic','1-2-30',False)]:
                body=f'<header>{brand}</header><p>東京都新宿区新宿{lot}</p>'
                get.return_value=new,body,BeautifulSoup(body,'html.parser')
                self.assertEqual(bool(relocated_site(None,row,old,{})),accepted)
            self.assertIsNone(relocated_site(None,dict(row,mhlw_id='other'),old,{}))
            self.assertIsNone(relocated_site(None,row,old,{new.split('/')[2]:{'other'}}))

    def test_deeper_product_beats_generic_links_and_malformed_page(self):
        from tracker_scan import run
        root='https://clinic.example/'
        pages={root:'<h1>Example Clinic</h1><a href="/a">料金</a><a href="/b">価格</a>',
               root+'a':'<a href="/long">マンジャロ料金表</a>',
               root+'long':'<p>マンジャロ 5mg 4本 20,000円</p>'}
        row=dict(id='fixture',name='Example Clinic',official_url_hint=root,status='active',prices={})
        def fetch(session,u,host):
            body=pages[u]
            return u,body,BeautifulSoup(body,'html.parser')
        from website_prices import read_prices
        def parse(body,*args):
            if body==pages[root]:raise ValueError('bad number')
            return read_prices(body,*args)
        with patch('tracker_scan.fetch_page',side_effect=fetch),patch('tracker_scan.MAX_NAV_PAGES',2),patch('tracker_scan.read_prices',side_effect=parse):
            report=run([row],[row],'2026-12-12')[0]
        self.assertEqual(report['status'],'checked',report)
        self.assertEqual(row['prices']['5'],60000)
        self.assertEqual(report['navigation_remaining'],1)
        self.assertIn('parser:',report['page_errors'][0]['error'])

if __name__=='__main__':unittest.main()
