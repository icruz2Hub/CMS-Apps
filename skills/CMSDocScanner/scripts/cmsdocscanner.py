r"""CMSDocScanner — launch Performant DocScanner.exe, log in, connect to QA.

Steps (in order):
  1. Launch C:\Program Files\Performant\DocScanner\DocScanner.exe.
  2. The window titled "Login" opens on a **Security Warning** panel — click
     Continue (btnContinue) to reveal the credential panel.
  3. Fill User ID (txtUserID) / Password (txtPassword) from .dsn.creds (UID / PWD).
  4. In the "Connecting to" combo (cboList), select the **7th** entry —
     "C) QA (CMS)", alias qca, the QA environment.
  5. Click Login (btnLogin) and leave DocScanner running.

Why the 7th entry is QA: the combo is populated from DataSource.xml in document
order (the four Humana instances E-H are declared first, then the CMS ones A-D), so
position 7 is "C) QA (CMS)". Selection is positional per spec, then verified — the
chosen text is logged and a warning is printed if it isn't the expected QA entry.

Control automation ids below were read off the live app (DocScanner 16.0.16.1698)
with --inspect; each has a visible-text fallback.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime

import win32gui
import win32process

# ---------------------------------------------------------------------------
# CONFIG — verified against DocScanner 16.0.16.1698 via --inspect
# ---------------------------------------------------------------------------
APP_DIR = r"C:\Program Files\Performant\DocScanner"
APP_EXE = os.path.join(APP_DIR, "DocScanner.exe")
DATASOURCE_XML = os.path.join(APP_DIR, "DataSource.xml")

# The login dialog is a modal titled "Login". UIA parents it under the main window, so
# app.windows() never lists it and app.window(title="Login") times out; it is located by
# win32 enumeration filtered to OUR pid instead. The pid filter matters — other apps
# (e.g. WinSCP) also have windows titled "Login".
LOGIN_WINDOW_TITLE = "Login"

CONTINUE_AUTOID = "btnContinue"      # Security Warning -> Continue
CONTINUE_TEXTS = ["Continue", "&Continue"]
USERID_AUTOID = "txtUserID"
PASSWORD_AUTOID = "txtPassword"
ENV_COMBO_AUTOID = "cboList"         # labelled "Connecting to"
LOGIN_BUTTON_AUTOID = "btnLogin"
LOGIN_BUTTON_TEXTS = ["Login", "Log In", "&Login"]

# The environment to pick: the 7th item (1-based) in the "Connecting to" list.
ENV_OPTION_NUMBER = 7
# What position 7 is expected to be. Used only to VERIFY the selection (substring,
# case-insensitive) — never to override the positional choice.
ENV_EXPECTED_TEXT = "QA (CMS)"

LAUNCH_WAIT = 3          # seconds to let the process create its first window
WINDOW_TIMEOUT = 60      # seconds to wait for the Login window to appear
PANEL_PAUSE = 1.5        # settle time after switching panels / selecting


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Credentials (.dsn.creds — the same file/format the DB tooling uses)
# ---------------------------------------------------------------------------
def find_creds() -> str:
    """Walk up from the script dir and CWD looking for .dsn.creds."""
    for seed in (os.path.dirname(os.path.abspath(__file__)), os.getcwd()):
        d = seed
        while True:
            cand = os.path.join(d, ".dsn.creds")
            if os.path.isfile(cand):
                return cand
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent
    raise FileNotFoundError(".dsn.creds not found (walked up from script dir and CWD)")


def read_creds(path: str) -> dict:
    creds = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if "=" in line:
                k, v = line.split("=", 1)
                creds[k.strip().upper()] = v.strip()
    if "UID" not in creds or "PWD" not in creds:
        raise ValueError(f"{path} must define UID and PWD")
    return creds


# ---------------------------------------------------------------------------
# Environment list from DataSource.xml — reported so the position is auditable
# ---------------------------------------------------------------------------
def datasource_instances(path: str = DATASOURCE_XML) -> list[tuple[str, str]]:
    """[(MenuText, Alias)] in document order — the order the combo lists them."""
    try:
        root = ET.parse(path).getroot()
    except Exception as e:  # noqa: BLE001
        log(f"! Could not read {path}: {str(e)[:120]}")
        return []
    out = []
    for inst in root.iter("Instance"):
        menu = (inst.findtext("MenuText") or "").strip()
        alias = (inst.findtext("Alias") or "").strip()
        if menu:
            out.append((menu, alias))
    return out


def report_expected_environment(option_number: int) -> None:
    items = datasource_instances()
    if not items:
        return
    log(f"DataSource.xml lists {len(items)} environment(s) in document order:")
    for i, (menu, alias) in enumerate(items, start=1):
        marker = "   <-- will select" if i == option_number else ""
        log(f"    {i}. {menu}  [{alias}]{marker}")
    if not 1 <= option_number <= len(items):
        log(f"! Option #{option_number} is out of range for {len(items)} environments")


# ---------------------------------------------------------------------------
# Window / control lookup
# ---------------------------------------------------------------------------
def find_window_by_title(pid: int, title: str, timeout: int):
    """Wait for a visible top-level window with this title in THIS process; wrap it for UIA.

    Uses raw win32 enumeration because UIA nests the modal under the main window (so
    pywinauto's app.windows() / app.window(title=...) do not see it).
    """
    from pywinauto.controls.uiawrapper import UIAWrapper
    from pywinauto.uia_element_info import UIAElementInfo

    want = title.strip().lower()
    deadline = time.time() + timeout
    while time.time() < deadline:
        found = []

        def enum(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return True
            _, wpid = win32process.GetWindowThreadProcessId(hwnd)
            if wpid != pid:
                return True
            if win32gui.GetWindowText(hwnd).strip().lower() == want:
                found.append(hwnd)
                return False
            return True

        win32gui.EnumWindows(enum, None)
        if found:
            return UIAWrapper(UIAElementInfo(found[0]))
        time.sleep(0.5)
    return None


def visible_window_titles(pid: int) -> list[str]:
    """Titles of this process's visible top-level windows (for reporting)."""
    out: list[str] = []

    def enum(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            _, wpid = win32process.GetWindowThreadProcessId(hwnd)
            if wpid == pid:
                t = win32gui.GetWindowText(hwnd).strip()
                if t:
                    out.append(t)
        return True

    win32gui.EnumWindows(enum, None)
    return out


def find_ctrl(win, auto_id: str | None, texts: list[str] | None = None,
              control_type: str | None = None):
    """Locate a descendant by automation id first, then by visible name. None if absent.

    Works off descendants() because `win` is a wrapper (not a WindowSpecification), so
    child_window() is unavailable.
    """
    try:
        kids = win.descendants()
    except Exception as e:  # noqa: BLE001
        log(f"! Could not enumerate controls: {str(e)[:120]}")
        return None

    if auto_id:
        for c in kids:
            try:
                if c.element_info.automation_id == auto_id:
                    return c
            except Exception:
                pass

    wanted = [t.replace("&", "").strip().lower() for t in (texts or [])]
    for want in wanted:  # preserve caller's preference order
        for c in kids:
            try:
                ei = c.element_info
                if control_type and ei.control_type != control_type:
                    continue
                if (ei.name or "").replace("&", "").strip().lower() == want:
                    return c
            except Exception:
                pass
    return None


def click(win, label: str, auto_id: str | None, texts: list[str] | None = None,
          control_type: str = "Button") -> None:
    ctrl = find_ctrl(win, auto_id, texts, control_type)
    if ctrl is None:
        raise RuntimeError(f"Could not find '{label}' (auto_id={auto_id}, texts={texts}). "
                           f"Run with --inspect and update CONFIG.")
    try:
        ctrl.click_input()
    except Exception:
        ctrl.invoke()  # UIA fallback
    log(f"Clicked {label}")
    time.sleep(PANEL_PAUSE)


def set_text(win, label: str, auto_id: str, value: str, secret: bool = False) -> None:
    ctrl = find_ctrl(win, auto_id)
    if ctrl is None:
        raise RuntimeError(f"Could not find the {label} field (auto_id={auto_id}). "
                           f"Run with --inspect and update CONFIG.")
    ctrl.set_focus()
    try:
        ctrl.set_edit_text(value)
    except Exception:
        ctrl.type_keys(value, with_spaces=True)
    log(f"Filled {label}" + ("" if secret else f" = {value!r}"))


# ---------------------------------------------------------------------------
# Environment selection
# ---------------------------------------------------------------------------
def combo_items(combo) -> list[str]:
    """Item texts of the combo, best-effort ([] if unavailable)."""
    try:
        vals = [str(v) for v in combo.texts() if str(v).strip()]
        if vals:
            return vals
    except Exception:
        pass
    try:
        return [c.window_text() for c in combo.descendants(control_type="ListItem")
                if c.window_text().strip()]
    except Exception:
        return []


def selected_text(combo) -> str:
    for getter in ("selected_text", "window_text"):
        try:
            val = getattr(combo, getter)()
            if val and str(val).strip():
                return str(val).strip()
        except Exception:
            pass
    return ""


def select_environment(win, option_number: int, expected: str) -> bool:
    """Select the Nth (1-based) entry of the "Connecting to" combo.

    Positional per spec; the result is logged and checked against `expected` so a
    reordered list surfaces as a warning rather than a silent wrong environment.
    """
    combo = find_ctrl(win, ENV_COMBO_AUTOID, ["Connecting to"], "ComboBox")
    if combo is None:
        log(f"! Environment combo not found (auto_id={ENV_COMBO_AUTOID}) — check --inspect")
        return False

    items = combo_items(combo)
    if items:
        log(f'"Connecting to" list has {len(items)} item(s):')
        for i, it in enumerate(items, start=1):
            log(f"    {i}. {it}{'   <-- selecting' if i == option_number else ''}")
    idx = option_number - 1
    if items and not 0 <= idx < len(items):
        log(f"! Option #{option_number} out of range (list has {len(items)} items)")
        return False

    ok = False
    for attempt in ("index", "text"):
        try:
            combo.select(idx if attempt == "index" else items[idx])
            ok = True
            break
        except Exception as e:  # noqa: BLE001
            log(f"  select by {attempt} failed: {str(e)[:100]}")
    if not ok:
        log("! Could not select the environment — check --inspect")
        return False

    time.sleep(PANEL_PAUSE)
    chosen = selected_text(combo) or (items[idx] if items else "")
    log(f"Selected environment #{option_number}: {chosen or '(text unavailable)'}")
    if chosen and expected.lower() not in chosen.lower():
        log(f"! WARNING: {chosen!r} does not contain {expected!r} — the list order may "
            f"have changed. Verify the environment before using the session.")
        return False
    return True


# ---------------------------------------------------------------------------
# Inspection
# ---------------------------------------------------------------------------
def dump_controls(win, label: str) -> None:
    print(f"\n===== controls: {label} =====", flush=True)
    for i, c in enumerate(win.descendants()):
        ei = c.element_info
        try:
            is_pw = bool(ei.element.CurrentIsPassword)
        except Exception:
            is_pw = False
        try:
            r = c.rectangle()
            pos = f"T{r.top},L{r.left}"
        except Exception:
            pos = "?"
        name = (ei.name or "").replace("\r\n", " ")[:70]
        print(f"{i:3} type={ei.control_type:<12} auto_id={str(ei.automation_id):<20} "
              f"pw={str(is_pw):<5} {pos:<14} name={name!r}", flush=True)
    for combo in win.descendants(control_type="ComboBox"):
        print(f"\nComboBox auto_id={combo.element_info.automation_id!r} items:", flush=True)
        for i, it in enumerate(combo_items(combo), start=1):
            print(f"  {i}. {it}", flush=True)


# ---------------------------------------------------------------------------
# Main flow
# ---------------------------------------------------------------------------
def drive_app(creds: dict, inspect: bool, option_number: int, submit: bool) -> int:
    from pywinauto import Application

    if not os.path.isfile(APP_EXE):
        log(f"! Not found: {APP_EXE}")
        return 2

    log(f"Launching {APP_EXE}")
    app = Application(backend="uia").start(f'"{APP_EXE}"', work_dir=APP_DIR)
    pid = app.process
    time.sleep(LAUNCH_WAIT)

    login = find_window_by_title(pid, LOGIN_WINDOW_TITLE, WINDOW_TIMEOUT)
    if login is None:
        log(f"! No {LOGIN_WINDOW_TITLE!r} window appeared for pid {pid} "
            f"within {WINDOW_TIMEOUT}s")
        return 2
    log(f"Login window found (pid {pid}): {login.window_text()!r}")

    if inspect:
        dump_controls(login, "Login window (Security Warning panel showing)")

    # Panel 1: Security Warning -> Continue reveals the credential fields.
    cont = find_ctrl(login, CONTINUE_AUTOID, CONTINUE_TEXTS, "Button")
    if cont is not None:
        try:
            cont.click_input()
        except Exception:
            cont.invoke()
        log("Clicked Continue (Security Warning)")
        time.sleep(PANEL_PAUSE)
    else:
        log("! No Continue button found — assuming the credential panel is showing")

    if inspect:
        dump_controls(login, "Login window (credential panel)")
        log("Inspect mode — no credentials entered, Login NOT clicked.")
        return 0

    # Panel 2: credentials + environment.
    set_text(login, "User ID", USERID_AUTOID, creds["UID"])
    set_text(login, "Password", PASSWORD_AUTOID, creds["PWD"], secret=True)
    env_ok = select_environment(login, option_number, ENV_EXPECTED_TEXT)

    if not submit:
        log("--no-submit: form is filled; Login NOT clicked.")
        return 0
    if not env_ok:
        log("! Environment not confirmed — NOT clicking Login. Re-run with --inspect, "
            "or pass --env-option to choose explicitly.")
        return 3

    click(login, "Login", LOGIN_BUTTON_AUTOID, LOGIN_BUTTON_TEXTS)
    time.sleep(3)

    # Report what came up: the main window, plus any dialog (e.g. a login failure).
    for title in visible_window_titles(pid):
        log(f"Window now open: {title!r}")
    if find_window_by_title(pid, LOGIN_WINDOW_TITLE, timeout=1) is not None:
        log("! The Login window is still open — the login may have been rejected. "
            "Check the app for an error message.")
        return 4

    log("DocScanner is left running.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="CMSDocScanner — launch DocScanner.exe, log in, connect to QA (CMS).")
    ap.add_argument("--env-option", type=int, default=ENV_OPTION_NUMBER,
                    help=f'1-based position in "Connecting to" '
                         f"(default {ENV_OPTION_NUMBER} = C) QA (CMS))")
    ap.add_argument("--no-submit", action="store_true",
                    help="Fill the form and select the environment but do NOT click Login")
    ap.add_argument("--inspect", action="store_true",
                    help="Launch and dump control identifiers, then exit (no credentials entered)")
    ap.add_argument("--creds", help="Path to .dsn.creds (default: search upward)")
    args = ap.parse_args()

    creds = {} if args.inspect else read_creds(args.creds or find_creds())
    report_expected_environment(args.env_option)
    return drive_app(creds, args.inspect, args.env_option, submit=not args.no_submit)


if __name__ == "__main__":
    sys.exit(main())
