"""Click 'Yes' on the 'Save confirmation' pop-up, then watch the save through."""
from __future__ import annotations

import time
from datetime import datetime

import win32gui
import win32process
from pywinauto.controls.uiawrapper import UIAWrapper
from pywinauto.uia_element_info import UIAElementInfo

CONFIRM_TITLE = "save confirmation"
WATCH_SECONDS = 180


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def wins(pid=None):
    out = []

    def enum(h, _):
        if win32gui.IsWindowVisible(h):
            _, p = win32process.GetWindowThreadProcessId(h)
            if pid is None or p == pid:
                t = win32gui.GetWindowText(h).strip()
                if t:
                    out.append((h, p, t, win32gui.GetClassName(h)))
        return True

    win32gui.EnumWindows(enum, None)
    return out


def kids_of(hwnd):
    return UIAWrapper(UIAElementInfo(hwnd)).descendants()


def describe(hwnd, indent="      "):
    try:
        for ch in kids_of(hwnd):
            ei = ch.element_info
            if ei.control_type in ("Text", "Button"):
                nm = (ei.name or "").strip()
                if nm:
                    log(f"{indent}{ei.control_type}: {nm!r}")
    except Exception as e:
        log(f"{indent}(unreadable: {str(e)[:80]})")


confirm = next((h for h, p, t, c in wins() if CONFIRM_TITLE in t.lower()), None)
if confirm is None:
    raise SystemExit("'Save confirmation' dialog not found")
_, pid = win32process.GetWindowThreadProcessId(confirm)
log(f"'Save confirmation' hwnd={confirm} pid={pid}")

w = UIAWrapper(UIAElementInfo(confirm))
w.set_focus()
time.sleep(0.6)

yes = None
for c in kids_of(confirm):
    try:
        ei = c.element_info
        if ei.control_type == "Button" and \
                (ei.name or "").replace("&", "").strip().lower() == "yes":
            yes = c
            break
    except Exception:
        pass
if yes is None:
    raise SystemExit("'Yes' button not found on the confirmation")

log(f"Clicking 'Yes' (rect={yes.rectangle()})")
known = {h for h, p, t, c in wins(pid)}


def still_open():
    return any(h == confirm for h, p, t, c in wins(pid))


# A click on a dialog that has only just appeared can be eaten activating it, and it
# leaves no trace when that happens — so verify, then escalate to the keyboard and to
# the UIA invoke pattern.
for how in ("click", "keys", "invoke"):
    if not still_open():
        break
    UIAWrapper(UIAElementInfo(confirm)).set_focus()
    time.sleep(0.6)
    try:
        if how == "click":
            yes.click_input()
        elif how == "keys":
            UIAWrapper(UIAElementInfo(confirm)).type_keys("y")
        else:
            yes.invoke()
        log(f"Sent 'Yes' via {how}")
    except Exception as e:
        log(f"! {how} raised: {str(e)[:100]}")
    time.sleep(2.5)
    if still_open():
        log(f"  dialog still open after {how}")
if still_open():
    log("! 'Yes' would not take — the confirmation is still on screen")
    raise SystemExit(2)

deadline = time.time() + WATCH_SECONDS
seen = {}
while time.time() < deadline:
    current = wins(pid)
    hwnds = {h for h, p, t, c in current}
    for h, p, t, c in current:
        if h not in known and h not in seen:
            seen[h] = t
            log(f"NEW WINDOW: {t!r} (hwnd={h}, class={c})")
            describe(h)
    if confirm not in hwnds:
        log("Confirmation dismissed.")
        break
    time.sleep(1.0)

time.sleep(2)
log("--- windows now ---")
for h, p, t, c in wins(pid):
    log(f"    hwnd={h} class={c!r} {t!r}")
