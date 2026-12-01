"""Keep the hosted app awake: open it in a real (headless) browser, as a visitor would.

Streamlit Community Cloud puts an app to sleep after 12 hours with no visitors, and a plain HTTP request doesn't
count as a visit. A scheduled GitHub Action (.github/workflows/keep-awake.yml) runs this every few hours. If the app
is already asleep, it presses the wake-up button and waits until the sign-in screen is back. It never signs in, so
no data is read and nothing is changed.

Run by hand: pip install playwright && python -m playwright install chromium && python scripts/keep_awake.py
"""
from __future__ import annotations

import re
import sys

from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import sync_playwright

URL = "https://saffron-valley.streamlit.app/"
WAKE = re.compile(r"get this app back up|wake .*up", re.I)


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(URL, wait_until="domcontentloaded", timeout=120_000)
        page.wait_for_timeout(5_000)
        woke = False
        button = page.get_by_role("button", name=WAKE)
        if button.count():
            button.first.click()
            woke = True
            print("The app was asleep: pressed the wake-up button.")
        try:  # the app runs inside an iframe; its sign-in screen means it's up
            page.frame_locator('iframe[title="streamlitApp"]').locator('input[type="password"]').first.wait_for(
                timeout=300_000)
        except PWTimeout:
            print("The app didn't show its sign-in screen within 5 minutes.")
            page.screenshot(path="keep-awake-failure.png")
            browser.close()
            return 1
        print("The app is up" + (" again." if woke else ", and was already awake."))
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
