"""Wait for the post-save message box, report it, click OK.

Exits 3 if the message is not a success message, so a failed save is not reported as OK.
"""
from __future__ import annotations

import sys
import time
from datetime import datetime

import win32gui
import win32process
from pywinauto.controls.uiawrapper import UIAWrapper
from pywinauto.uia_element_info import UIAElementInfo

WAIT = 300


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


hits = []
def _e(h, _):
    if win32gui.IsWindowVisible(h) and "scanning services" in win32gui.GetWindowText(h).lower():
        hits.append(h)
    return True
win32gui.EnumWindows(_e, None)
if not hits:
    raise SystemExit("DocScanner main window not found")
main = hits[0]
_, pid = win32process.GetWindowThreadProcessId(main)


def wins():
    out = []
    def en(h, _):
        if win32gui.IsWindowVisible(h):
            _, p = win32process.GetWindowThreadProcessId(h)
            if p == pid:
                t = win32gui.GetWindowText(h).strip()
                if t:
                    out.append((h, t, win32gui.GetClassName(h)))
        return True
    win32gui.EnumWindows(en, None)
    return out


def kids(h):
    return UIAWrapper(UIAElementInfo(h)).descendants()


log("waiting for the save result message box...")
box = None
deadline = time.time() + WAIT
while time.time() < deadline:
    box = next((h for h, t, c in wins() if c == "#32770"), None)
    if box:
        break
    time.sleep(2)

if not box:
    raise SystemExit(f"no message box appeared within {WAIT}s")

log(f"POPUP: {win32gui.GetWindowText(box)!r}")
message, ok = "", None
for c in kids(box):
    ei = c.element_info
    nm = (ei.name or "").strip()
    if ei.control_type == "Text" and nm:
        message += nm + " "
        log(f"    message: {nm!r}")
    if ei.control_type == "Button" and nm.upper() == "OK":
        ok = c
if ok is None:
    raise SystemExit("no OK button on the message box")

UIAWrapper(UIAElementInfo(box)).set_focus()
time.sleep(0.5)
ok.click_input()
log("Clicked OK")
time.sleep(3)

low = message.lower()
if "success" in low:
    log("save reported SUCCESSFUL")
    sys.exit(0)
log("! the message does not look like a success — treating as a failure")
sys.exit(3)
