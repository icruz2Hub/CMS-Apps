---
name: LP-ESMDS
description: End-to-end RAC eMDR/esMD letter-print run on QA. Part 1 (DB, qca_ssl via .dsn.creds) flags a provider for eMDR/esMD and logs the request — sets masterprovider.emdrflag = 'E' for a given prvdrnpi + prvdrlegacyid, sets prvdrnpi / prvdrlegacyid / billprvdrnpi / billprvdrlegacyid on an account row by debtorid, then inserts a transactionhist row (stepevent 006, stepeffect 'Rq') using max(txnserialnum) + 1, as one all-or-nothing transaction. Part 2 drives the CMSLetterPrintingOS GUI (C:\Program Files (x86)\Performant\CMSLetterPrintingOutSource\Release) — login to QA, Region RAC CONTRACT 2017 - REGION 1, letter type RRLF, Process Letters — then writes the result files and compares the esMD pickup JSON letterId against the DB. Triggers on "LP-ESMDS", "set the emdr flag", "esMD provider setup", "insert transactionhist 006", "letter print esMD setup", "run the LP application", "CMSLetterPrintingOS", "process letters".
---

# LP-ESMDS — eMDR/esMD provider setup + letter-print run

Full QA smoke test for an eMDR (electronic Medical Documentation Request) letter-print
run: prepare the provider/account in the DB, write the `transactionhist` request row,
drive the **CMSLetterPrintingOS** application through the run, then verify the esMD
pickup response.

Stage names below (`db`, `login`, `region`, …) are the ones `lp_run.py` uses.

## Part 1 — DB setup (`db` stage, [lp_esmds.py](scripts/lp_esmds.py))

All four steps run inside **one transaction** — if any statement fails, or either
update matches **0 rows**, everything is rolled back and nothing is saved.

1. **`masterprovider`** — set `emdrflag = 'E'` where `prvdrnpi` + `prvdrlegacyid` match.
2. **`account`** — set `prvdrnpi`, `prvdrlegacyid`, `billprvdrnpi`, `billprvdrlegacyid`
   for the given `debtorid`.
3. **`select max(txnserialnum) from transactionhist`** → next serial = **max + 1**.
4. **`insert into transactionhist`** with that serial:

   | Column | Value | | Column | Value |
   |---|---|---|---|---|
   | `txnserialnum` | max + 1 | | `destparty` | `D` |
   | `debtorid` | 5673445 | | `destpartypriority` | `01` |
   | `accountid` | 1 | | `desttype` | `X` |
   | `stepactivity` | `L` | | `destpriority` | `99` |
   | `stepeffect` | `Rq` | | `posteddatetime` | `today` |
   | `functionid` | `R` | | `systemtype` | `PL` |
   | `stepevent` | `006` | | `agentid` | 18426 |
   | `stepsource` | `XX` | | `details` | `\|0` |
   | `steptargetparty` | `D` | | `remarks` | `' '` (single space) |
   | `targetpriority` | `01` | | | |

Before and after the write it prints the current `masterprovider` / `account` values and
reads the inserted row back, so the change is auditable in the output.

## Part 2 — the LP application

Drives `CMSLetterPrintingOS.exe` from
`C:\Program Files (x86)\Performant\CMSLetterPrintingOutSource\Release` with `pywinauto`
(UIA backend). One script per screen, so a failure can be resumed from that screen
rather than restarting the run.

| Stage | Script | Screen / action |
|---|---|---|
| `login` | [lp_login.py](scripts/lp_login.py) | launch the exe → **Continue** on the Security Warning → UID/PWD from `.dsn.creds` → "Connecting to" **option 4 = D) QA1(CMS-Audit)** → **Login** |
| `region` | [lp_region.py](scripts/lp_region.py) | Change Region → **option 2 = RAC CONTRACT 2017 - REGION 1** (option 1 is the `---Select Region---` placeholder) → **Ok** |
| `letters` | [lp_letters.py](scripts/lp_letters.py) | CMS Letter Printing → Letters combo → **last item, Review Results Letter - OP/UP (RRLF)** → **Continue** |
| `process` | [lp_process.py](scripts/lp_process.py) | Review Result Letter → logs the grid + counters, clicks **Process Letters**, watches status/counters for up to 240 s |
| `capture` | [lp_capture.py](scripts/lp_capture.py) | reads `txtPostpayUPOPStatus` + the six counters, writes `LP-ESMD-RESULT-<ts>.txt`, clicks **Close** |
| `esmd` | [esmd_result.py](scripts/esmd_result.py) | newest JSON under the esMD RRL share vs `max(letterrequestid)`, writes `ESMD-RESULT-RESULT-<ts>.txt` |

Both result files land in `C:\SMOKETEST-APP\CMSLPESMD`, timestamped so repeat runs never
overwrite each other.

- **Verdict in `LP-ESMD-RESULT`**: `Successful LP Run` when the status text contains
  *process* + *complete* (the app writes "Processing complete."), else `Failed LP run`.
- **Verdict in `ESMD-RESULT-RESULT`**: `ESMD Successfully PickUp the RRL package` when the
  JSON `letterId` matches `select max(letterrequestid) from providerletterclms where
  debtorid = 5673445`. The JSON zero-pads (`0003542994`) and the DB holds an int, so the
  compare is **numeric**, with a string fallback.
- esMD share: `\\Lv-qamediafs01\esmd\esMDPickupResponseDocs\RRL\ES0019`.

Combo selections are made with the **keyboard** (`{HOME}`/`{DOWN}`/`{END}` + `{ENTER}`)
after clicking the combo open. Programmatic `.select()` on these WinForms combos can set
the value without firing `SelectedIndexChanged`, which leaves dependent controls disabled.
Each selection is verified against an expected substring and the script **aborts rather
than clicking through** if it doesn't match.

## Run

Everything, in order — [lp_run.py](scripts/lp_run.py) sequences the stages and stops at
the first failure:

```
py.exe .claude\skills\LP-ESMDS\scripts\lp_run.py
```

Always dry-run the DB part first if you haven't run it yet:

```
py.exe .claude\skills\LP-ESMDS\scripts\lp_run.py --dry-run
```

Useful `lp_run.py` flags:

- `--start <stage>` / `--stop <stage>` — run a slice; `--start login` skips the DB write
  when it's already been applied, `--start region` resumes into an app already logged in.
- `--only <stage>` — one stage.
- `--skip <stage>` — repeatable.
- `--kill-existing` — kill a running `CMSLetterPrintingOS` before `login`. Without it, the
  run **aborts** if one is already up, because a second instance fights the first for the
  same windows.
- `--dry-run` — DB stage only, rolled back; no GUI is launched.

Any stage can also be run on its own (`py.exe lp_login.py` etc.) from the `scripts/`
directory — that's how they were built and debugged.

### Defaults (the values this was written for)

| Flag | Default |
|------|---------|
| `--npi` | `1003996000` |
| `--legacyid` | `017031` |
| `--debtorid` | `5673445` |
| `--emdrflag` | `E` |
| `--accountid` | `1` |
| `--agentid` | `18426` |
| `--dsn` | `qca_ssl` |

Other flags:

- `--dry-run` — counts the rows each update *would* touch, computes the next
  `txnserialnum`, prints the insert, then rolls back. **Writes nothing.**
- `--role <ROLE>` — runs `set role <ROLE>` before the writes, for the case where the
  login lacks direct update/insert rights. It executes under autocommit *before* the
  transaction opens, because Informix rejects `set role` inside an open transaction.
- `--creds <path>` — alternate credentials file (default: search upward for `.dsn.creds`).

## Behavior notes

- **All-or-nothing.** `autocommit` is off; a single `commit()` happens only after all
  four steps succeed. A 0-row update is treated as an error (wrong NPI / legacy id /
  debtorid is far more likely than an intentional no-match), so you can't silently get
  a `transactionhist` row without the provider actually being flagged.
- **`posteddatetime` uses the Informix `today` keyword**, inline in the SQL rather than
  bound as a parameter — the server's date is used, not this machine's.
- **`prvdrnpi` types differ between the two tables.** `masterprovider.prvdrnpi` is
  matched as a **string** (`'1003996000'`) and `account.prvdrnpi` is written as an
  **integer** (`1003996000`), matching the original SQL. Don't "tidy" these into one
  form without checking the column types.
- **Duplicate guard.** After computing max + 1 it checks that serial doesn't already
  exist and aborts if it does.
- ⚠️ **`max(txnserialnum) + 1` is inherently racy.** If another session inserts between
  the `select` and the `insert`, both could pick the same serial. The duplicate check
  narrows the window but cannot close it — this is fine for single-user QA work, but
  don't run two copies at once, and don't treat this as a safe production ID strategy.
  (The table has no sequence/serial default; this mirrors the SQL as specified.)

## Prerequisites

- `py.exe -m pip install pyodbc pywinauto pywin32 psutil`.
- The **QCA_SSL** ODBC DSN configured in Windows.
- `.dsn.creds` at the project root defining `UID` and `PWD` — used for **both** the DB
  connection and the LP application login. Never commit it.
- `CMSLetterPrintingOS.exe` installed at the Release path above.
- The GUI stages drive a **real, visible desktop session** — they click and type. Don't
  use the machine while a run is in progress, and don't run two copies at once.
- Reachable network share `\\Lv-qamediafs01\esmd\...` for the `esmd` stage.

## Verified

- **DB stage:** dry-run and the real write have both been executed against `qca_ssl`.
  Both target rows resolve to exactly 1 row each and the insert commits.
  Note that `masterprovider.emdrflag` was already `'E'` and the `account` provider ids
  already matched the targets, so the two updates are value-level no-ops (they still
  report 1 row updated each) — the `transactionhist` insert is the only new data.
- **GUI stages:** built and run screen-by-screen against QA; the automation ids, combo
  positions and status-field parsing come from that live session.
- **`lp_run.py`** is the new orchestrator around those verified scripts.
