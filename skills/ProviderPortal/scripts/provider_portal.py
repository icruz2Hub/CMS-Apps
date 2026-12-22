"""Open the Performant Provider Portal, accept the security notice, and pre-fill login.

Flow:
  1. Launch a **visible** Chromium window and go to the Security Notice page.
  2. Click the "I Agree" button and wait for the Login page.
  3. Prompt (in this terminal) for the userid and password, and fill them in.
  4. Show the CAPTCHA in the browser and prompt you to type the characters you see;
     fill that into the CAPTCHA box.
  5. Stop with the browser left open so YOU can review and click "Login" yourself.

Credentials are read with getpass (never echoed) and are not stored or logged.
This is an interactive, human-present workflow: run it from your own terminal so you
can see the browser and read the CAPTCHA.

Selectors (discovered from the live QA site):
  Security notice : input#btnLogin  (value "I Agree")
  Login page      : #txtUserName / #txtPass / #txtCaptcha ; submit input#btnLogin
  CAPTCHA image   : <img src="Captcha.aspx">  (server-rendered; value not in the DOM)
"""

from __future__ import annotations

import argparse
import getpass
import sys

from playwright.sync_api import sync_playwright

SECURITY_URL = "https://performantracqa.dcswins.com/SecurityNotice.aspx"
AGREE_BTN = "#btnLogin"          # on the Security Notice page (value "I Agree")
USER_INPUT = "#txtUserName"
PASS_INPUT = "#txtPass"
CAPTCHA_INPUT = "#txtCaptcha"
CAPTCHA_IMG = "img[src*='Captcha.aspx' i]"
LOGIN_BTN = "#btnLogin"          # on the Login page (value "Login")


def main() -> int:
    ap = argparse.ArgumentParser(description="Open Provider Portal, agree, and pre-fill login.")
    ap.add_argument("--url", default=SECURITY_URL, help="Security Notice URL to start from")
    ap.add_argument("--headless", action="store_true",
                    help="Run without a visible window (NOT recommended — you must see the CAPTCHA)")
    ap.add_argument("--submit", action="store_true",
                    help="Also click Login after the CAPTCHA is filled (default: stop and let you submit)")
    ap.add_argument("--timeout", type=int, default=60000, help="Navigation timeout in ms")
    args = ap.parse_args()

    if args.headless:
        print("WARNING: --headless means you cannot see the CAPTCHA image to type it.")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=args.headless)
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()

        print(f"Opening {args.url}")
        page.goto(args.url, wait_until="domcontentloaded", timeout=args.timeout)

        # Step 2 — click "I Agree" (an ASP.NET postback) and wait for the Login page.
        print('Clicking "I Agree"...')
        try:
            with page.expect_navigation(wait_until="domcontentloaded", timeout=args.timeout):
                page.locator(AGREE_BTN).click(timeout=15000)
        except Exception as e:  # noqa: BLE001
            print(f"! Could not confirm navigation after I Agree: {str(e)[:160]}")
        page.wait_for_load_state("networkidle", timeout=args.timeout)
        print(f"Now on: {page.url}")

        if page.locator(USER_INPUT).count() == 0:
            print("! Login fields not found — the page layout may have changed. Leaving browser open.")
            _pause_until_close()
            context.close()
            browser.close()
            return 1

        # Step 3 — credentials (prompted here, never echoed / stored).
        userid = input("Enter userid: ").strip()
        password = getpass.getpass("Enter password (hidden): ")
        page.fill(USER_INPUT, userid)
        page.fill(PASS_INPUT, password)
        print("Userid and password filled.")

        # Step 4 — CAPTCHA: you read it from the visible browser and type it here.
        if page.locator(CAPTCHA_INPUT).count() > 0:
            try:
                page.locator(CAPTCHA_IMG).first.scroll_into_view_if_needed(timeout=5000)
            except Exception:  # noqa: BLE001
                pass
            captcha = input("Look at the CAPTCHA in the browser and type it here: ").strip()
            page.fill(CAPTCHA_INPUT, captcha)
            print("CAPTCHA filled.")
        else:
            print("! No CAPTCHA field on this page — skipping.")

        # Step 5 — submit or hand back to the user.
        if args.submit:
            print("\nAll fields filled. Clicking 'Login' (--submit)...")
            try:
                with page.expect_navigation(wait_until="domcontentloaded", timeout=args.timeout):
                    page.locator(LOGIN_BTN).click(timeout=15000)
                page.wait_for_load_state("networkidle", timeout=args.timeout)
            except Exception as e:  # noqa: BLE001
                print(f"! Could not confirm navigation after Login: {str(e)[:160]}")
            print(f"Now on: {page.url}  (if the CAPTCHA was wrong, you may still be on the login page)")
        else:
            print("\nAll fields filled. Review the browser and click 'Login' yourself.")
        _pause_until_close()
        context.close()
        browser.close()
    return 0


def _pause_until_close() -> None:
    try:
        input("Press Enter here when you're done to close the browser... ")
    except EOFError:
        # Non-interactive stdin (e.g. run by an automation harness): keep it simple.
        print("(no interactive stdin; closing)")


if __name__ == "__main__":
    sys.exit(main())
