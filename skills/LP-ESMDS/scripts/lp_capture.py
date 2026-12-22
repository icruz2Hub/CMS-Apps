"""Stage 6: capture the Status field, write LP-ESMD-RESULT.txt, then Close the app."""
import os
import time
from datetime import datetime

from lphelp import app_pids, by_id, kids, log, wait_window, wins, wrap

OUT_DIR = r"C:\SMOKETEST-APP\CMSLPESMD"
# Filename carries the capture date/time so repeat runs never overwrite each other:
# LP-ESMD-RESULT-YYYYMMDD-HHMMSS.txt (sortable, unambiguous).
OUT_STEM = "LP-ESMD-RESULT"
SUCCESS_TEXT = "Successful LP Run"
FAILURE_TEXT = "Failed LP run"

pid = app_pids()[0]
win = wait_window(pid, "review result letter", timeout=30)
if win is None:
    raise SystemExit("Review Result Letter window not found")
w = wrap(win)
w.set_focus()
time.sleep(1.0)
k = kids(win)


def val(c):
    if c is None:
        return ""
    try:
        v = c.legacy_properties().get("Value", "")
        if v:
            return v
    except Exception:
        pass
    try:
        return c.window_text()
    except Exception:
        return ""


captured_at = datetime.now()
status = val(by_id(k, "txtPostpayUPOPStatus")).strip()
log(f"Status field captured: {status!r}")

# Counters, recorded alongside for context.
counts = {
    "Total No of Letters": val(by_id(k, "lblPostpayUPOPTotLetters")),
    "No of Letters processed": val(by_id(k, "lblPostpayUPOPClaimsProcessed")),
    "Total No of Failed Letters": val(by_id(k, "txtFailedLetters")),
    "Mail Only Letter Count": val(by_id(k, "txtMailLettersCnt")),
    "eMDR Only Letter Count": val(by_id(k, "txteMDRCnt")),
    "Mail and eMDR Letter Count": val(by_id(k, "txtBothCnt")),
}

# The app writes "Processing complete." — match the completion sense of the spec's
# "Process complete" tolerantly (case-insensitive, 'process*' + 'complete') rather
# than as an exact substring, which would never hit.
norm = status.lower()
complete = "process" in norm and "complete" in norm
verdict = SUCCESS_TEXT if complete else FAILURE_TEXT
log(f"Verdict: {verdict}")

os.makedirs(OUT_DIR, exist_ok=True)
out_path = os.path.join(OUT_DIR, f"{OUT_STEM}-{captured_at:%Y%m%d-%H%M%S}.txt")
lines = [
    verdict,
    "",
    f"Status field : {status}",
    f"Captured     : {captured_at:%Y-%m-%d %H:%M:%S}",
    "Environment  : D) QA1(CMS-Audit)",
    "Region       : RAC CONTRACT 2017 - REGION 1",
    "Letter type  : Review Results Letter - OP/UP (RRLF)",
    "",
]
lines += [f"{k2:<28}= {v}" for k2, v in counts.items()]
with open(out_path, "w", encoding="utf-8") as fh:
    fh.write("\n".join(lines) + "\n")
log(f"Wrote {out_path}")

# Close the application via its Close button.
btn = by_id(kids(win), "btnClose", "Button")
if btn is None:
    raise SystemExit("Close button (btnClose) not found — file was still written")
log(f"Close button name={btn.element_info.name!r} enabled={btn.is_enabled()}")
btn.click_input()
log("Clicked Close")
time.sleep(4)

remaining = wins(pid)
if remaining:
    log("Windows still open:")
    for h, p, t, c in remaining:
        log(f"    hwnd={h} {t!r}")
else:
    log("No windows left for this process.")
log(f"process still running: {bool(app_pids())}")
