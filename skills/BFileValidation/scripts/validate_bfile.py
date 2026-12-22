"""Validate ParsedBFile.xlsx against the qca_ssl database, writing ValidationResult.xlsx.

Flow (per the BFileValidation spec):
  1. For each line in ParsedBFile.xlsx, read column K and run
         select debtorid from account where clientaccountid = ?
     against the qca_ssl DSN (login from .dsn.creds). No match -> debtorid left blank.
  2. Look up the query for that line's tab in BFileQuery.xls (tabs are named like the
     ParsedBFile tabs, e.g. F01), replace its '?' with the debtorid from step 1, and run it.
  3. Write, per tab, each ParsedBFile column side-by-side with the query column it maps
     to. The pairing comes from BFileMapping.xls **column E ("DB")**: column A is the
     ParsedBFile field name, column E names the matching query result column. Anything
     not found is left blank.

Output: C:\\Automation\\B-File\\ValidationResult.xlsx. Defaults to every tab in
ParsedBFile.xlsx (use --tabs to select a subset).
"""

from __future__ import annotations

import argparse
import os
import sys

import pyodbc
import xlrd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font

DEFAULT_DIR = r"C:\Automation\B-File"
PARSED_NAME = "ParsedBFile.xlsx"
QUERY_NAME = "BFileQuery.xls"
MAPPING_NAME = "BFileMapping.xls"
OUTPUT_NAME = "ValidationResult.xlsx"
DEFAULT_DSN = "qca_ssl"
DEFAULT_TABS = "ALL"  # validate every ParsedBFile tab unless a subset is requested
COL_K = 10  # column K, 0-based
MAP_COL_NAME = 0  # BFileMapping column A = field name
MAP_COL_START = 1  # column B = start position (numeric on real layout rows)
MAP_COL_DB = 4  # column E = matching query result column name

ACCOUNT_SQL = "select debtorid from account where clientaccountid = ?"
DUMMY_DEBTORID = "-999999999"  # returns 0 rows but lets us read DB column names


def norm_col(name: str) -> str:
    """Normalize a column name for matching: drop any `alias.` prefix, lowercase.

    BFileMapping column E sometimes qualifies a column with its SQL table alias
    (e.g. `l.mbiid`, `c.dcsclaimid`), but the query result exposes it under the
    bare base name (`mbiid`, `dcsclaimid`). Stripping the prefix on both sides lets
    them pair up; unprefixed names are unaffected.
    """
    return name.rsplit(".", 1)[-1].strip().lower()


def values_match(bfile_val, db_val) -> str:
    """Compare a ParsedBFile value against a Query value -> 'Matched' / 'Not Matched'.

    Both sides are normalized to a stripped string (None -> '') and compared
    case-insensitively, so trailing spaces / casing don't cause false mismatches.
    """
    a = "" if bfile_val is None else str(bfile_val).strip()
    b = "" if db_val is None else str(db_val).strip()
    return "Matched" if a.casefold() == b.casefold() else "Not Matched"


def find_creds() -> str:
    """Locate .dsn.creds by walking up from this script and the CWD."""
    seeds = [os.path.dirname(os.path.abspath(__file__)), os.getcwd()]
    for seed in seeds:
        d = seed
        while True:
            candidate = os.path.join(d, ".dsn.creds")
            if os.path.isfile(candidate):
                return candidate
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent
    raise FileNotFoundError(".dsn.creds not found (walked up from script dir and CWD)")


def read_creds(path: str) -> dict[str, str]:
    creds: dict[str, str] = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if "=" in line:
                k, v = line.split("=", 1)
                creds[k.strip().upper()] = v.strip()
    if "UID" not in creds or "PWD" not in creds:
        raise ValueError(f"{path} must define UID and PWD")
    return creds


def load_queries(query_path: str) -> dict[str, str]:
    """Return {tab_name: query_text} from BFileQuery.xls (cell A1 of each tab)."""
    wb = xlrd.open_workbook(query_path)
    out: dict[str, str] = {}
    for name in wb.sheet_names():
        sh = wb.sheet_by_name(name)
        if sh.nrows and sh.ncols:
            val = sh.cell_value(0, 0)
            if isinstance(val, str) and "?" in val:
                out[name.strip()] = val
    return out


def load_mapping(mapping_path: str) -> dict[str, list[tuple[str, str]]]:
    """Return {tab: [(field_name, db_col), ...]} from BFileMapping columns A and E.

    `db_col` is '' when column E is blank. Header / blank / note rows are skipped
    (identified by a non-numeric column B, matching the parse step's layout rule).
    """
    wb = xlrd.open_workbook(mapping_path)
    out: dict[str, list[tuple[str, str]]] = {}
    for name in wb.sheet_names():
        sh = wb.sheet_by_name(name)
        pairs: list[tuple[str, str]] = []
        for r in range(sh.nrows):
            field = str(sh.cell_value(r, MAP_COL_NAME)).strip() if sh.ncols > MAP_COL_NAME else ""
            start = sh.cell_value(r, MAP_COL_START) if sh.ncols > MAP_COL_START else ""
            if not field or not isinstance(start, (int, float)):
                continue  # header / blank / non-layout row
            db_col = str(sh.cell_value(r, MAP_COL_DB)).strip() if sh.ncols > MAP_COL_DB else ""
            pairs.append((field, db_col))
        if pairs:
            out[name.strip()] = pairs
    return out


def db_columns(cur: pyodbc.Cursor, query: str) -> list[str]:
    """Run the query with a dummy debtorid to capture its result column names."""
    try:
        cur.execute(query, DUMMY_DEBTORID)
        cols = [d[0] for d in cur.description] if cur.description else []
        cur.fetchall()  # drain
        return cols
    except Exception as e:  # noqa: BLE001 - report and continue
        print(f"    ! could not read columns: {str(e)[:160]}")
        return []


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate ParsedBFile against qca_ssl -> ValidationResult.xlsx")
    ap.add_argument("--folder", default=DEFAULT_DIR)
    ap.add_argument("--parsed", help=f"Path to ParsedBFile (default: <folder>\\{PARSED_NAME})")
    ap.add_argument("--query", help=f"Path to BFileQuery.xls (default: <folder>\\{QUERY_NAME})")
    ap.add_argument("--mapping", help=f"Path to BFileMapping.xls (default: <folder>\\{MAPPING_NAME})")
    ap.add_argument("--out", help=f"Output path (default: <folder>\\{OUTPUT_NAME})")
    ap.add_argument("--dsn", default=DEFAULT_DSN)
    ap.add_argument("--tabs", default=DEFAULT_TABS,
                    help=f"Comma-separated tabs to validate, or ALL (default: {DEFAULT_TABS})")
    ap.add_argument("--creds", help="Path to .dsn.creds (default: search upward)")
    args = ap.parse_args()

    parsed_path = args.parsed or os.path.join(args.folder, PARSED_NAME)
    query_path = args.query or os.path.join(args.folder, QUERY_NAME)
    mapping_path = args.mapping or os.path.join(args.folder, MAPPING_NAME)
    out_path = args.out or os.path.join(args.folder, OUTPUT_NAME)
    creds_path = args.creds or find_creds()

    for label, p in (("ParsedBFile", parsed_path), ("BFileQuery", query_path), ("BFileMapping", mapping_path)):
        if not os.path.isfile(p):
            raise FileNotFoundError(f"{label} not found: {p}")

    creds = read_creds(creds_path)
    print(f"ParsedBFile : {parsed_path}")
    print(f"BFileQuery  : {query_path}")
    print(f"Output      : {out_path}")
    print(f"BFileMapping: {mapping_path}")
    print(f"DSN         : {args.dsn}   (creds: {creds_path})")

    queries = load_queries(query_path)
    mapping = load_mapping(mapping_path)
    print(f"Loaded {len(queries)} tab queries and {len(mapping)} mapping tabs.")

    cn = pyodbc.connect(f"DSN={args.dsn};UID={creds['UID']};PWD={creds['PWD']}", timeout=30)
    cur = cn.cursor()

    parsed = load_workbook(parsed_path, read_only=True)
    out_wb = Workbook()
    out_wb.remove(out_wb.active)

    debtor_cache: dict[str, str] = {}       # clientaccid -> debtorid ('' if none)
    result_cache: dict[tuple[str, str], list[tuple]] = {}  # (tab, debtorid) -> rows
    lookups_hit = 0

    def lookup_debtorid(clientaccid: str) -> str:
        nonlocal lookups_hit
        key = str(clientaccid).strip()
        if not key:
            return ""
        if key in debtor_cache:
            return debtor_cache[key]
        try:
            cur.execute(ACCOUNT_SQL, key)
            row = cur.fetchone()
            val = str(row[0]) if row and row[0] is not None else ""
        except Exception as e:  # noqa: BLE001
            print(f"    ! debtorid lookup failed for {key!r}: {str(e)[:120]}")
            val = ""
        debtor_cache[key] = val
        if val:
            lookups_hit += 1
        return val

    if args.tabs.strip().upper() == "ALL":
        target_tabs = list(parsed.sheetnames)
    else:
        target_tabs = [t.strip() for t in args.tabs.split(",") if t.strip()]

    center = Alignment(horizontal="center")
    for tab in target_tabs:
        if tab not in parsed.sheetnames:
            print(f"  {tab}: not a tab in ParsedBFile, skipped")
            continue
        pairs = mapping.get(tab)
        if not pairs:
            print(f"  {tab}: no BFileMapping layout, skipped")
            continue

        rows = list(parsed[tab].iter_rows(values_only=True))
        if not rows:
            continue
        parsed_header = [str(c).strip() if c is not None else "" for c in rows[0]]
        pindex = {name: i for i, name in enumerate(parsed_header)}
        data_rows = rows[1:]

        query = queries.get(tab)
        result_cols = db_columns(cur, query) if query else []
        db_index = {norm_col(c): i for i, c in enumerate(result_cols)}

        # Build the column plan: a "debtorid" lookup column, then each ParsedBFile field
        # placed side-by-side with the query column named in BFileMapping column E, and a
        # "Compare" column (Matched / Not Matched) after each such pair.
        # Each entry: (source_label, header_name, kind, ref). `ref` is a column index for
        # bfile/db, or a (bfile_index, db_index) tuple for the compare column.
        plan: list = [("Lookup", "debtorid", "debtorid", None)]
        for field, db_col in pairs:
            bfile_ref = pindex.get(field)
            plan.append(("ParsedBFile", field, "bfile", bfile_ref))
            if db_col:
                db_ref = db_index.get(norm_col(db_col))
                plan.append(("Query", db_col, "db", db_ref))
                plan.append(("Compare", f"{field} vs {db_col}", "cmp", (bfile_ref, db_ref)))
                if norm_col(db_col) not in db_index:
                    print(f"    ! {tab}: mapping DB column {db_col!r} not found in query result")

        ws_out = out_wb.create_sheet(title=tab)
        ws_out.append([p[0] for p in plan])   # row 1: source label (ParsedBFile / Query)
        ws_out.append([p[1] for p in plan])   # row 2: the real column names, side by side
        for cell in ws_out[1]:
            cell.font = Font(bold=True)
            cell.alignment = center
        for cell in ws_out[2]:
            cell.font = Font(bold=True)

        matched = 0
        for row in data_rows:
            clientaccid = row[COL_K] if len(row) > COL_K else None
            debtorid = lookup_debtorid(clientaccid) if clientaccid not in (None, "") else ""

            db_result: list[tuple] = []
            if query and debtorid:
                ck = (tab, debtorid)
                if ck in result_cache:
                    db_result = result_cache[ck]
                else:
                    try:
                        cur.execute(query, debtorid)
                        db_result = cur.fetchall()
                    except Exception as e:  # noqa: BLE001
                        print(f"    ! {tab} query failed for debtorid={debtorid}: {str(e)[:120]}")
                        db_result = []
                    result_cache[ck] = db_result
            if db_result:
                matched += 1

            for res in (db_result or [None]):
                def bfile_value(ref):
                    return row[ref] if (ref is not None and ref < len(row)) else None

                def db_value(ref):
                    if res is not None and ref is not None and ref < len(res):
                        return res[ref]
                    return None

                out_row = []
                for _src, _name, kind, ref in plan:
                    if kind == "debtorid":
                        out_row.append(debtorid)
                    elif kind == "bfile":
                        out_row.append(bfile_value(ref))
                    elif kind == "db":
                        out_row.append(db_value(ref))
                    else:  # cmp
                        b_ref, d_ref = ref
                        out_row.append(values_match(bfile_value(b_ref), db_value(d_ref)))
                ws_out.append(out_row)

        note = "no query tab" if not query else f"{matched}/{len(data_rows)} rows matched a DB result"
        print(f"  {tab}: {len(data_rows)} parsed rows, {len(pairs)} mapped fields -> {note}")

    cn.close()
    out_wb.save(out_path)
    print(f"\nDebtorid lookups that returned a value: {lookups_hit}")
    print(f"Saved: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
