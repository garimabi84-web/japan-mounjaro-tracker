"""Dated source annotations for unresolved layouts. Never used for pricing."""
import csv
from official_navigation import safe_link

CATEGORIES = ('판매가·수량 후보', '조건·변경가 확인', '판매 단위·용량 미확인',
              '타 약품·보험·기타 비용', '약값 연결 근거 부족')


SCREENING = ('12펜·3개월 총액 후보', '단가 환산 후보', '조건 확인 필요', '비교 근거 부족')


def load_reviews(path, categories=CATEGORIES):
    reviews = {}
    with path.open(encoding='utf-8-sig', newline='') as stream:
        for item in csv.DictReader(stream):
            if item['category'] not in categories or item['id'] in reviews:
                raise ValueError(f"Invalid layout review: {item['id']}")
            reviews[item['id']] = item
    return reviews


def matching_review(row, reviews):
    item = reviews.get(row['id'])
    scan = row.get('website_collection', {})
    if not item or not scan.get('checked_at') or scan['checked_at'] != item['source_checked_at']:
        return None
    url = item['source_url']
    base = scan.get('url')
    if base and url and any(safe_link(base, p.get('url')) == url
                            for p in scan.get('page_diagnostics', [])):
        return item
    return None
