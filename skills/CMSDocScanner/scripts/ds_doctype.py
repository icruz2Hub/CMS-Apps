"""Re-select Document Type #7 using real keyboard input so the app's
SelectedIndexChanged handler fires, then report the CMD checkbox enabled state."""
import time

import win32gui
from pywinauto.controls.uiawrapper import UIAWrapper
from pywinauto.uia_element_info import UIAElementInfo

hits = []


def e(h, _):
    if win32gui.IsWindowVisible(h) and "scanning services" in win32gui.GetWindowText(h).lower():
        hits.append(h)
    return True


win32gui.EnumWindows(e, None)
w = UIAWrapper(UIAElementInfo(hits[0]))
w.set_focus()
time.sleep(0.8)
kids = w.descendants()


def find(aid):
    for c in kids:
        try:
            if c.element_info.automation_id == aid:
                return c
        except Exception:
            pass
    return None


def cmd_state(when):
    y, n = find("chkYes"), find("chkNo")
    print(f"{when}: chkYes enabled={y.is_enabled()} toggle={y.get_toggle_state()} | "
          f"chkNo enabled={n.is_enabled()} toggle={n.get_toggle_state()}", flush=True)


combo = find("cboDocType")
cmd_state("before")

# Open the dropdown and walk to item 7 with the keyboard (fires the change event).
combo.click_input()
time.sleep(1.0)
combo.type_keys("{HOME}")
time.sleep(0.3)
for _ in range(6):
    combo.type_keys("{DOWN}")
    time.sleep(0.15)
combo.type_keys("{ENTER}")
time.sleep(1.5)

kids = w.descendants()
combo = find("cboDocType")
print("Document Type now:", repr(combo.selected_text()), flush=True)
cmd_state("after keyboard re-select")
