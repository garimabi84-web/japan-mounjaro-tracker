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
