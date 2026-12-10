#!/usr/bin/env bash
set -euo pipefail
python -m compileall -q .
python tools/check_hardcoding.py
python discover.py --self-test
python national_sources.py --self-test
python price_engine_v2.py
python price_integrity.py
python strict_price_parser.py
python strict_price_parser.py --browser-self-test
python enrich_official.py --self-test
python collect_promotions.py --self-test
python x_image_ocr.py
python clinic_notices.py --self-test
python scan_changes.py --self-test
python -m unittest discover -s tests -v
python build.py
python tools/validate_site.py
python tests/browser_ui.py
python tests/web_preview.py
