"""Acquire From Media -> Browse -> select the PDF -> click Open (the real button).

Notes learned the hard way:
  * The file dialog has THREE controls named 'Open'; only auto_id='1' is the button.
    The other two are 15px-wide combo dropdown arrows.
  * Do NOT send {ESC} — it closes the file dialog AND the Load From Media dialog.
"""
from __future__ import annotations

import glob
import os
import time
from datetime import datetime

import win32gui
import win32process
from pywinauto.controls.uiawrapper import UIAWrapper
from pywinauto.uia_element_info import UIAElementInfo

FOLDER = r"C:\SMOKETEST-APP\CMSDOCSCANNER"
MAIN_SUB = "scanning services"
MEDIA_SUB = "load from media"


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


def wait_responsive(hwnd, timeout=60):
    """Block while the window is hung.

    Right after the media screen closes, DocScanner refreshes its grids and stops
    pumping messages; clicks sent then are dropped silently — no dialog, no error.
    """
    import ctypes
    user32 = ctypes.windll.user32
    deadline = time.time() + timeout
    hung = False
    while time.time() < deadline:
        if not user32.IsHungAppWindow(hwnd):
            if hung:
                log("main window is responding again")
            time.sleep(1.0)                      # let it settle after the refresh
            return True
        if not hung:
            log("main window is busy — waiting for it to respond")
            hung = True
        time.sleep(1.0)
    log("! main window still not responding — clicking anyway")
    return False


def wait_for(pred, timeout=25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        hit = pred()
        if hit:
            return hit
        time.sleep(0.5)
    return None


def kids_of(hwnd):
    return UIAWrapper(UIAElementInfo(hwnd)).descendants()


def by_id(kids, aid, ct=None):
    for c in kids:
        try:
            ei = c.element_info
            if ei.automation_id == aid and (ct is None or ei.control_type == ct):
                return c
        except Exception:
            pass
    return None


def by_name(kids, name, ct=None, min_width=0):
    want = name.replace("&", "").strip().lower()
    for c in kids:
        try:
            ei = c.element_info
            if ct and ei.control_type != ct:
                continue
            if (ei.name or "").replace("&", "").strip().lower() != want:
                continue
            if min_width and c.rectangle().width() < min_width:
                continue
            return c
        except Exception:
            pass
    return None


import sys

if len(sys.argv) > 1:                      # explicit paths win
    pdfs = [os.path.abspath(a) for a in sys.argv[1:]]
    missing = [p for p in pdfs if not os.path.exists(p)]
    if missing:
        raise SystemExit(f"no such file: {missing[0]}")
else:
    pdfs = sorted(glob.glob(os.path.join(FOLDER, "*.pdf")), key=os.path.getmtime)
    if not pdfs:
        raise SystemExit(f"no PDF in {FOLDER}")
for p in pdfs:
    log(f"PDF: {p}")

main = wait_for(lambda: next((h for h, p, t, c in wins() if MAIN_SUB in t.lower()), None), 10)
if not main:
    raise SystemExit("main window not found")
_, pid = win32process.GetWindowThreadProcessId(main)
UIAWrapper(UIAElementInfo(main)).set_focus()
time.sleep(0.8)

# 1) Acquire From Media - F8.  Reuse the dialog if a previous attempt already opened it —
# clicking Acquire again while it is up does nothing useful.
media = next((h for h, p, t, c in wins(pid) if MEDIA_SUB in t.lower()), None)
if media:
    log("'Load From Media' is already open — skipping Acquire")
else:
    acq = by_name(kids_of(main), "Acquire From Media - F8", "Button")
    if acq is None:
        raise SystemExit("Acquire button not found")

    def media_now():
        return next((h for h, p, t, c in wins(pid) if MEDIA_SUB in t.lower()), None)

    # Three goes: click, then the F8 accelerator, then click again.  A dropped click
    # leaves no trace, so the only way to tell is that no dialog turned up.
    for attempt, how in enumerate(("click", "F8", "click"), 1):
        wait_responsive(main)
        w = UIAWrapper(UIAElementInfo(main))
        w.set_focus()
        time.sleep(0.5)
        if how == "click":
            acq.click_input()
            log(f"Clicked 'Acquire From Media - F8' (attempt {attempt})")
        else:
            w.type_keys("{F8}")
            log(f"Sent F8 (attempt {attempt})")
        media = wait_for(media_now, 30)
        if media:
            break
        log(f"! no 'Load From Media' after attempt {attempt}")
if not media:
    raise SystemExit("Load From Media dialog did not appear")
log(f"'Load From Media' open (hwnd={media})")
UIAWrapper(UIAElementInfo(media)).set_focus()
time.sleep(0.8)

# 2) Browse
browse = by_name(kids_of(media), "Browse", "Button")
if browse is None:
    raise SystemExit("Browse button not found")
browse.click_input()
log("Clicked 'Browse'")

fd = wait_for(lambda: next((h for h, p, t, c in wins(pid)
                            if c == "#32770" and h != media), None))
if not fd:
    raise SystemExit("file dialog did not appear")
log(f"File dialog open (hwnd={fd}): {win32gui.GetWindowText(fd)!r}")
UIAWrapper(UIAElementInfo(fd)).set_focus()
time.sleep(0.8)

# 3) Type the path(s) into the File name box (auto_id 1148).  Several files go in as
# quoted names, the standard Windows file-dialog multi-select syntax, so the media grid
# comes up with one row per file and ds_select can move on to the next row if the app
# refuses the first.
k = kids_of(fd)
box = by_id(k, "1148", "Edit") or by_id(k, "1148", "ComboBox")
if box is None:
    raise SystemExit("File name box (1148) not found")
typed = pdfs[0] if len(pdfs) == 1 else " ".join(f'"{p}"' for p in pdfs)
box.click_input()
time.sleep(0.3)
box.type_keys("^a{BACKSPACE}")
box.type_keys(typed, with_spaces=True, pause=0.01)
time.sleep(0.5)
val = ""
try:
    val = box.legacy_properties().get("Value", "")
except Exception:
    pass
log(f"File name box = {val!r}")
if val.strip() != typed:
    log("! WARNING: file name box does not match the intended path(s)")

# 4) The REAL Open button is auto_id='1'
open_btn = by_id(kids_of(fd), "1", "Button")
if open_btn is None:  # fallback: an 'Open' button wide enough to be a real button
    open_btn = by_name(kids_of(fd), "Open", "Button", min_width=40)
if open_btn is None:
    raise SystemExit("real Open button not found")
r = open_btn.rectangle()
log(f"Open button: auto_id={open_btn.element_info.automation_id!r} "
    f"{r.width()}x{r.height()} name={open_btn.element_info.name!r}")
open_btn.click_input()
log("Clicked 'Open'")
time.sleep(4)

log("Windows now:")
for h, p, t, c in wins(pid):
    log(f"    hwnd={h} class={c!r} title={t!r}")
log(f"file dialog still open: {any(h == fd for h, p, t, c in wins(pid))}")
