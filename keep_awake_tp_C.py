
import os
import time
from playwright.sync_api import sync_playwright

URL = os.environ["APP_URL"]

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    try:
        print("Opening Streamlit application...")

        page.goto(
            URL,
            wait_until="domcontentloaded",
            timeout=120000
        )

        page.wait_for_timeout(8000)

        wake = page.get_by_role(
            "button",
            name="Yes, get this app back up!"
        )

        if wake.count() > 0:
            print("App is sleeping. Waking it up...")
            wake.click(timeout=30000)

            # Wait for Streamlit to finish waking up
            wake.wait_for(state="hidden", timeout=180000)

            print("App wake-up successful.")

        else:
            print("App is already awake.")

        # Keep browser connected for additional traffic
        page.wait_for_timeout(30000)

        print("Keep-awake job completed successfully.")

    finally:
        browser.close()
