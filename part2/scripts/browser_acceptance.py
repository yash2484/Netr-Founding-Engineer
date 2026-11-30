"""Optional browser acceptance checks for an already-running Peakfuel UI."""

from __future__ import annotations

import argparse
import re
import sys

PAGES = [
    ("today", "Today", None),
    ("visibility", "Visibility", "Visibility over time"),
    ("moves", "Shelf moves", "Shelf moves"),
    ("stock", "Stock", "Stock"),
    ("trust", "Data trust", "Data trust"),
]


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
    shots = args.screenshots_dir
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            page.goto(args.url, wait_until="domcontentloaded", timeout=15000)
            page.get_by_role("heading", level=1).wait_for(timeout=15000)
            nav = page.get_by_role("navigation", name="Report pages")
            nav.wait_for(timeout=5000)
            print("PASS page-load: headline and report navigation are present")

            def visit(page_id: str, label: str) -> str:
                nav.get_by_role("link", name=re.compile(f"^{label}")).click()
                page.wait_for_url(re.compile(f"#/{page_id}$"), timeout=5000)
                heading = page.get_by_role("heading", level=1)
                heading.wait_for(timeout=5000)
                return heading.inner_text()

            for page_id, label, title in PAGES:
                text = visit(page_id, label)
                current = nav.get_by_role("link", name=re.compile(f"^{label}"))
                if title and text != title:
                    failures.append(f"{label} page heading was {text!r}")
                elif current.get_attribute("aria-current") != "page":
                    failures.append(f"{label} link is not marked current")
                elif shots:
                    page.screenshot(
                        path=f"{shots}/desktop-{page_id}.png", full_page=True
                    )
            print("PASS navigation: five sidebar pages load with hash routes")

            visit("trust", "Data trust")
            trigger = page.get_by_role("button", name="Evidence: inspect cells query")
            trigger.click()
            dialog = page.get_by_role("dialog")
            dialog.wait_for(timeout=5000)
            page.get_by_role("button", name="Load rows").click()
            dialog.get_by_text(re.compile(r"\d+ rows in this snapshot")).wait_for(
                timeout=10000
            )
            next_page = page.get_by_role("button", name="Load next page")
            if next_page.count() == 0:
                failures.append("evidence did not expose a next page")
            else:
                with page.expect_response(
                    re.compile(r"/api/evidence.*offset=100"), timeout=10000
                ):
                    next_page.click()
                dialog.get_by_text(re.compile(r"101[–-]")).wait_for(timeout=10000)
            page.keyboard.press("Escape")
            focused = page.evaluate(
                "document.activeElement?.getAttribute('aria-label')"
            )
            if page.get_by_role("dialog").count() != 0:
                failures.append("Escape did not close evidence dialog")
            elif focused != "Evidence: inspect cells query":
                failures.append(
                    f"focus returned to {focused!r}, not the evidence control"
                )
            else:
                print(
                    "PASS evidence: loaded first page, next offset 100, "
                    "Escape restored focus"
                )

            def trust_stats(depth_label: str) -> list[int]:
                page.locator("input[name='start']").fill("2026-11-09")
                page.locator("input[name='end']").fill("2026-11-09")
                page.wait_for_timeout(800)
                radio = page.get_by_role("radio", name=depth_label)
                if not radio.is_checked():
                    with page.expect_response(
                        re.compile(r"/api/dashboard(?:\?|$)"), timeout=10000
                    ):
                        page.locator("label.segment-option", has=radio).click()
                page.wait_for_timeout(500)
                text = page.get_by_role("list", name="Coverage summary").inner_text()
                return [int(value) for value in re.findall(r"^(\d+)$", text, re.M)]

            first = trust_stats("First screen")
            full = trust_stats("Full search")
            if (
                len(first) < 3
                or len(full) < 3
                or not first[1] > first[2]
                or first[:3] != full[:3]
            ):
                failures.append(
                    "Nov 9 coverage did not separate first-screen and "
                    f"full-search: {first} {full}"
                )
            else:
                print(
                    "PASS filters: Nov 9 keeps "
                    f"{first[1]} first-screen and {first[2]} full-search eligible cells"
                )
            page.get_by_role("button", name="Reset scope").click()
            page.wait_for_timeout(800)

            page.keyboard.press("/")
            question = page.get_by_role("textbox", name="Question")
            question.wait_for(timeout=3000)
            if not question.evaluate("element => element === document.activeElement"):
                failures.append("slash shortcut did not focus the question box")
            elif args.check_unavailable:
                question.fill("What changed?")
                page.get_by_role("button", name="Ask", exact=True).click()
                page.get_by_role("alert").get_by_text(
                    re.compile("provider|key|unavailable", re.I)
                ).wait_for(timeout=10000)
                print(
                    "PASS ask: slash opens the panel; no provider configured and "
                    "the UI shows an actionable error"
                )
            else:
                print("PASS ask: slash opens the panel and focuses the question")
            if shots:
                page.screenshot(path=f"{shots}/desktop-ask.png", full_page=False)
            page.keyboard.press("Escape")

            page.get_by_role("button", name="Collapse sidebar").click()
            page.wait_for_timeout(400)
            width = nav.bounding_box()["width"] if nav.bounding_box() else 0
            if width > 100:
                failures.append(f"collapsed sidebar is still {width}px wide")
            else:
                print(f"PASS sidebar: collapses to {width:.0f}px")
            page.get_by_role("button", name="Expand sidebar").click()

            page.set_viewport_size({"width": 390, "height": 844})
            for page_id, label, _title in PAGES:
                visit(page_id, label)
                if page.evaluate(
                    "document.documentElement.scrollWidth > window.innerWidth + 1"
                ):
                    failures.append(f"mobile {label} page has horizontal overflow")
                if shots and page_id in {"today", "stock"}:
                    page.screenshot(
                        path=f"{shots}/mobile-{page_id}.png", full_page=True
                    )
            box = nav.bounding_box()
            if not box or box["y"] < 844 - 80:
                failures.append("mobile navigation is not docked at the bottom")
            else:
                print("PASS mobile: bottom navigation, no horizontal overflow at 390px")
            browser.close()
            if shots:
                print(f"INFO screenshots: saved under {shots}")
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
