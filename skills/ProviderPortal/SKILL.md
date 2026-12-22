---
name: ProviderPortal
description: Open the Performant RAC QA Provider Portal in a visible browser, accept the Security Notice ("I Agree"), prompt for a userid and password, and pre-fill the login form including the CAPTCHA (which you read from the browser and type). Stops with the browser open so you click Login yourself. Triggers on "ProviderPortal", "open the provider portal", "launch the provider portal", "log in to the provider portal", "performant portal".
---

# ProviderPortal — open the portal, agree, and pre-fill login

Automates the tedious first steps of signing in to the Performant RAC QA Provider Portal
using Playwright (Chromium), then hands control back to you.

## What it does

1. Launches a **visible** Chromium window at the Security Notice page
   (`https://performantracqa.dcswins.com/SecurityNotice.aspx`).
2. Clicks **"I Agree"** (`input#btnLogin`) and waits for the Login page (`Login.aspx`).
3. Prompts you **in the terminal** for the **userid** and **password** and fills
   `#txtUserName` / `#txtPass`. The password is read with `getpass` — never echoed,
   never stored, never logged.
4. The **CAPTCHA** is a server-rendered image (`Captcha.aspx`); its value is not in the
   page HTML, so the script asks you to **read it from the visible browser and type it**,
   then fills `#txtCaptcha`.
5. **Stops with the browser open** — by default it does **not** click Login; you review
   and submit yourself. Pass `--submit` to have it click Login for you after the CAPTCHA.
   Press Enter in the terminal when done to close the browser.

## Important — run it in your own terminal

This is an interactive, human-present workflow: you must **see** the browser to read the
CAPTCHA, and you type credentials at a prompt. Run it from a real terminal (PowerShell),
not through a non-interactive automation step.

## How to run

One-time setup (already done on this machine):

```
py.exe -m pip install playwright
py.exe -m playwright install chromium
```

Then, from the project root:

```
py.exe .claude\skills\ProviderPortal\scripts\provider_portal.py
```

Options:

- `--submit` — also click **Login** after the CAPTCHA is filled (default: stop and let
  you submit). If the CAPTCHA was mistyped you'll simply stay on the login page.
- `--url <URL>` — start from a different Security Notice URL (default is the QA portal).
- `--timeout <ms>` — navigation timeout (default 60000).
- `--headless` — run without a window (NOT recommended: you can't see the CAPTCHA).

## Selectors (discovered from the live QA site)

| Where | Element | Selector |
|-------|---------|----------|
| Security Notice | "I Agree" button | `input#btnLogin` (value "I Agree") |
| Login page | Userid | `#txtUserName` |
| Login page | Password | `#txtPass` |
| Login page | CAPTCHA box | `#txtCaptcha` |
| Login page | CAPTCHA image | `img[src*="Captcha.aspx"]` |
| Login page | Login button | `input#btnLogin` (value "Login") — **not clicked**, you submit |

## Notes for Claude

- Because it prompts for credentials and needs a visible browser, **tell the user to run
  it in their own terminal** rather than running it through a non-interactive tool call.
- Never ask the user to paste their password into the chat; the script's `getpass` prompt
  handles it locally.
- If the login layout changes and `#txtUserName` isn't found, the script says so and
  leaves the browser open instead of failing silently — update the selectors here.
