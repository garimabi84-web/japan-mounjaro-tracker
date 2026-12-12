"""Smoke-test the public tracker in a fresh mobile browser session."""
import sys

from playwright.sync_api import expect, sync_playwright


def main(url, run_id):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(**p.devices["Pixel 7"])
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            response = page.goto(url, wait_until="domcontentloaded", timeout=60000)
            assert response and response.ok, f"Public page returned {response}"
            expect(page.locator("#deploymentstamp")).to_contain_text(
                f"버전: {run_id}", timeout=30000
            )
            records = page.locator("#tbody tr.record")
            expect(records.first).to_be_visible(timeout=60000)
            assert 1 <= records.count() <= 20
            expect(page.locator("#headerscantime")).not_to_contain_text(
                "확인 중", timeout=30000
            )
            page.locator("#dose").select_option("5")
            expect(records.first).to_be_visible(timeout=30000)
            records.first.locator("button[data-open]").click()
            expect(page.locator("#tbody tr.detail-row .dose-grid")).to_be_visible(
                timeout=60000
            )
            assert not errors, errors
            print("Verified current deployment, initial mobile table, dose filter and lazy detail")
        finally:
            browser.close()


if __name__ == "__main__":
    main(*sys.argv[1:])
