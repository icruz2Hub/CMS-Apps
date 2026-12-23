---
name: CMSDocScanner
description: >-
  End-to-end Performant DocScanner run on QA — launch DocScanner.exe from C:\Program Files\Performant\DocScanner, acknowledge the Security Warning, log in with the UID/PWD from .dsn.creds against the 7th "Connecting to" entry ("C) QA (CMS)"), then index and upload a document: F2 - Claim Number with the claim from C:\SMOKETEST-APP\CMSDOCSCANNER\CLAIMNUMBER.txt, Description "Test", Document Type #21 (MREC - DRcR006XXD || Additional Medical Records, CD - Received), then Acquire From Media - F8 -> Browse the PDF in C:\SMOKETEST-APP\CMSDOCSCANNER -> Open -> tick the row -> Process Selected (without preview) -> Yes -> OK -> close the media screen. CMD Request from Provider is left untouched. Triggers on "CMSDocScanner", "launch DocScanner", "open Document Scanning Services", "log in to DocScanner", "DocScanner QA", "acquire from media", "scan a document in DocScanner".
---

# CMSDocScanner — log in to QA and upload a document against a claim

Drives the **Document Scanning Services** desktop app (`DocScanner.exe`, WinForms) through
login on the **QA (CMS)** environment and then through a full document-acquisition run:
index a claim, pick the PDF from the smoke-test folder, and process it.

Two independent halves — run part 1, then part 2 against the app it leaves open:

| Part | Script | Result |
|------|--------|--------|
| 1 — login | `cmsdocscanner.py` | logged-in app, left running |
| 2 — document run | `ds_run.py` | PDF processed against the claim, media screen closed |

## Part 1 — launch and log in

```
py.exe .claude\skills\CMSDocScanner\scripts\cmsdocscanner.py
```

1. Launches `C:\Program Files\Performant\DocScanner\DocScanner.exe`.
2. The window titled **`Login`** opens on a **Security Warning** panel — clicks
   **Continue** (`btnContinue`) to reveal the credential panel.
3. Fills **User ID** (`txtUserID`) and **Password** (`txtPassword`) from
   [.dsn.creds](../../../.dsn.creds) (`UID` / `PWD`) — the same file the DB tooling uses.
4. In the **"Connecting to"** combo (`cboList`), selects the **7th** entry —
   **`C) QA (CMS)`** (alias `qca`), the QA environment.
5. Clicks **Login** (`btnLogin`) and **leaves DocScanner running**.

Once logged in, the app's title bar area shows the connected environment (`C) QA (CMS)`)
in the top-right — a quick way to confirm you're on QA.

Flags:

- `--no-submit` — fill User ID / Password and select QA, but **don't** click Login
  (useful when you want to eyeball the form first).
- `--env-option N` — pick a different 1-based position in the "Connecting to" list
  (default `7` = QA). See the table below.
- `--inspect` — launch and dump the control tree + combo items, then exit. **No
  credentials are entered and Login is never clicked.** Use this first if the app is
  upgraded and a control id changes.
- `--creds <path>` — use a different credentials file (default: search upward for
  `.dsn.creds` from the script dir and CWD).

### Why the 7th entry is QA

The combo is populated from `DataSource.xml` in the install folder, **in document order** —
the four Humana instances (`E`–`H`) are declared before the CMS ones (`A`–`D`), so the list
is *not* alphabetical by menu letter:

| # | Menu text | Alias |
|---|-----------|-------|
| 1 | E) Production(Humana) | `phm` |
| 2 | F) Humana-Bak | `bhm` |
| 3 | G) Humana-QA/UAT | `qhm` |
| 4 | H) Humana-Dev | `ihm` |
| 5 | A) Production (CMS-Audit) | `cad` |
| 6 | B) IT (CMS-Audit2) | `ica` |
| **7** | **C) QA (CMS)** | **`qca`** |
| 8 | D) Back (CMS) | `bca` |

`qca` is the same QA instance behind this project's `QCA_SSL` DSN.

**Safety check:** the script selects by *position* (per spec) but then reads back the
selected text and verifies it contains `QA (CMS)`. If the list is ever reordered — which
would silently point position 7 at a different environment, possibly **Production** — it
logs a warning and **refuses to click Login**, exiting with code `3`. On startup it also
prints the `DataSource.xml` order so the choice is auditable before anything is clicked.

## Part 2 — index the claim and process the media

Run against the logged-in app from part 1:

```
py.exe .claude\skills\CMSDocScanner\scripts\ds_run.py
```

`ds_run.py` is the driver; each stage is a standalone script it shells out to, so any
stage can be re-run on its own.

| # | Stage | Script | What it does |
|---|-------|--------|--------------|
| 1 | `media` | *(in `ds_run.py`)* | picks the PDF **already sitting** in `C:\SMOKETEST-APP\CMSDOCSCANNER` and reads the claim from `CLAIMNUMBER.txt`; never creates or renames files |
| 2 | `form` | `ds_form.py` | main screen: **F2 - Claim Number** radio → type the claim → **Enter** → **Description** = `Test` → **Document Type** = 21st entry. **CMD Request from Provider is skipped** — see below |
| 3 | `load` | `ds_browse.py` + `ds_select.py` | **Acquire From Media - F8** → **Browse** → type the PDF path(s) into the file dialog → **Open**, then tick the **first row whose checkbox is enabled** |
| 4 | `process` | `ds_process.py` | **Process Selected (without preview)** |
| 5 | `confirm` | `ds_confirm.py` | **Yes** on the **Save confirmation** pop-up |
| 6 | `ok` | `ds_ok.py` | reads the save-result message box, clicks **OK** |
| 7 | `close` | `ds_close.py` | closes **Load From Media** via its **Cancel** button |

Flags:

- `--start <stage>` / `--stop <stage>` — run a slice of the pipeline (this is what the
  failure message tells you to use to resume).
- `--only <stage>` — run exactly one stage.
- `--pdf <path>` — use a specific PDF instead of every one found in the input folder.

A stage that fails stops the run and prints the exact resume command. Individual stages
also work directly, e.g. `py.exe ds_form.py` or `py.exe ds_browse.py <file.pdf>`.

**Give the app a few seconds after login.** The main window comes up briefly *(Not
Responding)* while it finishes initialising, and control lookups against it fail with
exit `2`. Re-running the stage is all that's needed.

### Inputs — `C:\SMOKETEST-APP\CMSDOCSCANNER`

| File | Meaning |
|------|---------|
| `CLAIMNUMBER.txt` | the claim number to index against (read as UTF-8, BOM tolerated, stripped) |
| `*.pdf` | the document to upload — **drop a fresh one in before each run** |

If more than one PDF is present the newest by mtime is used and a warning is logged.

### The document type — 21st entry

`ds_form.py` selects position **21** of the 23-item list and verifies the item contains
both `DRcR006XXD` and `Received`, i.e.
**`MREC - DRcR006XXD || Additional Medical Records, CD - Received`** — confirmed on QA.
The code alone isn't a unique discriminator — the same code appears on other status
variants — so both tokens are checked. If position 21 doesn't match, the script logs the
item it found and **exits `3` without selecting anything**, rather than filing the document
under the wrong type. Change `DOCTYPE_OPTION` / `DOCTYPE_EXPECT` at the top of
`ds_form.py` if the list is ever re-ordered.

### CMD Request from Provider — skipped

**`ds_form.py` does not touch the CMD `Yes`/`No` pair.** It logs their state and moves on;
the document is filed without a CMD answer.

That's not a workaround, it's what the app allows: the pair is only enabled for document
types that carry a CMD request. Measured on QA by keyboard-selecting each type and reading
`chkYes.is_enabled()`:

| Doc type | CMD Yes/No |
|----------|-----------|
| #7 `DDOC - DRcR029XXD \|\| Additional Documents Discussion Request, CD - Received` | **enabled** |
| #21 `MREC - DRcR006XXD \|\| Additional Medical Records, CD - Received` | **disabled** |
| #1 `DDOC - DRcR001XXD \|\| Provider Requests Extension - Received` | **disabled** |

With doc type #21 there is no **Yes** to click — the control is greyed out. If you switch
`DOCTYPE_OPTION` to a type that *does* offer CMD (e.g. #7) and need it answered, add the
click back; the checkboxes are `chkYes` / `chkNo` and a real `click_input()` on them works
once the doc-type change event has fired.

Related: if the doc-type change event never fires — the failure mode a programmatic
`.select()` causes, which is why selection is keyboard-driven — the `browse` stage's
Acquire is rejected with *"Please check Yes or No for CMD Required."* That message means the
combo selection didn't register, not that this skipped step was needed.

## Gotchas this skill already handles

**Login (part 1)**

- **The `Login` modal is invisible to pywinauto's window search.** UIA parents it under the
  main window, so `app.windows()` doesn't list it and `app.window(title="Login")` times
  out. The script finds it by raw win32 enumeration instead.
- **The PID filter is not optional.** Other apps (e.g. WinSCP) have windows titled
  `Login`; matching on title alone can grab the wrong app's dialog. The search is
  restricted to the PID that `start()` returned.
- The main app window sits behind the modal **disabled**, so `top_window()` +
  `wait("ready")` fails against it — target the `Login` window, not the top window.

**Document run (part 2)**

- **The Document Type combo must be selected with real keyboard input.** A programmatic
  `.select()` sets the value without firing `SelectedIndexChanged`, so the app never runs
  the doc-type change handler and Acquire can fail with *"Please check Yes or No for CMD
  Required."* `ds_form.py` clicks the combo open and sends `{HOME}` + *n* × `{DOWN}` +
  `{ENTER}`.
- **`window_text()` on the main screen's edits returns the neighbouring label, not the
  value** — `txtClient` reports `'HICN'`, `txtFirstName` reports `'HICN'`, and so on. It
  also reads back stale mid-typing, which made a fully typed claim number look truncated.
  Read the UIA legacy `Value` property instead (`value_of()` in `ds_form.py`).
- **DocScanner dedupes media by FILENAME, not content.** A name it has already processed
  makes the row unselectable (*"Same media already exists"*) and the run can't proceed.
- **The filename must be `<NPI>-<ClaimNumber>-YYYY-MM-DD-HHmmss.pdf`**, and the claim must
  actually appear in the main screen's Claim(s) grid, or the row is rejected with
  *"No matching claim"*. `ds_run.py` checks the name against `CLAIMNUMBER.txt` up front and
  names the problem before the GUI does.
- **The file dialog has three controls named `Open`;** only `auto_id='1'` is the button —
  the other two are 15px-wide combo dropdown arrows.
- **Never send `{ESC}` in the file dialog** — it closes the file dialog *and* the
  Load From Media dialog behind it.
- **A row checkbox refuses silently** when the app has rejected that row — no message, it
  just doesn't tick. `ds_select.py` moves to the next row and reports each row's Status.
- **Clicks on a just-appeared dialog get eaten activating it**, leaving no trace. The
  **Yes** on Save confirmation went unanswered for 3 minutes this way. `ds_confirm.py`
  now verifies the dialog actually closed and escalates `click_input()` → `type_keys("y")`
  → UIA `invoke()`.
- **`Acquire From Media - F8` swallows clicks while the app is hung.** After the media
  screen closes, DocScanner refreshes its grids and stops pumping messages; the click
  vanishes with no dialog and no error. `ds_browse.py` waits on `IsHungAppWindow` first,
  then tries click → `{F8}` → click, and reuses an already-open **Load From Media**
  instead of clicking Acquire on top of it.
- **Multiple PDFs go in on one Browse** as quoted paths (`"a.pdf" "b.pdf"`), the standard
  Windows multi-select syntax.
- **A non-success save message is an error.** `ds_ok.py` clicks OK either way but exits `3`
  unless the message says the save succeeded.

## The media grid is one row per candidate CLAIM, not per file

This is the thing to understand about **Load From Media**, and getting it wrong wastes an
afternoon. Loading a single PDF produces **several rows, all with the same `File Name`**
— one per claim the app considers a candidate for that media. They differ in the
`ClaimNumber` column, and the app **disables the checkbox** on the ones that aren't
eligible.

Real example from QA on 2026-08-03, after loading one PDF:

| Row | ClaimNumber | Status | Checkbox |
|-----|-------------|--------|----------|
| 0 | `22515400229407OHA` | `ADR letter has not been printed` | **won't tick** |
| 1 | `22517701941607OHA` ← the one in `CLAIMNUMBER.txt` | `(null)` | ticks fine |

So a refusal on row 0 says nothing about your claim — it's a *different* claim's row.
`ds_select.py` therefore:

1. reads every row and logs its `ClaimNumber` / `File Name` / `Status`;
2. tries **rows matching `CLAIMNUMBER.txt` first**, then the others. With more than one
   row selectable, ticking whichever came first would file the document against the wrong
   claim — a real hazard on payment-integrity data, not a theoretical one;
3. takes the first checkbox that actually latches (and confirms **Process Selected**
   became enabled);
4. exits `3` only when *no* row on the screen can be selected, listing each row's status.

If it has to fall back to a non-matching claim's row it still selects it, but logs a loud
`! WARNING: that is NOT the claim in CLAIMNUMBER.txt`.

### Statuses you'll see on a refused row

| Status | Meaning | Fix |
|--------|---------|-----|
| `Same media already exists` | a file with this **name** was processed before | drop in a PDF with a new name (the timestamp part is what usually changes) |
| `No matching claim` | the filename's claim isn't a candidate for this media | fix the filename / index the right claim |
| `ADR letter has not been printed` | that **row's claim** has no printed ADR letter, so it can't receive medical records | usually ignorable — it's another claim's row; only a blocker if it's on *your* claim's row, and then the ADR letter has to be printed first |

## Control reference (DocScanner 16.0.16.1698, read via `--inspect`)

Login window:

| Element | Automation id | Notes |
|---------|---------------|-------|
| Security Warning → Continue | `btnContinue` | first panel of the `Login` window |
| User ID | `txtUserID` | Edit |
| Password | `txtPassword` | Edit, masked (`IsPassword`) |
| Connecting to | `cboList` | ComboBox, 8 items |
| Login | `btnLogin` | Button |
| Change Password `<F1>` | `btnChangePassword` | not used |
| Close | `btnClose` | not used |

Main screen (`… Scanning Services …`):

| Element | Automation id / name | Notes |
|---------|---------------------|-------|
| F2 - Claim Number radio | `rbClientAccountId` | selects what `txtMainCode` means |
| Claim / code input | `txtMainCode` | shared field; Enter loads the claim |
| Description | `txtDesc` | set to `Test` |
| Document Type | `cboDocType` | ComboBox; 21st entry, keyboard-selected |
| CMD Request from Provider — Yes / No | `chkYes` / `chkNo` | **not used**; disabled for doc type #21 |
| Acquire From Media - F8 | *(button, by name)* | opens **Load From Media** |
| Read-back after claim load | `txtSSN`, `txtClient`, `txtFirstName`, `txtLastName`, `txtDebtorStatus`, `txtCollectorID`, `txtAuditType` | logged for verification |

Load From Media dialog:

| Element | Automation id / name | Notes |
|---------|---------------------|-------|
| Browse | *(button, by name)* | opens the file dialog |
| File name box | `1148` | in the `#32770` file dialog |
| Open (real button) | `1` | not the two same-named dropdown arrows |
| Row selection checkbox | DataItem `Row N`, value `True`/`False` | one per candidate claim |
| Row claim / file / status | `ClaimNumber Row N`, `File Name Row N`, `Status Row N` | how the right row is picked |
| Error Details | `txtErrorDetails` | read on refusal |
| Process Selected (without preview) | `btnProcessAll` | disabled until a row is ticked |
| Cancel | *(button, by name)* | closes the media screen |

Every lookup tries the automation id first and falls back to visible text, so a cosmetic
relabel won't break it.

## Exit codes

`cmsdocscanner.py`:

| Code | Meaning |
|------|---------|
| `0` | Logged in (or form filled, with `--no-submit` / `--inspect`) |
| `2` | `DocScanner.exe` missing, or no `Login` window appeared within 60s |
| `3` | Environment at the chosen position isn't QA — Login deliberately not clicked |
| `4` | Login was clicked but the `Login` window is still open (credentials likely rejected) |

`ds_run.py` returns the failing stage's own exit code: `2` = a window or control wasn't
found (including the *(Not Responding)* main window right after login — just re-run), or a
dialog wouldn't dismiss; `3` = the app refused the action (wrong doc type at position 21,
no selectable row, save didn't report success).

A green run ends with the app's own message, which `ds_ok.py` requires before exiting `0`:

```
POPUP: 'DocScanner'
    message: 'All the Additional Medical Records, CD - Received have been saved successfully.'
save reported SUCCESSFUL
```

## Prerequisites

- `py.exe -m pip install pywinauto pywin32` (both already present on this machine).
- DocScanner installed at `C:\Program Files\Performant\DocScanner`.
- `.dsn.creds` at the project root defining `UID` and `PWD`.
- `C:\SMOKETEST-APP\CMSDOCSCANNER` holding `CLAIMNUMBER.txt` and a fresh, correctly named
  PDF.

## Notes

- This drives a **visible desktop GUI**: it moves the real mouse/focus, so don't type in
  other windows while it runs. It needs an interactive desktop session (not a locked
  screen or a headless service).
- Credentials come from `.dsn.creds` and are never logged — the User ID is echoed, the
  password never is. Keep `.dsn.creds` out of git.
- Part 1 intentionally **leaves the app running** so part 2 can drive it; close it
  yourself when done. `ds_run.py` leaves the app logged in on the main screen.
- Only one login flow at a time — if a DocScanner instance is already open, close it
  first, or the new instance's `Login` window may not be the one that gets driven.
