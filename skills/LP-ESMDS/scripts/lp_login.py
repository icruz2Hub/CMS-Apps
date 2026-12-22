"""Launch CMSLetterPrintingOS and log in to QA (4th environment) in one pass."""
import time

from pywinauto import Application

from lphelp import (APP_DIR, APP_EXE, by_id, kids, log, read_creds, select_combo,
                    wait_window, wins, wrap)

ENV_OPTION = 4
ENV_EXPECT = "QA"

log(f"Launching {APP_EXE}")
app = Application(backend="uia").start(f'"{APP_EXE}"', work_dir=APP_DIR)
pid = app.process
log(f"pid={pid}")
time.sleep(4)

login = wait_window(pid, "login", timeout=45)
if login is None:
    raise SystemExit("Login window not found")
w = wrap(login)
w.set_focus()
time.sleep(1.0)

# Security Warning -> Continue
cont = by_id(kids(login), "btnContinue", "Button")
if cont is None:
    raise SystemExit("Continue button not found")
cont.click_input()
log("Clicked Continue (Security Warning)")
time.sleep(2.0)

creds = read_creds()
k = kids(login)
user = by_id(k, "txtUserID", "Edit")
pwd = by_id(k, "txtPassword", "Edit")
log(f"field state: userid enabled={user.is_enabled()} password enabled={pwd.is_enabled()}")

user.click_input()
time.sleep(0.2)
user.type_keys("^a{BACKSPACE}")
user.type_keys(creds["UID"], with_spaces=True, pause=0.02)
pwd.click_input()
time.sleep(0.2)
pwd.type_keys("^a{BACKSPACE}")
pwd.type_keys(creds["PWD"], with_spaces=True, pause=0.02)
log(f"User ID = {user.legacy_properties().get('Value')!r}; password filled "
    f"(len={len(creds['PWD'])})")

# Environment: 4th = D) QA1(CMS-Audit)
combo = by_id(kids(login), "cboList", "ComboBox")
log(f"environment before: {combo.selected_text()!r}")
if not select_combo(combo, ENV_OPTION, ENV_EXPECT, label='"Connecting to"'):
    raise SystemExit("environment not confirmed as QA — NOT logging in")

# Re-check the credential fields survived the combo interaction.
k = kids(login)
user = by_id(k, "txtUserID", "Edit")
pwd = by_id(k, "txtPassword", "Edit")
try:
    log(f"before Login: userid={user.legacy_properties().get('Value')!r} "
        f"(enabled={user.is_enabled()}), password enabled={pwd.is_enabled()}")
except Exception:
    pass

by_id(kids(login), "btnLogin", "Button").click_input()
log("Clicked Login")
time.sleep(6)

log("Windows now:")
for h, p, t, c in wins(pid):
    log(f"    hwnd={h} class={c!r} title={t!r}")
log(f"login still open: {any(h == login for h, p, t, c in wins(pid))}")
