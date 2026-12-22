---
name: CMSTDL
description: Use to reconcile a RAC MAS case-file upload subfolder against its CSV manifest — find duplicate PDF filenames listed in a run folder's CSV (column H "File Name"), write a duplicates CSV and a de-duplicated "- unique" CSV, and flag any CSV-vs-PDF count/membership discrepancy. Triggers on "CMSTDL", "check duplicates", "reconcile csv vs pdf", "RAC MAS case file upload".
---

# CMSTDL — CMS Trailing-Duplicate Locator

Reconcile a **RAC MAS case-file upload** subfolder against its CSV manifest.

## Layout it expects

```
\\lm-cms\RAC\RAC MAS CASE FILE UPLOAD R5 2026\
  ...\
    R-5-A-C-<datefrom>-<dateto>-<item>-of-<totalitems>-<rundate>-<runtime>\   (one per item)
      <one>.csv          # column H, header "File Name", lists the PDFs
      *.pdf              # the actual PDF files
```

- `<datefrom>` / `<dateto>` / `<rundate>` = `YYYYMMDD`; `<runtime>` = `HHMMSS`;
  `<item>` runs `1 .. <totalitems>`.
- Run folders are often nested a level deeper than the base, e.g.
  `...\cms1\R-5-A-C-...`. The `File Name` header may carry stray whitespace
  (e.g. `" File Name"`); it is matched with trimming.
- The folder you supply is located **directly under the base, or anywhere
  beneath it** (matched by name, or by a relative subpath like
  `cms1\R-5-A-C-...`). Then:
  - if it holds `R-5-A-C-...` subfolders with CSVs, **each** of those is processed;
  - otherwise, if the supplied folder itself holds a CSV, it is processed as the
    run folder.

## Run

You need one thing from the user: the **subfolder name** under the base share.

From the skill's `scripts/` directory:

```
py cmstdl.py --subfolder "<the subfolder name>"
```

Useful flags:
- `--base "<path>"` — override the base share (default
  `\\lm-cms\RAC\RAC MAS CASE FILE UPLOAD R5 2026`).
- `--output "<dir>"` — redirect outputs to `<dir>\<run-folder-name>\`. **By
  default, outputs are written into each run folder itself, next to the source
  CSV** (i.e. onto the share).

## Copying R-1-A run folders

To copy folders whose names start with `R-1-A` from `cms1` through `cms20` into
the archive share, run this from the `scripts/` directory:

```powershell
py.exe .\copy_r1_run_folders.py
```

By default, the script copies them directly under
`\\lm-cms\RAC\CMS TDL R1 2025`, overwriting same-named files but not deleting
destination files that are absent from the source. Use `--what-if` to preview
the copy operations without making changes. `--source-root` and
`--destination-root` can override the default share paths.

## What it produces (per run folder)

Written into the run folder next to the source CSV (or to
`<output>\<run-folder-name>\` when `--output` is given):

1. **`<run-folder-name>.csv`** — duplicates. Column A only, with the `File Name`
   header, containing **every occurrence** of any filename that appears more than
   once in the manifest (a name appearing 5× contributes 5 rows).
2. **`<original-csv-name> - unique.csv`** — a full copy of the manifest with
   duplicate rows removed, keeping **one** row per filename (all other columns
   preserved).
3. **`discrepancy - csv vs pdf.txt`** — written **only** when the unique CSV
   filename count doesn't match the actual PDF count, or membership differs:

   ```
   Total PDF files from folder: <totalpdf>
   Total PDF files from CSV: <totalpdfcsv>
   List of PDF from CSV not in folder:
   - <file1>
   ...

   List of PDF from folder not in CSV:
   - <fileA>
   ...
   ```

## Summary CSV (per run)

After all run folders are processed, one **`<subfolder> - summary.csv`** is
written that rolls up the results — one row per run folder. It goes in the
supplied subfolder (or the `--output` dir if given). Columns:

`Run Folder, Source CSV, CSV Rows, Duplicated Names, Duplicate Rows Written,
Unique Count, PDF Count, Status, Duplicates CSV, Unique CSV, Discrepancy File, Error`

`Status` is `MATCH`, `DISCREPANCY`, or `FAIL` (with the reason in `Error`).

## Behavior notes

- The `File Name` column is located by header text; if absent it falls back to
  **column H** (8th column).
- Duplicate detection uses the exact (whitespace-trimmed) filename value; empty
  cells are ignored.
- CSV-vs-folder membership is compared **case-insensitively** (Windows file
  names), so casing differences don't produce false discrepancies.
- Follow the project rule: invoke Python via **`py.exe`**, not `python`/`python3`.
