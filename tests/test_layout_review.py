import unittest
from pathlib import Path
from layout_review import load_reviews, matching_review, CATEGORIES


class LayoutReviewTest(unittest.TestCase):
    def test_scan_binding(self):
        url = 'https://clinic.example/menu'
        item = dict(source_url=url, source_checked_at='a')
        scan = dict(checked_at='a', url=url, page_diagnostics=[dict(url=url)])
        row = dict(id='clinic', website_collection=scan)
        reviews = {'clinic': item}
        self.assertEqual(matching_review(row, reviews), item)
        for change in [dict(checked_at='b'), dict(page_diagnostics=[]),
                       dict(url='https://other.example/'), dict(checked_at=None)]:
            self.assertIsNone(matching_review(dict(row, website_collection={**scan, **change}), reviews))

    def test_review_fields_and_filters(self):
        root = Path(__file__).resolve().parents[1]
        reviews = load_reviews(root/'data/layout_observations.csv')
        for item in reviews.values():
            self.assertTrue(all(item.values()))
        html = (root/'index.template.html').read_text()
        for category in CATEGORIES:
            self.assertIn(f'value="layout-{category}"', html)

    def test_screening_is_bound_to_a_dated_source(self):
        from layout_review import SCREENING
        root = Path(__file__).resolve().parents[1]
        reviews = load_reviews(root/'data/layout_observations.csv')
        screened = load_reviews(root/'data/layout_screening.csv', SCREENING)
        html = (root/'index.template.html').read_text()
        for key, result in screened.items():
            self.assertTrue(all(result.values()))
            for field in ('source_url','source_checked_at'):
                self.assertEqual(result[field],reviews[key][field])
            self.assertIn(f'value="layout-screen-{result["category"]}"',html)
