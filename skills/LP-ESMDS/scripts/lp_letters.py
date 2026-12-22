"""Stage 4: Letters -> LAST option (Review Results Letter - OP/UP (RRLF)) -> Continue."""
import time

from lphelp import (app_pids, by_id, combo_items, dump, kids, log, wait_window, wins,
                    wrap)

EXPECT = "RRLF"

pid = app_pids()[0]
log(f"pid={pid}")

win = wait_window(pid, "cms letter printing", timeout=30)
if win is None:
    raise SystemExit("'CMS Letter Printing:' window not found")
wrap(win).set_focus()
time.sleep(1.0)

combo = by_id(kids(win), "cmbLettersList", "ComboBox")
if combo is None:
    raise SystemExit("letters combo not found")
log(f"Letters before: {combo.selected_text()!r}")

combo.click_input()          # expand so the items are readable
time.sleep(1.0)
items = combo_items(combo)
if items:
    log(f"Letters list has {len(items)} item(s):")
    for i, it in enumerate(items, start=1):
        log(f"    {i}. {it}")
else:
    log("! could not enumerate the letters list; will still select the last entry")

# {END} jumps to the last item in an open dropdown.
combo.type_keys("{END}")
time.sleep(0.4)
combo.type_keys("{ENTER}")
time.sleep(1.5)

chosen = ""
try:
    chosen = combo.selected_text()
except Exception:
    pass
log(f"Letters selected (last): {chosen!r}")
if EXPECT.lower() not in (chosen or "").lower():
    raise SystemExit(f"last item {chosen!r} does not contain {EXPECT!r} "
                     f"— NOT clicking Continue")

cont = by_id(kids(win), "btnContinue", "Button")
log(f"Continue button enabled={cont.is_enabled()}")
cont.click_input()
log("Clicked Continue")
time.sleep(5)

log("Windows now:")
for h, p, t, c in wins(pid):
    log(f"    hwnd={h} class={c!r} title={t!r}")
for h, p, t, c in wins(pid):
    dump(h, f"window {t!r}")
