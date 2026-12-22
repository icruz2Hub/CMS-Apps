"""Shared helpers for driving the CMSLetterPrintingOS GUI."""
from __future__ import annotations

import os
import time
from datetime import datetime

import win32gui
import win32process
from pywinauto.controls.uiawrapper import UIAWrapper
from pywinauto.uia_element_info import UIAElementInfo

APP_DIR = r"C:\Program Files (x86)\Performant\CMSLetterPrintingOutSource\Release"
APP_EXE = os.path.join(APP_DIR, "CMSLetterPrintingOS.exe")


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def wins(pid=None):
    """(hwnd, pid, title, class) for visible titled top-level windows."""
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


def app_pids(name_sub="cmsletterprinting"):
    import psutil
    return [p.pid for p in psutil.process_iter(["name"])
            if name_sub in (p.info["name"] or "").lower()]


def wait_window(pid, title_sub, timeout=60, exclude=()):
    """Wait for a visible window in `pid` whose title contains title_sub."""
    want = title_sub.lower()
    deadline = time.time() + timeout
    while time.time() < deadline:
        for h, p, t, c in wins(pid):
            if h in exclude:
                continue
            if want in t.lower():
                return h
        time.sleep(0.5)
    return None


def wait_new_window(pid, exclude, timeout=60):
    """Wait for any new visible window in `pid` not in `exclude`."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        for h, p, t, c in wins(pid):
            if h not in exclude:
                return h
        time.sleep(0.5)
    return None


def wrap(hwnd):
    return UIAWrapper(UIAElementInfo(hwnd))


def kids(hwnd):
    return wrap(hwnd).descendants()


def by_id(ks, aid, ct=None):
    for c in ks:
        try:
            ei = c.element_info
            if ei.automation_id == aid and (ct is None or ei.control_type == ct):
                return c
        except Exception:
            pass
    return None


def by_name(ks, name, ct=None, min_width=0):
    want = name.replace("&", "").strip().lower()
    for c in ks:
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


def dump(hwnd, label):
    print(f"\n===== {label} — hwnd={hwnd} title={win32gui.GetWindowText(hwnd)!r} =====",
          flush=True)
    for i, c in enumerate(kids(hwnd)):
        ei = c.element_info
        ct = ei.control_type or ""
        try:
            is_pw = bool(ei.element.CurrentIsPassword)
        except Exception:
            is_pw = False
        try:
            r = c.rectangle()
            pos = f"{r.width()}x{r.height()}@T{r.top},L{r.left}"
        except Exception:
            pos = "?"
        try:
            en = c.is_enabled()
        except Exception:
            en = "?"
        nm = (ei.name or "").replace("\r\n", " ")[:60]
        print(f"{i:4} {ct:<13} auto_id={str(ei.automation_id):<24} pw={str(is_pw):<5} "
              f"en={str(en):<5} {pos:<22} name={nm!r}", flush=True)
    for c in kids(hwnd):
        if (c.element_info.control_type or "") != "ComboBox":
            continue
        ei = c.element_info
        print(f"\n  ComboBox auto_id={ei.automation_id!r} name={ei.name!r} items:", flush=True)
        try:
            items = [str(x) for x in c.texts() if str(x).strip()]
        except Exception as e:
            items = []
            print("    texts() failed:", str(e)[:80], flush=True)
        for n, it in enumerate(items, start=1):
            print(f"    {n}. {it}", flush=True)
        try:
            print("    selected:", repr(c.selected_text()), flush=True)
        except Exception:
            pass


def find_creds(name=".dsn.creds"):
    """Search upward from this script for the credentials file."""
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
        parent = os.path.dirname(d)
        if parent == d:
            raise SystemExit(f"{name} not found above {os.path.dirname(__file__)}")
        d = parent


def read_creds():
    """UID/PWD from the project .dsn.creds."""
    path = find_creds()
    creds = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if "=" in line:
                k, v = line.split("=", 1)
                creds[k.strip().upper()] = v.strip()
    return creds


def combo_items(combo):
    """Best-effort item texts of an (ideally expanded) combo.

    Prefers the real ListItem elements — including those in the separate ComboLBox
    popup window — and falls back to texts(), which on some of these WinForms combos
    returns neighbouring label text instead of items.
    """
    try:
        items = [c.window_text() for c in combo.descendants(control_type="ListItem")
                 if c.window_text().strip()]
        if items:
            return items
    except Exception:
        pass
    try:
        pid = combo.element_info.process_id
    except Exception:
        pid = None
    if pid:
        for h, p, t, cl in wins(pid):
            if cl == "ComboLBox":
                try:
                    return [c.window_text() for c in kids(h)
                            if (c.element_info.control_type == "ListItem"
                                and c.window_text().strip())]
                except Exception:
                    pass
    try:
        return [str(x) for x in combo.texts() if str(x).strip()]
    except Exception:
        return []


def select_combo(combo, option_number, expect_sub=None, label="combo"):
    """Select the Nth (1-based) item via the KEYBOARD so the app's change event fires.

    Programmatic .select() can set the value without firing SelectedIndexChanged on
    these WinForms apps, which leaves dependent controls disabled.
    """
    idx = option_number - 1
    combo.click_input()          # expand: the real items only exist once dropped down
    time.sleep(0.8)
    # Advisory only — texts() on some of these combos returns sibling labels, not items,
    # so it must never gate the selection. The post-selection check below is the gate.
    items = combo_items(combo)
    if items:
        log(f"{label} shows {len(items)} item(s):")
        for i, it in enumerate(items, start=1):
            log(f"    {i}. {it}{'   <-- selecting' if i == option_number else ''}")
    else:
        log(f"{label}: item list not readable; selecting by position and verifying after")
    combo.type_keys("{HOME}")
    time.sleep(0.3)
    for _ in range(idx):
        combo.type_keys("{DOWN}")
        time.sleep(0.12)
    combo.type_keys("{ENTER}")
    time.sleep(1.2)
    chosen = ""
    try:
        chosen = combo.selected_text()
    except Exception:
        chosen = items[idx] if items else ""
    log(f"{label} selected #{option_number}: {chosen!r}")
    if expect_sub and expect_sub.lower() not in (chosen or "").lower():
        log(f"! WARNING: selection does not contain {expect_sub!r}")
        return False
    return True
