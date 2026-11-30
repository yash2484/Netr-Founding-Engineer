"""Optional browser acceptance checks for an already-running Peakfuel UI."""

from __future__ import annotations

import argparse
import re
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:5173")
    parser.add_argument("--screenshots-dir")
    parser.add_argument(
        "--check-unavailable",
        action="store_true",
        help=(
            "Submit one ask-box request and require the API's "
            "provider-unavailable response."
        ),
    )
    args = parser.parse_args()
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP browser: system Playwright Python package is not installed")
        return 0

    failures: list[str] = []
    page_errors: list[str] = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            page.goto(args.url, wait_until="domcontentloaded", timeout=15000)
            page.get_by_role("heading", level=1).wait_for(timeout=15000)
            page.get_by_role("button", name=re.compile("Evidence")).wait_for(
                timeout=5000
            )
            print("PASS page-load: Peakfuel heading and Evidence control are present")

            evidence = page.get_by_role("button", name=re.compile("Evidence")).first
            evidence.click()
            page.get_by_role("dialog").wait_for(timeout=5000)
            page.get_by_role("button", name=re.compile("Load rows")).click()
            page.get_by_role("dialog").get_by_text(
                re.compile(r"\d+ rows in this snapshot")
            ).wait_for(timeout=10000)
            next_page = page.get_by_role("button", name="Load next page")
            if next_page.count() == 0:
                failures.append("evidence did not expose a next page")
            else:
                with page.expect_response(
                    re.compile(r"/api/evidence.*offset=100"), timeout=10000
                ):
                    next_page.click()
                page.get_by_role("dialog").get_by_text(re.compile(r"101[–-]")).wait_for(
                    timeout=10000
                )
            page.keyboard.press("Escape")
            if page.get_by_role("dialog").count() != 0:
                failures.append("Escape did not close evidence dialog")
            elif page.evaluate(
                "document.activeElement?.textContent"
            ) and "Evidence" not in page.evaluate(
                "document.activeElement?.textContent"
            ):
                failures.append("focus did not return to Evidence control")
            else:
                print(
                    "PASS evidence: loaded first page, next offset 100, "
                    "Escape restored focus"
                )

            def set_scope(depth: str) -> str:
                page.locator("#scope-start").fill("2026-11-09")
                page.locator("#scope-end").fill("2026-11-09")
                page.wait_for_timeout(1000)
                depth_control = page.locator("#scope-depth")
                if depth_control.input_value() != depth:
                    with page.expect_response(
                        re.compile(r"/api/dashboard(?:\?|$)"), timeout=10000
                    ):
                        depth_control.select_option(depth)
                page.get_by_role("heading", level=1).wait_for(timeout=5000)
                page.wait_for_timeout(500)
                return page.locator(".coverage-band").inner_text()

            first = set_scope("first_screen")
            full = set_scope("full_search")
            if (
                "first-screen eligible" not in first
                or "full-search eligible" not in full
                or "partial" not in full.lower()
            ):
                failures.append(
                    "Nov 9 first-screen/full-search health did not render "
                    "expected coverage states"
                )
            else:
                print(
                    "PASS filters: Nov 9 first-screen and full-search health "
                    "render distinct coverage"
                )

            page.set_viewport_size({"width": 390, "height": 844})
            overflow = page.evaluate(
                "document.documentElement.scrollWidth > window.innerWidth + 1"
            )
            if overflow:
                failures.append("mobile viewport has horizontal overflow")
            else:
                print("PASS mobile: no horizontal overflow at 390px")

            if args.check_unavailable:
                page.locator("#ask-question").fill("What changed?")
                page.get_by_role("button", name=re.compile(r"^Ask")).click()
                page.get_by_role("alert").get_by_text(
                    re.compile("provider|key|unavailable", re.I)
                ).wait_for(timeout=10000)
                print(
                    "PASS ask-unavailable: no provider configured and UI "
                    "shows an actionable error"
                )
            else:
                print(
                    "SKIP ask-unavailable: pass --check-unavailable to exercise "
                    "the no-provider UI path"
                )

            if args.screenshots_dir:
                page.screenshot(
                    path=f"{args.screenshots_dir}/desktop.png", full_page=True
                )
                print(f"INFO screenshots: saved under {args.screenshots_dir}")
            browser.close()
    except (PlaywrightError, PlaywrightTimeoutError, OSError) as exc:
        failures.append(str(exc))

    if page_errors:
        failures.append("page errors: " + "; ".join(page_errors))
    if failures:
        for failure in failures:
            print(f"FAIL browser: {failure}", file=sys.stderr)
        return 1
    print("SUMMARY PASS browser acceptance")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
