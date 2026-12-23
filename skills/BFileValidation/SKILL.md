---
name: BFileValidation
description: Use to (1) parse a fixed-width RAC "B-File" text file into a structured Excel workbook using BFileMapping.xls, and (2) validate that parsed data against the qca_ssl database using BFileQuery.xls, writing ValidationResult.xlsx. Reads the one .txt file in C:\Automation\B-File, matches each line's first 3 characters (record type) to the same-named tab in BFileMapping.xls, slices each line into named fields (column A = name, B = start position, C = length), writes ParsedBFile.xlsx, then looks up debtorid per line and runs each tab's DB query to build ValidationResult.xlsx. Triggers on "BFileValidation", "parse the B-File", "parse B file", "BFileMapping", "validate the B-File", "BFileQuery", "ValidationResult".
---

# BFileValidation — parse and validate a fixed-width B-File

This skill has two steps that run in order:

1. **Parse** the fixed-width B-File `.txt` into `ParsedBFile.xlsx` (uses `BFileMapping.xls`).
2. **Validate** `ParsedBFile.xlsx` against the `qca_ssl` database into `ValidationResult.xlsx`
   (uses `BFileQuery.xls`).

---

## Step 1 — parse a fixed-width B-File into Excel

Parse a fixed-width **B-File** `.txt` into a structured Excel workbook, driven by the
column layout defined in **BFileMapping.xls**.

## Layout it expects

```
C:\Automation\B-File\
  <something>.txt        # exactly one .txt — the fixed-width data to parse
  BFileMapping.xls       # the column-layout workbook (one tab per record type)
```

- **Each line** of the txt file begins with a **3-character record type** (e.g.
  `F01`, `F20`, `F25`, `F42`).
- **BFileMapping.xls has one tab per record type**, named exactly like those 3
  characters. Each layout tab has a header row and then one row per field:
  - **column A** = field **name** (used to name each parsed value)
  - **column B** = **start position** (1-based column in the line)
  - **column C** = field **length** (number of characters)
  - (column D "End Position" is present but not needed — start + length is enough)
- Non-layout tabs (notes / logic sheets like `Additional Logic`) are ignored
  automatically: they have no rows whose B and C columns are numeric.

## What it produces

`C:\Automation\B-File\ParsedBFile.xlsx` — **one sheet per record type** found in the
txt. Each sheet's header row is the field names (column A) from that tab, and each
subsequent row is one parsed line, sliced `line[start-1 : start-1+length]` with
trailing spaces stripped.

> Output is `.xlsx` (written with `openpyxl`; `.xls` writing is deprecated). It
> opens in Excel exactly like an `.xls`. The name is `ParsedBFile.xlsx`.

## How to run

Requires `openpyxl` and `xlrd`. Install once if needed:

```
py.exe -m pip install openpyxl xlrd
```

Then, from the project root:

```
py.exe .claude/skills/BFileValidation/scripts/parse_bfile.py
```

Defaults to `C:\Automation\B-File` for the txt, the mapping, and the output. To
point elsewhere:

```
py.exe .claude/skills/BFileValidation/scripts/parse_bfile.py ^
  --folder "C:\Automation\B-File" ^
  --txt "C:\path\to\data.txt" ^
  --mapping "C:\path\to\BFileMapping.xls" ^
  --out "C:\path\to\ParsedBFile.xlsx"
```

## After running — report to the user

- Confirm the output path and the per-record-type row/field counts printed by the
  script.
- **Surface any warning** about record types in the txt that had no matching tab
  (those lines are skipped, not parsed).
- If the folder has zero or more than one `.txt` file, the script errors out — tell
  the user which files it found.

## Step 1 notes

- Start positions in the mapping are **1-based** (they are converted to 0-based
  slices internally).
- The parser is faithful to the mapping: if a field looks wrong, check the tab's
  start/length values in `BFileMapping.xls`, not the parser.

---

## Step 2 — validate ParsedBFile against qca_ssl

Uses `scripts/validate_bfile.py` to check the parsed data against the database.

### Layout it expects

```
C:\Automation\B-File\
  ParsedBFile.xlsx       # produced by step 1
  BFileQuery.xls         # one tab per record type; cell A1 = a SQL query with a '?'
  BFileMapping.xls       # column A = ParsedBFile field, column E = matching query column
```

- **BFileQuery.xls** has tabs named like the ParsedBFile tabs (`F01`, `F20`, …). Cell
  **A1** of each tab holds one SQL query with a single `?` bind parameter. F01 uses
  the debtorid found from column K; F20 and the listed claim tabs get a debtorid
  by looking up `claimkey` as `loan.clientloanreferid`.
- **BFileMapping.xls column E ("DB")** pairs each ParsedBFile field (column A) with the
  query result column it should sit next to (e.g. `lastname → DEBTOR_lname`,
  `clientaccid → ACCOUNT_clientacctid`). Column-E names are matched to the query's
  result columns case-insensitively. A blank column E means that field has no query
  counterpart (it's shown on its own). Known query-column spelling variants in F42,
  F45, and F53 are resolved to their mapped fields.
- Credentials come from `.dsn.creds` (found by walking up from the script/CWD): keys
  `UID` and `PWD`. The DSN defaults to **`qca_ssl`** (an IBM Informix ODBC DSN).

### What it does (per the spec)

1. For F01 and any tab outside the claim-tab list, read **column K** and run
   `select debtorid from account where clientaccountid = ?` with that value.
2. For each present tab in `F20, F25, F26, F27, F29, F30, F31, F32, F33, F34,
   F35, F36, F37, F38, F39, F40, F41, F42, F43, F44, F45, F50, F51, F52, F53`,
   look up each row's `claimkey` as `clientloanreferid` in the `loan` table.
3. Replace that row's BFileQuery `?` with the resulting `debtorid`. If the row has
   no `claimkey` or the lookup finds no debtorid, the query is skipped and its DB
   side stays blank. The F20 query filters on `l.debtorid = ?`.
4. Match query results to the corresponding parsed row using its mapped claim and
   record keys. Write exactly one output row per parsed row; if there is no unique
   query-row match, leave the query side blank and report it.
   Tabs that return multiple detail rows per debtor use these row discriminators:

   | Tab | Additional row keys |
   | --- | --- |
   | F25 | `dcsclaimid`, `sgmtlinenum`, `claimrelationaudit` |
   | F29 | `dcsclaimid`, `clmrelationtoaudit` |
   | F35 | `dcsclaimid`, `clmdgnscd`, `recid`, `clmrelationtoaudit` |
   | F37 | `dcsclaimid`, `recid` |
   | F38 | `dcsclaimid`, `recid`, `clmrltcondcd`, `clmrelationtoaudit` |
   | F39 | `dcsclaimid`, `recid`, `clmrltocrnccd`, `clmrelationtoaudit` |
   | F40 | `dcsclaimid`, `docclmcntlnum`, `recid`, `clmrelationtoaudit` |
   | F41 | `dcsclaimid`, `recid`, `clmvalcd`, `clmrelationtoaudit` |
   | F42 | `dcsclaimid`, `revcntrcd`, `clmrelationtoaudit` |
   | F44 | `dcsclaimid`, `clmsrcipadmcd` |
   | F51 | `dcsclaimid`, `docclmcntlnum`, `clmrelationtoaudit` |
   | F52 | `dcsclaimid`, `recid`, `clmpoadgnsindcd`, `clmrelationtoaudit` |

   Numeric `recid` and line-number values are compared without zero-padding.
   `docclmcntlnum` remains a compared value, but is excluded from row selection where
   it does not reliably identify the corresponding query row.
5. Write, per tab, each ParsedBFile column **side-by-side** with the query column named
   in BFileMapping column E, then compare values.
6. Convert B-File date fields to the mapped query value's date representation and
   amount fields to numeric values before writing/comparing them. Comparisons use
   calendar dates and decimal amounts rather than formatted strings.

### What it produces

`C:\Automation\B-File\ValidationResult.xlsx` — one sheet per validated tab. Columns are
laid out so each ParsedBFile field is immediately followed by its mapped query column,
under a two-row header:

- **Row 1** — the source of each column: `Lookup` (the `debtorid`), `ParsedBFile`, or
  `Query`.
- **Row 2** — the actual column names: `debtorid`, then for each mapped field the
  ParsedBFile field name, the BFileMapping-column-E query column name, and a `Compare`
  column (`<field> vs <db_col>`).
- **Row 3+** — exactly one row per parsed line. Multiple query results are narrowed
  by the claim and record keys; ambiguous or missing matches leave the query side blank.
  Mapped date and amount values from the B-File are written as dates/numbers matching
  the query result's type and cell format.

After each ParsedBFile/Query pair there is a **Compare** column holding `Matched` or
`Not Matched`: mapped dates are compared by calendar date, amounts by decimal value,
and other values by normalized text (trimmed, case-insensitive; `None` -> empty). Only
fields that have a mapped query column (non-blank column E) get a Compare column.

**By default every tab in `ParsedBFile.xlsx` is processed and written** (`--tabs ALL`).
Use `--tabs F01` or a comma-separated list like `--tabs F01,F20,F25` to limit the run.

### How to run

Requires `pyodbc`, `openpyxl`, `xlrd` (`py.exe -m pip install pyodbc openpyxl xlrd`).

```
py.exe .claude/skills/BFileValidation/scripts/validate_bfile.py
```

The default run processes all parsed tabs through the last sheet and writes their
results as separate sheets in `ValidationResult.xlsx`.

Override defaults with `--folder`, `--parsed`, `--query`, `--mapping`, `--out`,
`--dsn`, `--tabs`, `--creds`.

### Claim-tab debtorid lookup

For F20 and the listed claim tabs, each row's `claimkey` is the
`loan.clientloanreferid` value. The validator looks up that value in the `loan` table
to get the row's `debtorid`, then passes that debtorid to the tab's BFileQuery. F20's
BFileQuery filters on `l.debtorid = ?`.

### After running — report to the user

- Confirm the output path and the per-tab "N/M rows matched a unique DB result" counts.
- Report **how many debtorid lookups returned a value**. If it's 0, the account/claim
  identifiers in this B-File were not found in the target DB (or need a different
  identifier/DSN); say so plainly rather than implying validation passed.
