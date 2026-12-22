"""Close the 'Load From Media' screen via its Cancel button."""
from __future__ import annotations

import time
from datetime import datetime

import win32gui
from pywinauto.controls.uiawrapper import UIAWrapper
from pywinauto.uia_element_info import UIAElementInfo


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def media():
    hits = []
    def _e(h, _):
        if win32gui.IsWindowVisible(h) and \
                "load from media" in win32gui.GetWindowText(h).lower():
            hits.append(h)
        return True
    win32gui.EnumWindows(_e, None)
    return hits[0] if hits else None


h = media()
if h is None:
    log("'Load From Media' is already closed")
    raise SystemExit(0)

w = UIAWrapper(UIAElementInfo(h))
w.set_focus()
time.sleep(0.6)

btn = None
for c in w.descendants():
    ei = c.element_info
    if ei.control_type == "Button" and (ei.name or "").strip() == "Cancel":
        btn = c
        break
if btn is None:
    raise SystemExit("Cancel button not found on 'Load From Media'")
btn.click_input()
log("Clicked Cancel")
time.sleep(2.5)
log(f"'Load From Media' still open: {media() is not None}")
