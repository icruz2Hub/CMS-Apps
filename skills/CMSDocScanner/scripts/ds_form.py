"""DocScanner main-screen data entry: F2 radio, claim number + Enter, Description,
Document Type (21st).  Does NOT click Acquire.

'CMD Request from Provider' is deliberately left alone: the app only enables the Yes/No
pair for doc types that carry a CMD request, and the 21st type (MREC - DRcR006XXD) is not
one of them.  Its state is logged for reference only.
"""
from __future__ import annotations

import sys
import time
from datetime import datetime

import win32gui
import win32process
from pywinauto.controls.uiawrapper import UIAWrapper
from pywinauto.uia_element_info import UIAElementInfo

CLAIM_FILE = r"C:\SMOKETEST-APP\CMSDOCSCANNER\CLAIMNUMBER.txt"
DESCRIPTION = "Test"
DOCTYPE_OPTION = 21                # 1-based
# Verify the 21st really is 'MREC - DRcR006XXD || Additional Medical Records, CD - Received'.
# Both tokens must be present: the code alone appears on more than one status variant.
DOCTYPE_EXPECT = ("DRcR006XXD", "Received")
MAIN_TITLE_SUB = "scanning services"


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def main_window():
    hits = []

    def enum(h, _):
        if win32gui.IsWindowVisible(h) and MAIN_TITLE_SUB in win32gui.GetWindowText(h).lower():
            _, pid = win32process.GetWindowThreadProcessId(h)
            hits.append((h, pid, win32gui.GetWindowText(h)))
        return True

    win32gui.EnumWindows(enum, None)
    if not hits:
        raise SystemExit("ERROR: DocScanner main window not found")
    h, pid, t = hits[0]
    log(f"Main window: {t!r} (hwnd={h}, pid={pid})")
    return UIAWrapper(UIAElementInfo(h)), pid


def by_auto_id(kids, auto_id):
    for c in kids:
        try:
            if c.element_info.automation_id == auto_id:
                return c
        except Exception:
            pass
    return None


def value_of(c):
    """The control's real content.  window_text() on these WinForms edits returns the
    neighbouring label, and it also reads back mid-typing — legacy Value is the truth."""
    try:
        v = c.legacy_properties().get("Value")
        if v is not None:
            return str(v)
    except Exception:
        pass
    try:
        return str(c.window_text())
    except Exception:
        return ""


def by_name(kids, name, control_type=None):
    want = name.replace("&", "").strip().lower()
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


def other_windows(pid, exclude_hwnd):
    out = []

    def enum(h, _):
        if win32gui.IsWindowVisible(h) and h != exclude_hwnd:
            _, wpid = win32process.GetWindowThreadProcessId(h)
            if wpid == pid:
                t = win32gui.GetWindowText(h).strip()
                if t:
                    out.append(t)
        return True

    win32gui.EnumWindows(enum, None)
    return out


def main() -> int:
    claim = open(CLAIM_FILE, encoding="utf-8-sig").read().strip()
    log(f"Claim number from {CLAIM_FILE}: {claim!r}")

    win, pid = main_window()
    main_hwnd = win.element_info.handle
    win.set_focus()
    time.sleep(1)
    kids = win.descendants()

    # 1) F2 - Claim Number radio
    radio = by_auto_id(kids, "rbClientAccountId")
    if radio is None:
        log("! F2 radio (rbClientAccountId) not found")
        return 2
    radio.click_input()
    time.sleep(1)
    try:
        log(f"Clicked 'F2 - Claim Number' radio (selected={radio.is_selected()})")
    except Exception:
        log("Clicked 'F2 - Claim Number' radio")

    # 2) Claim number into the shared input, then Enter
    field = by_auto_id(kids, "txtMainCode")
    if field is None:
        log("! Claim number field (txtMainCode) not found")
        return 2
    field.click_input()
    time.sleep(0.3)
    field.type_keys("^a{BACKSPACE}")          # clear any existing content/mask
    field.type_keys(claim, with_spaces=False, pause=0.02)
    time.sleep(1.5)
    got = value_of(field).strip()
    log(f"Typed claim number; field now reads {got!r}")
    if got and claim not in got.replace(" ", ""):
        log(f"! WARNING: field content {got!r} does not contain {claim!r}")

    field.type_keys("{ENTER}")
    log("Pressed Enter to load the claim")
    time.sleep(4)

    extra = other_windows(pid, main_hwnd)
    if extra:
        log(f"! Dialog(s) appeared after Enter: {extra}")

    # Re-enumerate: loading a claim repopulates the form.
    kids = win.descendants()

    # Report what the claim load produced, for verification.
    for label, aid in (("HICN/SSN", "txtSSN"), ("Client", "txtClient"),
                       ("First Name", "txtFirstName"), ("Last Name", "txtLastName"),
                       ("Debtor Status", "txtDebtorStatus"), ("Collector ID", "txtCollectorID"),
                       ("Audit Type", "txtAuditType")):
        c = by_auto_id(kids, aid)
        if c is not None:
            log(f"    {label:<14}= {value_of(c)!r}")

    # 3) Description
    desc = by_auto_id(kids, "txtDesc")
    if desc is None:
        log("! Description field (txtDesc) not found")
        return 2
    desc.click_input()
    time.sleep(0.2)
    try:
        desc.set_edit_text(DESCRIPTION)
    except Exception:
        desc.type_keys("^a{BACKSPACE}")
        desc.type_keys(DESCRIPTION, with_spaces=True)
    time.sleep(0.3)
    log(f"Description = {value_of(desc)!r}")

    # 4) Document Type — the 21st entry
    combo = by_auto_id(kids, "cboDocType")
    if combo is None:
        log("! Document Type combo (cboDocType) not found")
        return 2
    items = [str(x) for x in combo.texts() if str(x).strip()]
    idx = DOCTYPE_OPTION - 1
    if len(items) <= idx:
        log(f"! Document Type has only {len(items)} items")
        return 2
    log(f"Document Type item #{DOCTYPE_OPTION} = {items[idx]!r}")
    missing = [t for t in DOCTYPE_EXPECT if t.lower() not in items[idx].lower()]
    if missing:
        log(f"! WARNING: item #{DOCTYPE_OPTION} is missing {missing!r} — NOT selecting")
        return 3
    # Select with real KEYBOARD input. A programmatic .select() sets the value without
    # firing SelectedIndexChanged, so the app never runs the doc-type change handler and
    # Acquire can then be rejected ("Please check Yes or No for CMD Required.").
    combo.click_input()
    time.sleep(1.0)
    combo.type_keys("{HOME}")
    time.sleep(0.3)
    for _ in range(idx):
        combo.type_keys("{DOWN}")
        time.sleep(0.15)
    combo.type_keys("{ENTER}")
    time.sleep(1.5)
    kids = win.descendants()
    combo = by_auto_id(kids, "cboDocType")
    chosen = combo.selected_text() or ""
    log(f"Document Type selected = {chosen!r}")
    missing = [t for t in DOCTYPE_EXPECT if t.lower() not in chosen.lower()]
    if missing:
        log(f"! selected type is missing {missing!r} — stopping")
        return 3

    # 5) CMD Request from Provider — NOT touched, by design.  Report its state only: for
    # the 21st doc type the app leaves the pair disabled, so there is nothing to click.
    yes = by_auto_id(kids, "chkYes")
    if yes is not None:
        log(f"CMD Request from Provider: not set (Yes enabled={yes.is_enabled()}) — "
            "skipped by design")

    extra = other_windows(pid, main_hwnd)
    if extra:
        log(f"! Dialog(s) currently open: {extra}")
    log("Form is indexed. Acquire From Media NOT clicked yet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
