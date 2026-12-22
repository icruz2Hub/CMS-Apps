"""Tick a selection checkbox on Load From Media — the first row that will accept one.

The grid lists one row per CANDIDATE CLAIM for the loaded media, not one row per file:
the same File Name appears on several rows with different ClaimNumbers.  A row the app
has rejected (duplicate filename, bad name format, case not ready, ...) silently refuses
to tick, so this walks the rows and takes the first one that actually latches.

Rows whose ClaimNumber matches CLAIMNUMBER.txt are tried FIRST — with several rows
enabled, ticking whichever came first would file the document against the wrong claim.
Exits 3 only when no row on the screen can be selected.
"""
from __future__ import annotations

import sys
import time
from datetime import datetime

import win32gui
from pywinauto.controls.uiawrapper import UIAWrapper
from pywinauto.uia_element_info import UIAElementInfo

CLAIM_FILE = r"C:\SMOKETEST-APP\CMSDOCSCANNER\CLAIMNUMBER.txt"


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


hits = []
def _e(h, _):
    if win32gui.IsWindowVisible(h) and "load from media" in win32gui.GetWindowText(h).lower():
        hits.append(h)
    return True
win32gui.EnumWindows(_e, None)
if not hits:
    raise SystemExit("'Load From Media' dialog is not open")
w = UIAWrapper(UIAElementInfo(hits[0]))
w.set_focus()
time.sleep(0.8)


def find(pred):
    for c in w.descendants():
        try:
            if pred(c):
                return c
        except Exception:
            pass
    return None


def val(c):
    try:
        return c.legacy_properties().get("Value") or ""
    except Exception:
        return ""


def checkbox(row):
    """The selection cell of a row: the DataItem named 'Row N' whose value is True/False."""
    return find(lambda c: c.element_info.control_type == "DataItem"
                and (c.element_info.name or "").strip() == f"Row {row}"
                and val(c) in ("True", "False"))


def process_btn():
    return find(lambda c: c.element_info.automation_id == "btnProcessAll")


def cell(name):
    c = find(lambda c: (c.element_info.name or "") == name)
    return val(c) if c else ""


def errors():
    c = find(lambda c: c.element_info.automation_id == "txtErrorDetails")
    return val(c) if c else ""


# How many rows are on the grid?
rows = []
i = 0
while checkbox(i) is not None:
    rows.append(i)
    i += 1
if not rows:
    raise SystemExit("no media row found — did Browse/Open load a file?")

claim = open(CLAIM_FILE, encoding="utf-8-sig").read().strip()
log(f"{len(rows)} row(s) on the screen; wanted claim = {claim}")
for row in rows:
    log(f"  row {row}: claim={cell(f'ClaimNumber Row {row}').strip()!r} "
        f"file={cell(f'File Name Row {row}').strip()!r} "
        f"status={cell(f'Status Row {row}')!r}")

# Matching claim first, then the rest in grid order.
def matches(row):
    return cell(f"ClaimNumber Row {row}").strip().upper() == claim.upper()


order = [r for r in rows if matches(r)] + [r for r in rows if not matches(r)]
if order != rows:
    log(f"trying rows in claim-matched order: {order}")

refused = []
for row in order:
    status = cell(f"Status Row {row}")
    row_claim = cell(f"ClaimNumber Row {row}").strip()
    log(f"row {row}: claim={row_claim!r} status={status!r}")

    cb = checkbox(row)
    if val(cb) != "True":
        cb.click_input()
        time.sleep(1.2)
    if val(checkbox(row)) != "True":                # keyboard fallback
        checkbox(row).click_input()
        time.sleep(0.4)
        w.type_keys("{SPACE}")
        time.sleep(1.2)

    if val(checkbox(row)) == "True" and process_btn().is_enabled():
        log(f"SELECTED row {row} (claim {row_claim!r}) — Process Selected is enabled")
        if not matches(row):
            log(f"! WARNING: that is NOT the claim in CLAIMNUMBER.txt ({claim!r}) — "
                "no row for it could be selected")
        sys.exit(0)

    log(f"! row {row} will not tick — its checkbox is disabled, moving to the next row")
    refused.append((row, status))

log("! no row on this screen can be selected:")
for row, status in refused:
    log(f"    row {row}  ->  {status or '(no status)'}")
err = errors()
if err:
    log(f"error details: {err!r}")
sys.exit(3)
