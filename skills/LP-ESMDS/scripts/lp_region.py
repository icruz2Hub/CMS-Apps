"""Stage 3: Change Region -> first option (RAC CONTRACT 2017 - REGION 1) -> Ok,
then report/inspect whatever screen comes next."""
import time

from lphelp import (app_pids, by_id, dump, kids, log, select_combo, wait_new_window,
                    wait_window, wins, wrap)

# The list's item 1 is the placeholder '---Select Region---', so the first REAL region
# — 'RAC CONTRACT 2017 - REGION 1', the one named in the request — is at position 2.
REGION_OPTION = 2
REGION_EXPECT = "RAC CONTRACT 2017 - REGION 1"

pid = app_pids()[0]
log(f"pid={pid}")

region_win = wait_window(pid, "change region", timeout=30)
if region_win is None:
    raise SystemExit("'Change Region' window not found")
wrap(region_win).set_focus()
time.sleep(1.0)

combo = by_id(kids(region_win), "comboBoxClientOrRegion", "ComboBox")
if combo is None:
    raise SystemExit("region combo not found")
if not select_combo(combo, REGION_OPTION, REGION_EXPECT, label="Region"):
    raise SystemExit("region selection not confirmed — NOT clicking Ok")

before = {h for h, p, t, c in wins(pid)}
ok = by_id(kids(region_win), "btnContinue", "Button")
log(f"Ok button name={ok.element_info.name!r} enabled={ok.is_enabled()}")
ok.click_input()
log("Clicked Ok")
time.sleep(4)

log("Windows now:")
for h, p, t, c in wins(pid):
    log(f"    hwnd={h} class={c!r} title={t!r}")

# Inspect whatever is showing now (the letter-type screen).
for h, p, t, c in wins(pid):
    dump(h, f"window {t!r}")
