
import os
import sys
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

URL = os.environ["APP_URL"]

def wake_streamlit_app():

    print(f"Opening Streamlit application: {URL}")

    with sync_playwright() as p:

        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        try:
            page.goto(
                URL,
                wait_until="domcontentloaded",
                timeout=120000
            )

            # Allow Streamlit to render its initial page
            page.wait_for_timeout(10000)

            wake_button = page.get_by_role(
                "button",
                name="Yes, get this app back up!",
                exact=True
            )

            if wake_button.count() > 0 and wake_button.is_visible():

                print("Application is sleeping. Sending wake-up request...")

                wake_button.click(timeout=30000)

                try:
                    wake_button.wait_for(
                        state="hidden",
                        timeout=180000
                    )
                    print("Application wake-up successful.")

                except PlaywrightTimeoutError:
                    raise RuntimeError(
                        "Wake-up button did not disappear within 180 seconds."
                    )

            else:
                print("Application is already awake.")

            # Allow the application to finish loading
            page.wait_for_timeout(15000)

            print(f"Successfully visited: {URL}")

        finally:
            browser.close()


if __name__ == "__main__":

    try:
        wake_streamlit_app()
        print("Keep-awake task completed successfully.")

    except Exception as error:
        print(f"ERROR: {error}")
        sys.exit(1)
