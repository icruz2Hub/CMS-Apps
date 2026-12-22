---
name: RACCGTAPPEALPARTB
description: Purge appeal rows for a fixed set of debtorids from the qca_ssl DB (set role purge + deletes on caseappealdetails / transactionhist / txnlogger), then launch RACCGT.exe, log in, click Appeal -> NGS PART B -> Load From Database, capture the status messages at the bottom of the window, and write them plus the latest UAT output-share filename into a Word doc (CLAUDEPARTB.docx). Triggers on "RACCGTAPPEALPARTB", "run the NGS Part B appeal", "purge and load appeal part b", "RACCGT appeal part b".
---

# RACCGTAPPEALPARTB — purge + drive RACCGT Appeal (NGS PART B)

End-to-end automation of the NGS PART B appeal load, in five steps.

## What it does

1. **DB step** on the `qca_ssl` DSN (login from `.dsn.creds`), all in one session. First
   it sets the NGS PART B process pointer (this gates what Load From Database returns),
   then purges:
   ```sql
   update processdate set processvalue = 534233 where processcode = 'RACCGT-NGSB'
   set role purge;
   delete caseappealdetails where debtorid in (5488875,5627840,5454272,5454275,5468643,5531107,5576367)
   delete transactionhist   where debtorid in (5488875,5627840,5454272,5454275,5468643,5531107,5576367) and stepevent = 170
   delete txnlogger         where debtorid in (5488875,5627840,5454272,5454275,5468643,5531107,5576367) and stepevent = 170
   ```
   A delete that matches nothing simply removes 0 rows (no error).
   **These deletes run for real by default** (per spec). `--dry-run` counts instead.
2. **Launches** `C:\RACCASEGEN\RACCGT.exe`, clicks **Continue** on the initial screen,
   fills the `UID`/`PWD` from `.dsn.creds`, **selects the QA environment
   `QA (CMS)-64bit` (option 5)**, logs in, clicks **Appeal → NGS PART B (radio)**, sets
   **Date Received = today − 30 days** (so the load returns recent cases), then clicks
   **Load From Database → Process (F3)** (Process runs the batch that produces the log
   messages and output file). When processing finishes it clicks **OK** on the first
   pop-up, then **No** on the second.
3. **Captures** the status/log messages this run produces. These are the same messages
   that scroll at the bottom of the window, read from the app's daily log
   (`C:\RACCASEGEN\Logs\AppLog_<user>_<date>.log`) by snapshotting the file before the
   load and reading the lines appended once processing finishes — reliable even while
   the app is busy and unresponsive to UI queries.
4. **Writes** them to `C:\RACCASEGEN\RACCGTCALUDEPARTB\CLAUDEPARTB.docx`.
5. **Finds** the newest file created in the last **15 minutes** under
   `\\zale\vol1\scratch\Kashyap\MAS\UAT\Outputfiles\output` and appends its filename
   to the doc.

## Prerequisites

One-time (already installed on this machine):
```
py.exe -m pip install pyodbc pywinauto python-docx
```

## IMPORTANT — GUI control names need tuning first

The Appeal / NGS PART B / Load-From-Database controls and the login fields are matched
by **best-effort visible text**, because the real control names can only be discovered
by running the app on the target desktop. **Run `--inspect` first**, then update the
`CONFIG` constants at the top of `scripts/raccgt_appeal_partb.py`:

```
py.exe .claude\skills\RACCGTAPPEALPARTB\scripts\raccgt_appeal_partb.py --inspect --skip-db
```

This launches the app and prints the control tree (login window, then main window)
without touching the database or writing a document. Copy the real titles /
control types into `CONTINUE_TEXTS`, `APPEAL_TEXTS`, `NGS_PARTB_TEXTS`, `LOAD_DB_TEXTS`,
`LOGIN_BUTTON_TEXTS`, `ENV_SELECTION_TEXTS`, and adjust the login edit-field logic if
needed. `CONTINUE_TEXTS` is the button on the initial screen clicked before login;
`ENV_SELECTION_TEXTS` is the environment dropdown value (default `QA (CMS)-64bit`),
selected after the credentials are filled. If the text isn't matched, it falls back to
`ENV_OPTION_NUMBER` (default 5 — "option 5" in the dropdown).

## How to run (full flow)

Run it in your **own desktop session** — it drives a visible GUI app:
```
py.exe .claude\skills\RACCGTAPPEALPARTB\scripts\raccgt_appeal_partb.py
```

Useful flags:
- `--dry-run` — DB step only **counts** the rows it would delete (safe test).
- `--skip-db` — skip the purge (e.g. when only testing the GUI).
- `--skip-gui` — DB + Word/share steps only.
- `--inspect` — dump control identifiers and exit (implies no document).
- `--debtorids 1,2,3` — override the debtorid list (default is the spec's seven).
- `--lookback-days N` — Date Received = today − N days for the load (default 30).
- `--dsn <name>` — override the DSN (default `qca_ssl`).
- `--creds <path>` — use a different `.dsn.creds`.

## Notes for Claude

- **Run it in the user's interactive desktop session**, not through a non-interactive
  tool call — it launches a GUI and needs a real desktop to click on.
- The DB deletes are **destructive and run by default**. Suggest `--dry-run` first if
  there's any doubt about the debtorid list.
- If a click fails ("Could not find 'Appeal' ..."), re-run `--inspect` and update the
  CONFIG text lists — the app layout likely changed.
- Log capture reads the bottom-most text controls; if the messages don't appear in the
  doc, use `--inspect` to identify the exact status/log control and refine
  `_bottom_text_controls` / add its automation id.
