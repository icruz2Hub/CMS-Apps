r"""RACCGTAPPEALPARTB — purge appeal rows, drive RACCGT.exe (Appeal -> NGS PART B ->
Load From Database), capture the on-screen log, and record it plus the latest output
file into a Word document.

Steps (in order):
  1. DB purge on the qca_ssl DSN (login from .dsn.creds):
        set role purge;
        delete caseappealdetails  where debtorid in (<ids>)
        delete transactionhist    where debtorid in (<ids>) and stepevent = 170
        delete txnlogger          where debtorid in (<ids>) and stepevent = 170
     Runs for real by default (spec). Use --dry-run to only COUNT what would go.
  2. Launch C:\RACCASEGEN\RACCGT.exe, log in with the same UID/PWD, then click
        Appeal  ->  NGS PART B (radio)  ->  Load From Database.
  3. Capture the status/log messages that stream at the BOTTOM of the window.
  4. Write them to a Word doc CLAUDEPARTB.docx in C:\RACCASEGEN\RACCGTCALUDEPARTB.
  5. Find the newest file created in the last 15 min under the UAT output share and
     append its filename to the doc.

GUI control names are best-effort (matched by visible text). Run with --inspect first
to dump the real control tree, then tune the CONFIG constants below.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
import time
from ctypes import wintypes
from datetime import datetime, timedelta

import win32gui
import win32process

# ---------------------------------------------------------------------------
# CONFIG — tune these after running with --inspect on the target machine.
# ---------------------------------------------------------------------------
APP_EXE = r"C:\RACCASEGEN\RACCGT.exe"
APP_WORKDIR = r"C:\RACCASEGEN"
DEFAULT_DSN = "qca_ssl"
DEFAULT_DEBTORIDS = [5488875, 5627840, 5454272, 5454275, 5468643, 5531107, 5576367]
# Run first, before the purge: point the NGS PART B process pointer at this value so
# Load From Database returns the expected batch.
PROCESSDATE_CODE = "RACCGT-NGSB"
PROCESSDATE_VALUE = 534233

OUTPUT_SHARE = r"\\zale\vol1\scratch\Kashyap\MAS\UAT\Outputfiles\output"
DOC_DIR = r"C:\RACCASEGEN\RACCGTCALUDEPARTB"
DOC_NAME = "CLAUDEPARTB.docx"

# Candidate visible texts for each click target (first match wins). Where the app
# exposes a stable automation id (found via --inspect), prefer it — the id is matched
# before the text so we don't click a same-named container Pane by mistake.
APPEAL_TEXTS = ["Appeal", "Appeals", "&Appeal"]
APPEAL_AUTOID = None                 # Appeal toolbar button has no id; matched by text
NGS_PARTB_TEXTS = ["NGS PART B", "NGS Part B", "NGS PARTB", "PART B", "Part B"]
NGS_PARTB_AUTOID = "rdoNGSB"         # the NGS PART B radio button
LOAD_DB_TEXTS = ["Load From Database", "Load from Database", "Load From DB", "Load"]
LOAD_DB_AUTOID = "btnLoadFromDatabase"  # the actual button (not the same-named Pane)
PROCESS_TEXTS = ["Process\r\n<F3>", "Process", "&Process"]
PROCESS_AUTOID = "btnProcess"        # runs the batch after Load From Database
# Confirm buttons to auto-click if a dialog pops up after Load/Process.
CONFIRM_TEXTS = ["Yes", "OK", "&Yes", "Continue", "Proceed"]
LOGIN_BUTTON_TEXTS = ["Login", "Log In", "OK", "Sign In", "&Login"]
# Initial splash/notice screen shown before the login page.
CONTINUE_TEXTS = ["Continue", "&Continue", "Proceed", "OK"]
# Environment to pick on the login page (a combo/dropdown). Text is tried first; if no
# text matches, the option NUMBER below is selected (1-based: "option 5" -> index 4).
ENV_SELECTION_TEXTS = ["QA (CMS)-64bit", "QA (CMS)-64Bit", "QA (CMS)-64 bit", "QA (CMS)"]
ENV_OPTION_NUMBER = 5

FRESH_MINUTES = 15        # "latest file generated within N minutes"
# The app streams its status messages to a daily log file; we capture the lines appended
# during this run (reliable even while the app is busy and unresponsive to UI queries).
# The same messages are what scroll at the bottom of the screen.
LOG_DIR = r"C:\RACCASEGEN\Logs"
LOG_WAIT_MAX = 300        # max seconds to wait for processing to finish
LOG_WAIT_MIN = 15         # don't declare "done" before this many seconds
LOG_WAIT_STABLE = 20      # fallback: done after this many seconds of no growth
LOG_WAIT_POLL = 2         # seconds between size checks
# When any of these appears in the appended log, processing is finished.
LOG_DONE_MARKERS = ["total no.of records failed", "records successfully posted"]
# "Date Received" filter for Load From Database — set to today minus this many days so
# the DB load returns recent cases (a native SysDateTimePick32 control).
DATE_RECEIVED_AUTOID = "dtpReceivedFrom"
LOOKBACK_DAYS = 30


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


# --- native date-picker (SysDateTimePick32) support ---------------------------
_DTM_SETSYSTEMTIME = 0x1000 + 2
_GDT_VALID = 0
_PROCESS_VM = 0x0008 | 0x0010 | 0x0020  # VM_OPERATION | VM_READ | VM_WRITE
_MEM_COMMIT_RESERVE = 0x1000 | 0x2000
_MEM_RELEASE = 0x8000
_PAGE_READWRITE = 0x04


class _SYSTEMTIME(ctypes.Structure):
    _fields_ = [("wYear", wintypes.WORD), ("wMonth", wintypes.WORD),
                ("wDayOfWeek", wintypes.WORD), ("wDay", wintypes.WORD),
                ("wHour", wintypes.WORD), ("wMinute", wintypes.WORD),
                ("wSecond", wintypes.WORD), ("wMilliseconds", wintypes.WORD)]


def set_datetimepicker(hwnd: int, dt: datetime) -> bool:
    """Set a native SysDateTimePick32's date via DTM_SETSYSTEMTIME (cross-process)."""
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h_proc = kernel32.OpenProcess(_PROCESS_VM, False, pid)
    if not h_proc:
        raise ctypes.WinError()
    st = _SYSTEMTIME(dt.year, dt.month, 0, dt.day, 0, 0, 0, 0)
    size = ctypes.sizeof(st)
    remote = kernel32.VirtualAllocEx(h_proc, None, size, _MEM_COMMIT_RESERVE, _PAGE_READWRITE)
    try:
        written = ctypes.c_size_t(0)
        kernel32.WriteProcessMemory(h_proc, remote, ctypes.byref(st), size, ctypes.byref(written))
        return user32.SendMessageW(hwnd, _DTM_SETSYSTEMTIME, _GDT_VALID, remote) != 0
    finally:
        kernel32.VirtualFreeEx(h_proc, remote, 0, _MEM_RELEASE)
        kernel32.CloseHandle(h_proc)


# ---------------------------------------------------------------------------
# Credentials
# ---------------------------------------------------------------------------
def find_creds() -> str:
    seeds = [os.path.dirname(os.path.abspath(__file__)), os.getcwd()]
    for seed in seeds:
        d = seed
        while True:
            cand = os.path.join(d, ".dsn.creds")
            if os.path.isfile(cand):
                return cand
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent
    raise FileNotFoundError(".dsn.creds not found (walked up from script dir and CWD)")


def read_creds(path: str) -> dict:
    creds = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if "=" in line:
                k, v = line.split("=", 1)
                creds[k.strip().upper()] = v.strip()
    if "UID" not in creds or "PWD" not in creds:
        raise ValueError(f"{path} must define UID and PWD")
    return creds


# ---------------------------------------------------------------------------
# Step 1 — DB purge
# ---------------------------------------------------------------------------
def db_purge(dsn: str, creds: dict, debtorids: list[int], dry_run: bool) -> None:
    import pyodbc

    ids = ",".join(str(int(x)) for x in debtorids)
    deletes = [
        ("caseappealdetails", f"delete caseappealdetails where debtorid in ({ids})",
         f"select count(*) from caseappealdetails where debtorid in ({ids})"),
        ("transactionhist", f"delete transactionhist where debtorid in ({ids}) and stepevent = 170",
         f"select count(*) from transactionhist where debtorid in ({ids}) and stepevent = 170"),
        ("txnlogger", f"delete txnlogger where debtorid in ({ids}) and stepevent = 170",
         f"select count(*) from txnlogger where debtorid in ({ids}) and stepevent = 170"),
    ]

    log(f"Connecting to DSN={dsn} for {'DRY-RUN count' if dry_run else 'PURGE'} of debtorids {ids}")
    cn = pyodbc.connect(f"DSN={dsn};UID={creds['UID']};PWD={creds['PWD']}", timeout=30)
    # Autocommit is required: Informix rejects `set role` inside an open transaction, and
    # the processdate update opens one under manual-commit. Each statement commits itself.
    cn.autocommit = True
    cur = cn.cursor()
    update_sql = (f"update processdate set processvalue = {int(PROCESSDATE_VALUE)} "
                  f"where processcode = '{PROCESSDATE_CODE}'")
    try:
        # Set the process pointer first (this gates what Load From Database returns).
        if dry_run:
            log(f"[dry-run] would run: {update_sql}")
        else:
            cur.execute(update_sql)
            log(f"processdate updated: processvalue={PROCESSDATE_VALUE} "
                f"where processcode='{PROCESSDATE_CODE}' ({cur.rowcount} row(s))")
        cur.execute("set role purge")
        log("set role purge — OK")
        for table, del_sql, count_sql in deletes:
            if dry_run:
                cur.execute(count_sql)
                n = cur.fetchone()[0]
                log(f"[dry-run] {table}: {n} row(s) WOULD be deleted")
            else:
                cur.execute(del_sql)
                log(f"{table}: {cur.rowcount} row(s) deleted")
    finally:
        cn.close()


# ---------------------------------------------------------------------------
# Step 2 — GUI automation
# ---------------------------------------------------------------------------
def _first_clickable(window, texts, control_type=None):
    """Try each visible text; return the first control that exists, else None."""
    for t in texts:
        try:
            kw = {"title": t, "top_level_only": False}
            if control_type:
                kw["control_type"] = control_type
            ctrl = window.child_window(**kw)
            if ctrl.exists(timeout=1):
                return ctrl
        except Exception:
            pass
    # fall back to a fuzzy best_match on the whole window
    for t in texts:
        try:
            ctrl = window.child_window(best_match=t)
            if ctrl.exists(timeout=1):
                return ctrl
        except Exception:
            pass
    return None


def _click(window, texts, label, control_type=None, auto_id=None) -> None:
    ctrl = None
    if auto_id:
        try:
            cand = window.child_window(auto_id=auto_id)
            if cand.exists(timeout=2):
                ctrl = cand
        except Exception:
            ctrl = None
    if ctrl is None:
        ctrl = _first_clickable(window, texts, control_type)
    if ctrl is None:
        raise RuntimeError(f"Could not find '{label}' (auto_id={auto_id}, texts={texts}). "
                           f"Run with --inspect and update CONFIG.")
    try:
        ctrl.click_input()
    except Exception:
        ctrl.invoke()  # UIA fallback
    log(f"Clicked {label}")
    time.sleep(1.0)


def select_environment(win, texts, option_number) -> bool:
    """Pick the environment on the login page from a combo/dropdown or list.

    Tries each candidate text against every ComboBox/List; if no text matches, selects
    the given 1-based option number (e.g. "option 5" -> index 4). Returns True on success.
    """
    combos = []
    for ct in ("ComboBox", "List"):
        try:
            combos.extend(win.descendants(control_type=ct))
        except Exception:
            pass
    # 1) match by visible text
    for combo in combos:
        for t in texts:
            try:
                combo.select(t)
                log(f"Selected environment '{t}'")
                return True
            except Exception:
                try:
                    combo.expand()
                    item = win.child_window(title=t, control_type="ListItem")
                    if item.exists(timeout=1):
                        item.click_input()
                        log(f"Selected environment '{t}' (via list item)")
                        return True
                except Exception:
                    pass
    # 2) fall back to the option number (1-based)
    idx = option_number - 1
    for combo in combos:
        try:
            combo.select(idx)
            log(f"Selected environment by option #{option_number} (index {idx})")
            return True
        except Exception:
            pass
    log(f"! Could not select an environment (texts {texts} / option #{option_number}) — check --inspect")
    return False


def _is_password_edit(ctrl) -> bool:
    """Best-effort: is this Edit a masked password field?"""
    try:
        if bool(ctrl.element_info.element.CurrentIsPassword):
            return True
    except Exception:
        pass
    try:
        name = (ctrl.element_info.name or "").lower()
        auto = (ctrl.element_info.automation_id or "").lower()
        if "pass" in name or "pass" in auto or "pwd" in name or "pwd" in auto:
            return True
    except Exception:
        pass
    return False


def _order_edits(edits):
    """Sort edit controls top-to-bottom, then left-to-right (visual order)."""
    def key(c):
        try:
            r = c.rectangle()
            return (r.top, r.left)
        except Exception:
            return (0, 0)
    return sorted(edits, key=key)


def fill_login_fields(win, uid: str, pwd: str) -> None:
    """Put uid in the userid (first/top, non-password) field and pwd in the password field."""
    edits = _order_edits(win.descendants(control_type="Edit"))
    if len(edits) < 2:
        log(f"! Expected >=2 edit fields for login, found {len(edits)} — check --inspect")
        if edits:
            edits[0].set_edit_text(uid)
        return

    pw_field = next((e for e in edits if _is_password_edit(e)), None)
    if pw_field is not None:
        user_field = next((e for e in edits if e is not pw_field), edits[0])
    else:
        # No detectable password field: fall back to visual order (top = userid).
        user_field, pw_field = edits[0], edits[1]
        log("! Could not detect a password field by property — using top=userid, next=password")

    user_field.set_edit_text(uid)
    pw_field.set_edit_text(pwd)
    log("Filled userid into the userid field and password into the password field")


def _newest_applog() -> str | None:
    """Path of the most recently modified AppLog_*.log in LOG_DIR, or None."""
    try:
        files = [os.path.join(LOG_DIR, n) for n in os.listdir(LOG_DIR)
                 if n.lower().startswith("applog") and n.lower().endswith(".log")]
        files = [f for f in files if os.path.isfile(f)]
        return max(files, key=os.path.getmtime) if files else None
    except Exception:
        return None


def _file_size(path: str | None) -> int:
    try:
        return os.path.getsize(path) if path else 0
    except Exception:
        return 0


def wait_and_read_log(path: str | None, offset: int) -> list[str]:
    """Wait for the app log to stop growing (processing done), then return the lines
    appended after `offset` — i.e. the messages produced by this run."""
    if not path or not os.path.isfile(path):
        log("! App log not found — no messages captured")
        return []

    def read_diff() -> str:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                fh.seek(offset)
                return fh.read()
        except Exception as e:  # noqa: BLE001
            log(f"! Could not read app log: {str(e)[:120]}")
            return ""

    last, stable_for, waited, done = -1, 0, 0, False
    while waited < LOG_WAIT_MAX:
        if any(m in read_diff().lower() for m in LOG_DONE_MARKERS):
            time.sleep(LOG_WAIT_POLL * 2)  # small grace for trailing lines
            done = True
            break
        size = _file_size(path)
        if size != last:
            last, stable_for = size, 0
        else:
            stable_for += LOG_WAIT_POLL
        if waited >= LOG_WAIT_MIN and stable_for >= LOG_WAIT_STABLE:
            break
        time.sleep(LOG_WAIT_POLL)
        waited += LOG_WAIT_POLL

    lines = [ln.rstrip() for ln in read_diff().splitlines() if ln.strip()]
    log(f"Captured {len(lines)} log line(s) from {os.path.basename(path)} "
        f"(completion marker {'seen' if done else 'NOT seen — may be truncated'})")
    return lines


_BM_CLICK = 0x00F5


def _find_button_by_text(pid: int, texts_lower: list[str]):
    """Return the hwnd of a visible button in this process whose text matches, else None.
    Uses raw win32 enumeration (reliable for MessageBox pop-ups, unlike UIA here)."""
    found = [None]

    def enum_top(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return True
        _, wpid = win32process.GetWindowThreadProcessId(hwnd)
        if wpid != pid:
            return True

        def enum_child(ch, __):
            cls = win32gui.GetClassName(ch)
            if "button" in cls.lower():
                txt = win32gui.GetWindowText(ch).replace("&", "").strip().lower()
                if txt in texts_lower:
                    found[0] = ch
                    return False
            return True

        try:
            win32gui.EnumChildWindows(hwnd, enum_child, None)
        except Exception:
            pass
        return found[0] is None

    win32gui.EnumWindows(enum_top, None)
    return found[0]


def click_popup_button(pid: int, texts, label, timeout=300) -> bool:
    """Wait up to `timeout`s for a pop-up button (by text, e.g. 'OK'/'No') and click it."""
    texts_lower = [t.replace("&", "").strip().lower() for t in texts]
    deadline = time.time() + timeout
    while time.time() < deadline:
        btn = _find_button_by_text(pid, texts_lower)
        if btn:
            win32gui.SendMessage(btn, _BM_CLICK, 0, 0)
            log(f"Clicked '{win32gui.GetWindowText(btn)}' on {label}")
            time.sleep(1)
            return True
        time.sleep(1)
    log(f"! {label}: no matching pop-up/button appeared within {timeout}s")
    return False


def confirm_dialogs(app, main_handle, when: str) -> None:
    """If a popup dialog appeared, log it and click a confirm button (Yes/OK/…)."""
    try:
        for w in app.windows():
            try:
                if w.handle == main_handle:
                    continue
            except Exception:
                continue
            title = ""
            try:
                title = w.window_text()
            except Exception:
                pass
            log(f"Dialog {when}: {title!r}")
            for t in CONFIRM_TEXTS:
                try:
                    b = w.child_window(title=t, control_type="Button")
                    if b.exists(timeout=1):
                        b.click_input()
                        log(f"  clicked '{t}' on the dialog")
                        break
                except Exception:
                    pass
    except Exception as e:  # noqa: BLE001
        log(f"  (dialog check note: {str(e)[:100]})")


def dump_controls(win, label: str) -> None:
    print(f"\n===== control tree: {label} =====", flush=True)
    try:
        win.print_control_identifiers(depth=8)
    except Exception as e:  # noqa: BLE001
        print("  (print_control_identifiers failed:", str(e)[:160], ")")


def drive_app(creds: dict, inspect: bool, lookback_days: int) -> list[str]:
    from pywinauto import Application

    log(f"Launching {APP_EXE}")
    app = Application(backend="uia").start(f'"{APP_EXE}"', work_dir=APP_WORKDIR)
    time.sleep(3)

    # Initial splash/notice screen: click Continue before the login page appears.
    try:
        first_win = app.top_window()
        first_win.wait("visible ready", timeout=30)
        if inspect:
            dump_controls(first_win, "initial window (pre-login)")
        cont = _first_clickable(first_win, CONTINUE_TEXTS, "Button")
        if cont is not None:
            try:
                cont.click_input()
            except Exception:
                cont.invoke()
            log("Clicked Continue")
            time.sleep(2)
        else:
            log("! No Continue button found — assuming login page is already showing")
    except Exception as e:  # noqa: BLE001
        log(f"! Continue step note: {str(e)[:160]}")

    # Login window (best-effort): fill first two edit boxes with UID/PWD.
    try:
        login_win = app.top_window()
        login_win.wait("visible ready", timeout=30)
        if inspect:
            dump_controls(login_win, "login/top window")
        # Fill userid/password (from .dsn.creds), then select the QA environment.
        fill_login_fields(login_win, creds["UID"], creds["PWD"])
        select_environment(login_win, ENV_SELECTION_TEXTS, ENV_OPTION_NUMBER)
        _click(login_win, LOGIN_BUTTON_TEXTS, "Login", control_type="Button")
        time.sleep(3)
    except Exception as e:  # noqa: BLE001
        log(f"! Login step note: {str(e)[:160]}")

    # Main window
    main = app.top_window()
    main.wait("visible ready", timeout=60)
    if inspect:
        dump_controls(main, "main window")
        return []

    main_handle = main.handle
    _click(main, APPEAL_TEXTS, "Appeal button", auto_id=APPEAL_AUTOID)
    _click(main, NGS_PARTB_TEXTS, "NGS PART B radio", control_type="RadioButton", auto_id=NGS_PARTB_AUTOID)

    # Set the "Date Received" filter to today - lookback_days so the load returns cases.
    target_date = datetime.now() - timedelta(days=lookback_days)
    try:
        dtp = main.child_window(auto_id=DATE_RECEIVED_AUTOID)
        if dtp.exists(timeout=3) and set_datetimepicker(dtp.handle, target_date):
            log(f"Set Date Received to {target_date:%m/%d/%Y} (today - {lookback_days} days)")
        else:
            log(f"! Could not set Date Received ({DATE_RECEIVED_AUTOID}) — check --inspect")
    except Exception as e:  # noqa: BLE001
        log(f"! Date Received set failed: {str(e)[:140]}")

    # Snapshot where the app log currently ends so we capture only this run's messages.
    applog_path = _newest_applog()
    applog_offset = _file_size(applog_path)
    if applog_path:
        log(f"App log: {os.path.basename(applog_path)} (from offset {applog_offset})")

    _click(main, LOAD_DB_TEXTS, "Load From Database button", auto_id=LOAD_DB_AUTOID)
    time.sleep(3)
    confirm_dialogs(app, main_handle, "after Load From Database")
    # Run the batch — this is what produces the log messages and output file.
    _click(main, PROCESS_TEXTS, "Process button", auto_id=PROCESS_AUTOID)
    log("Processing… waiting for the completion pop-ups")
    # When processing completes two pop-ups appear (the first is modal and blocks the app
    # from finishing until dismissed): click OK, then No. Detected via win32 (reliable).
    pid = app.process
    click_popup_button(pid, ["OK"], "first pop-up (OK)", timeout=LOG_WAIT_MAX)
    click_popup_button(pid, ["No"], "second pop-up (No)", timeout=90)
    # The log is fully written once the pop-ups are dismissed; read this run's lines.
    messages = wait_and_read_log(applog_path, applog_offset)
    return messages


# ---------------------------------------------------------------------------
# Step 5 — latest output file
# ---------------------------------------------------------------------------
def latest_output_file(share: str, minutes: int) -> str | None:
    if not os.path.isdir(share):
        log(f"! Output share not reachable: {share}")
        return None
    cutoff = datetime.now() - timedelta(minutes=minutes)
    newest = None
    newest_mtime = None
    for name in os.listdir(share):
        full = os.path.join(share, name)
        if not os.path.isfile(full):
            continue
        mtime = datetime.fromtimestamp(os.path.getmtime(full))
        if mtime >= cutoff and (newest_mtime is None or mtime > newest_mtime):
            newest, newest_mtime = name, mtime
    if newest:
        log(f"Latest file within {minutes} min: {newest} ({newest_mtime:%Y-%m-%d %H:%M:%S})")
    else:
        log(f"No file created in the last {minutes} min under the output share")
    return newest


# ---------------------------------------------------------------------------
# Step 4/5 — Word document
# ---------------------------------------------------------------------------
def write_doc(messages: list[str], latest_file: str | None) -> str:
    from docx import Document

    os.makedirs(DOC_DIR, exist_ok=True)
    path = os.path.join(DOC_DIR, DOC_NAME)
    doc = Document()
    doc.add_heading("RACCGT Appeal — NGS PART B", level=1)
    doc.add_paragraph(f"Generated: {datetime.now():%Y-%m-%d %H:%M:%S}")

    doc.add_heading("Log messages", level=2)
    if messages:
        for m in messages:
            doc.add_paragraph(m)
    else:
        doc.add_paragraph("(no log messages captured)")

    doc.add_heading("Latest output file", level=2)
    doc.add_paragraph(latest_file or "(none within the time window)")

    doc.save(path)
    log(f"Saved Word document: {path}")
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description="RACCGTAPPEALPARTB — purge, drive RACCGT, log to Word.")
    ap.add_argument("--dsn", default=DEFAULT_DSN)
    ap.add_argument("--debtorids", default=",".join(map(str, DEFAULT_DEBTORIDS)),
                    help="Comma-separated debtorids for the purge")
    ap.add_argument("--dry-run", action="store_true",
                    help="DB step only counts rows (no delete); GUI/doc steps still run")
    ap.add_argument("--skip-db", action="store_true", help="Skip the DB purge step")
    ap.add_argument("--skip-gui", action="store_true", help="Skip launching RACCGT.exe")
    ap.add_argument("--lookback-days", type=int, default=LOOKBACK_DAYS,
                    help=f"Date Received = today - N days for the load (default {LOOKBACK_DAYS})")
    ap.add_argument("--inspect", action="store_true",
                    help="Launch the app and dump control identifiers, then exit (for tuning)")
    ap.add_argument("--creds", help="Path to .dsn.creds (default: search upward)")
    args = ap.parse_args()

    creds = read_creds(args.creds or find_creds())
    debtorids = [int(x) for x in args.debtorids.split(",") if x.strip()]

    if not args.skip_db and not args.inspect:
        db_purge(args.dsn, creds, debtorids, args.dry_run)

    messages: list[str] = []
    if not args.skip_gui:
        messages = drive_app(creds, args.inspect, args.lookback_days)
        if args.inspect:
            log("Inspect mode done — no document written.")
            return 0

    latest = latest_output_file(OUTPUT_SHARE, FRESH_MINUTES)
    write_doc(messages, latest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
