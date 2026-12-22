"""Click 'Process Selected (without preview)' on the Load From Media dialog and
report what happens (new dialogs, row Status, Error Details)."""
from __future__ import annotations

import time
from datetime import datetime

import win32gui
import win32process
from pywinauto.controls.uiawrapper import UIAWrapper
from pywinauto.uia_element_info import UIAElementInfo

MEDIA_SUB = "load from media"
BTN_NAME = "process selected (without preview)"
WATCH_SECONDS = 90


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


media = next((h for h, p, t, c in wins() if MEDIA_SUB in t.lower()), None)
if media is None:
    raise SystemExit("'Load From Media' dialog not found")
_, pid = win32process.GetWindowThreadProcessId(media)
log(f"Dialog hwnd={media} pid={pid}")

w = UIAWrapper(UIAElementInfo(media))
w.set_focus()
time.sleep(0.8)

btn = None
for c in kids_of(media):
    try:
        ei = c.element_info
        if ei.control_type == "Button" and \
                (ei.name or "").strip().lower() == BTN_NAME:
            btn = c
            break
    except Exception:
        pass
if btn is None:
    log("! Button not found. Buttons on the dialog:")
    for c in kids_of(media):
        ei = c.element_info
        if ei.control_type == "Button":
            log(f"    {ei.name!r} enabled={c.is_enabled()}")
    raise SystemExit(2)

log(f"Button found: {btn.element_info.name!r} enabled={btn.is_enabled()} rect={btn.rectangle()}")
if not btn.is_enabled():
    raise SystemExit("button is disabled — nothing selected?")

known = {h for h, p, t, c in wins(pid)}
btn.click_input()
log("Clicked 'Process Selected (without preview)'")

# Watch for new dialogs / completion.
deadline = time.time() + WATCH_SECONDS
seen_new = {}
media_gone_at = None
while time.time() < deadline:
    current = wins(pid)
    hwnds = {h for h, p, t, c in current}
    for h, p, t, c in current:
        if h not in known and h not in seen_new:
            seen_new[h] = t
            log(f"NEW WINDOW: {t!r} (hwnd={h}, class={c})")
            # dump its text + buttons so we can see the message
            try:
                for ch in kids_of(h):
                    ei = ch.element_info
                    if ei.control_type in ("Text", "Button"):
                        nm = (ei.name or "").strip()
                        if nm:
                            log(f"      {ei.control_type}: {nm!r}")
            except Exception as e:
                log(f"      (could not read: {str(e)[:80]})")
    if media not in hwnds and media_gone_at is None:
        media_gone_at = time.time()
        log("'Load From Media' dialog has closed")
        break
    time.sleep(1.5)

# Final state
log("--- final windows ---")
for h, p, t, c in wins(pid):
    log(f"    hwnd={h} {t!r}")

if media in {h for h, p, t, c in wins(pid)}:
    log("--- Load From Media still open; reading grid Status / Error Details ---")
    try:
        for c in kids_of(media):
            ei = c.element_info
            if ei.control_type in ("Edit", "Text"):
                val = ""
                try:
                    val = c.legacy_properties().get("Value", "") or ""
                except Exception:
                    pass
                nm = (ei.name or "").strip()
                if val.strip() or (nm and len(nm) > 3):
                    log(f"    {ei.control_type} name={nm!r} value={val!r}")
    except Exception as e:
        log(f"    (read failed: {str(e)[:100]})")
