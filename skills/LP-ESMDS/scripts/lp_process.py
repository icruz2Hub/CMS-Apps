"""Stage 5: click 'Process Letters' on the Review Result Letter screen and follow it
through — reporting the grid contents, counters, status text and any pop-ups."""
import time

from lphelp import app_pids, by_id, kids, log, wait_window, wins, wrap

WATCH_SECONDS = 240

pid = app_pids()[0]
log(f"pid={pid}")

win = wait_window(pid, "review result letter", timeout=30)
if win is None:
    raise SystemExit("Review Result Letter window not found")
w = wrap(win)
w.set_focus()
time.sleep(1.0)
k = kids(win)


def val(c):
    if c is None:
        return None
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


# --- what is about to be processed -----------------------------------------
log("Counters before:")
for aid, label in (("lblPostpayUPOPTotLetters", "Total No of Letters"),
                   ("lblPostpayUPOPClaimsProcessed", "No of Letters processed"),
                   ("txtMailLettersCnt", "Mail Only count"),
                   ("txteMDRCnt", "eMDR Only count"),
                   ("txtBothCnt", "Mail and eMDR count"),
                   ("txtFailedLetters", "Failed letters")):
    log(f"    {label:<24}= {val(by_id(k, aid))!r}")
log(f"    Selected Printer         = {val(by_id(k, 'txtSelPrinter'))!r}")

log("Grid row 0:")
for c in k:
    ei = c.element_info
    nm = (ei.name or "")
    if ei.control_type == "Edit" and "Row 0" in nm:
        field = nm.split(" Row 0")[0]
        log(f"    {field:<20}= {val(c)!r}")

# --- process ---------------------------------------------------------------
btn = by_id(k, "btnPostpayProcess", "Button")
if btn is None:
    raise SystemExit("'Process Letters' button not found")
log(f"'Process Letters' enabled={btn.is_enabled()} rect={btn.rectangle()}")
known = {h for h, p, t, c in wins(pid)}
btn.click_input()
log("Clicked 'Process Letters'")

seen = {}
last_status = None
deadline = time.time() + WATCH_SECONDS
while time.time() < deadline:
    for h, p, t, c in wins(pid):
        if h not in known and h not in seen:
            seen[h] = t
            log(f"NEW WINDOW: {t!r} (hwnd={h}, class={c})")
            try:
                for ch in kids(h):
                    ei = ch.element_info
                    if ei.control_type in ("Text", "Button"):
                        nm = (ei.name or "").strip()
                        if nm:
                            log(f"      {ei.control_type}: {nm!r}")
            except Exception as e:
                log(f"      (unreadable: {str(e)[:80]})")
    try:
        kk = kids(win)
        st = val(by_id(kk, "txtPostpayUPOPStatus"))
        if st != last_status:
            last_status = st
            log(f"status: {st!r}")
        proc = val(by_id(kk, "lblPostpayUPOPClaimsProcessed"))
        log(f"    processed={proc!r} failed={val(by_id(kk, 'txtFailedLetters'))!r}")
    except Exception:
        pass
    if seen:
        break
    time.sleep(5)

log("--- final windows ---")
for h, p, t, c in wins(pid):
    log(f"    hwnd={h} {t!r}")
