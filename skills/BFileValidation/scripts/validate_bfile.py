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
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation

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
CLAIMKEY_TABS = frozenset({
    "F20", "F25", "F26", "F27", "F29", "F30", "F31", "F32", "F33",
    "F34", "F35", "F36", "F37", "F38", "F39", "F40", "F41", "F42",
    "F43", "F44", "F45", "F50", "F51", "F52", "F53",
})
MATCH_KEY_FIELDS = frozenset({
    "claimkey", "claimlinenumber", "clientaccid", "clmcntnum", "dcsclaimid",
    "docclmcntnum", "docclmcntlnum", "providerid", "providernpi",
    "billinglegacyid", "billingprvdrnpi", "recid", "referenceclmid",
    "refclmlinenum", "refclaimcntlnum",
})
TAB_ADDITIONAL_MATCH_KEY_FIELDS = {
    "F25": frozenset({"sgmtlinenum", "claimrelationaudit"}),
    "F29": frozenset({"clmrelationtoaudit"}),
    "F35": frozenset({"clmdgnscd", "clmrelationtoaudit"}),
    "F38": frozenset({"clmrltcondcd", "clmrelationtoaudit"}),
    "F39": frozenset({"clmrltocrnccd", "clmrelationtoaudit"}),
    "F41": frozenset({"clmvalcd", "clmrelationtoaudit"}),
    "F42": frozenset({"revcntrcd", "clmrelationtoaudit"}),
    "F44": frozenset({"clmsrcipadmcd"}),
    "F40": frozenset({"clmrelationtoaudit"}),
    "F51": frozenset({"clmrelationtoaudit"}),
    "F52": frozenset({"clmpoadgnsindcd", "clmrelationtoaudit"}),
}
TAB_IGNORED_MATCH_KEY_FIELDS = {
    "F25": frozenset({"clmcntnum"}),
    "F29": frozenset({"docclmcntlnum"}),
    "F35": frozenset({"docclmcntlnum"}),
    "F37": frozenset({"docclmcntlnum"}),
    "F38": frozenset({"docclmcntlnum"}),
    "F39": frozenset({"docclmcntlnum"}),
    "F41": frozenset({"docclmcntlnum"}),
    "F42": frozenset({"docclmcntlnum", "recid"}),
    "F44": frozenset({"docclmcntlnum"}),
    "F52": frozenset({"docclmcntlnum"}),
}
NUMERIC_MATCH_KEY_FIELDS = frozenset({
    "claimlinenumber", "recid", "refclaimcntlnum", "refclmlinenum",
})
QUERY_COLUMN_ALIASES = {
    "F42": {
        "revcntortaf1lndcd": "revcntrotaf1indcd",
        "revcntortaf2lndcd": "revcntrotaf2indcd",
        "revcntrdcdcnsamt": "revcntrrdcdcnsamt",
        "revcntrmsp1damt": "revcntrmsp1pdamt",
        "revcntrmsp2damt": "revcntrmsp2pdamt",
        "revctrhcpcscd1": "revctrhcpcscd",
        "vulnerabilityreason": "vulnerabltyreason",
    },
    "F45": {
        "refclaimcntlnum": "refclaimcntnum",
    },
    "F53": {
        "nchpoadgnstlrindcd": "nchpoadgnsetlrindcd",
        "clmpoadgnsindcd": "clmpoadgnseindcd",
    },
}
MAP_COL_NAME = 0  # BFileMapping column A = field name
MAP_COL_START = 1  # column B = start position (numeric on real layout rows)
MAP_COL_DB = 4  # column E = matching query result column name

ACCOUNT_SQL = "select debtorid from account where clientaccountid = ?"
LOAN_DEBTOR_SQL = "select debtorid from loan where clientloanreferid = ?"
DUMMY_DEBTORID = "-999999999"  # returns 0 rows but lets us read DB column names


def norm_col(name: str) -> str:
    """Normalize a column name for matching: drop any `alias.` prefix, lowercase.

    BFileMapping column E sometimes qualifies a column with its SQL table alias
    (e.g. `l.mbiid`, `c.dcsclaimid`), but the query result exposes it under the
    bare base name (`mbiid`, `dcsclaimid`). Stripping the prefix on both sides lets
    them pair up; unprefixed names are unaffected.
    """
    return name.rsplit(".", 1)[-1].strip().lower()


def resolve_db_index(tab: str, name: str, db_index: dict[str, int]) -> int | None:
    normalized = norm_col(name)
    normalized = QUERY_COLUMN_ALIASES.get(tab, {}).get(normalized, normalized)
    return db_index.get(normalized)


def norm_value(value) -> str:
    """Normalize identifiers for matching parsed records across tabs."""
    return "" if value is None else str(value).strip().casefold()


def norm_match_value(value, field: str) -> str:
    normalized = norm_value(value)
    if field.strip().lower() in NUMERIC_MATCH_KEY_FIELDS and normalized.isdigit():
        return str(int(normalized))
    return normalized


def is_date_field(field: str) -> bool:
    name = field.strip().lower()
    return "date" in name or name in {"dob", "dod"}


def is_amount_field(field: str) -> bool:
    name = field.strip().lower()
    return "amt" in name or "amount" in name


def parse_date_value(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip() if value is not None else ""
    for date_format in (
        "%Y%m%d",
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
        "%m/%d/%Y",
        "%m/%d/%Y %H:%M:%S",
        "%m-%d-%Y",
    ):
        try:
            return datetime.strptime(text, date_format).date()
        except ValueError:
            continue
    return None


def parse_amount_value(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    elif text.endswith("-"):
        text = "-" + text[:-1]
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def convert_bfile_value(value, db_value, field: str):
    if value in (None, ""):
        return value
    if is_date_field(field):
        parsed_date = parse_date_value(value)
        if parsed_date is None:
            return value
        if isinstance(db_value, datetime):
            return datetime.combine(parsed_date, time.min)
        if isinstance(db_value, date):
            return parsed_date
        if isinstance(db_value, str):
            db_text = db_value.strip()
            for date_format in (
                "%Y%m%d",
                "%Y-%m-%d",
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M:%S.%f",
                "%m/%d/%Y",
                "%m/%d/%Y %H:%M:%S",
                "%m-%d-%Y",
            ):
                try:
                    datetime.strptime(db_text, date_format)
                    return parsed_date.strftime(date_format)
                except ValueError:
                    continue
        return datetime.combine(parsed_date, time.min)
    if is_amount_field(field):
        amount = parse_amount_value(value)
        if amount is None:
            return value
        if isinstance(db_value, str):
            db_amount = parse_amount_value(db_value)
            if db_amount is not None:
                scale = max(0, -db_amount.as_tuple().exponent)
                return f"{amount:.{scale}f}"
        return amount
    return value


def select_db_result(
    results: list[tuple],
    parsed_row: tuple,
    parsed_index: dict[str, int],
    db_index: dict[str, int],
    mapping_pairs: list[tuple[str, str]],
    tab: str,
) -> tuple[tuple | None, str]:
    """Select one query row by claim and record keys, or report why it is not unique."""
    if not results:
        return None, "no-key-match"
    if tab not in CLAIMKEY_TABS and len(results) == 1:
        return results[0], ""

    candidates = results

    for field, db_col in mapping_pairs:
        field_name = field.strip().lower()
        if field_name in TAB_IGNORED_MATCH_KEY_FIELDS.get(tab, frozenset()):
            continue
        if (
            field_name not in MATCH_KEY_FIELDS
            and field_name not in TAB_ADDITIONAL_MATCH_KEY_FIELDS.get(tab, frozenset())
        ) or not db_col:
            continue
        parsed_col = parsed_index.get(field)
        db_col_index = resolve_db_index(tab, db_col, db_index)
        if parsed_col is None or db_col_index is None or parsed_col >= len(parsed_row):
            continue
        parsed_value = parsed_row[parsed_col]
        if parsed_value in (None, ""):
            continue
        matching = [
            result for result in candidates
            if db_col_index < len(result)
            and norm_match_value(result[db_col_index], field_name)
            == norm_match_value(parsed_value, field_name)
        ]
        if matching:
            candidates = matching
            if len(candidates) == 1:
                return candidates[0], ""
        elif len(candidates) == 1:
            return None, "no-key-match"

    if len(candidates) == 1:
        return candidates[0], ""
    return None, "ambiguous" if candidates else "no-key-match"


def values_match(bfile_val, db_val, field: str = "") -> str:
    """Compare a ParsedBFile value against a Query value -> 'Matched' / 'Not Matched'.

    Date and amount fields are compared as typed values; other fields are compared
    as stripped, case-insensitive strings.
    """
    if is_date_field(field):
        a = parse_date_value(bfile_val)
        b = parse_date_value(db_val)
        if a is not None and b is not None:
            return "Matched" if a == b else "Not Matched"
    elif is_amount_field(field):
        a = parse_amount_value(bfile_val)
        b = parse_amount_value(db_val)
        if a is not None and b is not None:
            return "Matched" if a == b else "Not Matched"
    elif field.strip().lower() in NUMERIC_MATCH_KEY_FIELDS:
        return (
            "Matched"
            if norm_match_value(bfile_val, field) == norm_match_value(db_val, field)
            else "Not Matched"
        )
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
    loan_debtor_cache: dict[str, str] = {}   # clientloanreferid -> debtorid ('' if none)
    result_cache: dict[tuple[str, str], list[tuple]] = {}  # (tab, query parameter) -> rows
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

    def lookup_debtorid_by_clientloanreferid(clientloanreferid: object) -> str:
        nonlocal lookups_hit
        key = str(clientloanreferid).strip()
        if not key:
            return ""
        if key in loan_debtor_cache:
            return loan_debtor_cache[key]
        try:
            cur.execute(LOAN_DEBTOR_SQL, key)
            row = cur.fetchone()
            val = str(row[0]) if row and row[0] is not None else ""
        except Exception as e:  # noqa: BLE001
            print(f"    ! clientloanreferid debtorid lookup failed: {str(e)[:120]}")
            val = ""
        loan_debtor_cache[key] = val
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
        claimkey_index = pindex.get("claimkey")
        if tab in CLAIMKEY_TABS and claimkey_index is None:
            print(f"    ! {tab}: missing claimkey field; debtorid lookup and query skipped")

        query = queries.get(tab)
        result_cols = db_columns(cur, query) if query else []
        db_index = {norm_col(c): i for i, c in enumerate(result_cols)}

        # Build the column plan: a "debtorid" lookup column, then each ParsedBFile field
        # placed side-by-side with the query column named in BFileMapping column E, and a
        # "Compare" column (Matched / Not Matched) after each such pair.
        # Each entry: (source_label, header_name, kind, ref). `ref` is a column index for
        # bfile/db, or a (bfile_index, db_index) tuple for the compare column.
        plan: list = [("Lookup", "debtorid", "debtorid", None)]
        bfile_value_formats: dict[int, tuple[int | None, int | None, str]] = {}
        for field, db_col in pairs:
            bfile_ref = pindex.get(field)
            bfile_output_col = len(plan)
            plan.append(("ParsedBFile", field, "bfile", bfile_ref))
            db_ref = None
            db_output_col = None
            if db_col:
                db_ref = resolve_db_index(tab, db_col, db_index)
                db_output_col = len(plan)
                plan.append(("Query", db_col, "db", db_ref))
                plan.append(("Compare", f"{field} vs {db_col}", "cmp", (bfile_ref, db_ref, field)))
                if db_ref is None:
                    print(f"    ! {tab}: mapping DB column {db_col!r} not found in query result")
            if db_col and (is_date_field(field) or is_amount_field(field)):
                bfile_value_formats[bfile_output_col] = (db_ref, db_output_col, field)
        number_format_pairs = [
            (bfile_col, db_output_col)
            for bfile_col, (_db_ref, db_output_col, _field) in bfile_value_formats.items()
            if db_output_col is not None
        ]

        ws_out = out_wb.create_sheet(title=tab)
        ws_out.append([p[0] for p in plan])   # row 1: source label (ParsedBFile / Query)
        ws_out.append([p[1] for p in plan])   # row 2: the real column names, side by side
        for cell in ws_out[1]:
            cell.font = Font(bold=True)
            cell.alignment = center
        for cell in ws_out[2]:
            cell.font = Font(bold=True)

        matched = 0
        missing_claimkey_debtorids = 0
        unmatched_query_rows = 0
        ambiguous_query_rows = 0
        for row in data_rows:
            if tab in CLAIMKEY_TABS:
                claimkey = row[claimkey_index] if claimkey_index is not None and claimkey_index < len(row) else None
                debtorid = lookup_debtorid_by_clientloanreferid(claimkey) if claimkey not in (None, "") else ""
                if not debtorid:
                    missing_claimkey_debtorids += 1
                query_param = debtorid
            else:
                clientaccid = row[COL_K] if len(row) > COL_K else None
                debtorid = lookup_debtorid(clientaccid) if clientaccid not in (None, "") else ""
                query_param = debtorid

            db_result: list[tuple] = []
            if query and query_param not in (None, ""):
                ck = (tab, str(query_param).strip())
                if ck in result_cache:
                    db_result = result_cache[ck]
                else:
                    try:
                        cur.execute(query, query_param)
                        db_result = cur.fetchall()
                    except Exception as e:  # noqa: BLE001
                        print(f"    ! {tab} query failed: {str(e)[:120]}")
                        db_result = []
                    result_cache[ck] = db_result
            selected_result = None
            if query and query_param not in (None, ""):
                selection_pairs = pairs
                if tab == "F20":
                    selection_pairs = [("claimkey", "LOAN_clientloanreferid"), *pairs]
                selected_result, selection_status = select_db_result(
                    db_result,
                    row,
                    pindex,
                    db_index,
                    selection_pairs,
                    tab,
                )
                if selected_result is not None:
                    matched += 1
                elif selection_status == "ambiguous":
                    ambiguous_query_rows += 1
                else:
                    unmatched_query_rows += 1

            def bfile_value(ref):
                return row[ref] if (ref is not None and ref < len(row)) else None

            def db_value(ref):
                if selected_result is not None and ref is not None and ref < len(selected_result):
                    return selected_result[ref]
                return None

            out_row = []
            for output_col, (_src, _name, kind, ref) in enumerate(plan):
                if kind == "debtorid":
                    out_row.append(debtorid)
                elif kind == "bfile":
                    value = bfile_value(ref)
                    format_info = bfile_value_formats.get(output_col)
                    if format_info is not None:
                        db_ref, _db_output_col, field = format_info
                        value = convert_bfile_value(value, db_value(db_ref), field)
                    out_row.append(value)
                elif kind == "db":
                    out_row.append(db_value(ref))
                else:  # cmp
                    b_ref, d_ref, field = ref
                    out_row.append(values_match(bfile_value(b_ref), db_value(d_ref), field))
            ws_out.append(out_row)
            output_row = ws_out.max_row
            for bfile_col, db_output_col in number_format_pairs:
                bfile_cell = ws_out.cell(output_row, bfile_col + 1)
                db_cell = ws_out.cell(output_row, db_output_col + 1)
                if bfile_cell.value is not None and db_cell.value is not None:
                    bfile_cell.number_format = db_cell.number_format

        note = "no query tab" if not query else f"{matched}/{len(data_rows)} rows matched a unique DB result"
        print(f"  {tab}: {len(data_rows)} parsed rows, {len(pairs)} mapped fields -> {note}")
        if missing_claimkey_debtorids:
            print(f"    ! {tab}: {missing_claimkey_debtorids} rows had no debtorid for claimkey")
        if unmatched_query_rows:
            print(f"    ! {tab}: {unmatched_query_rows} rows had no unique query result matching their record keys")
        if ambiguous_query_rows:
            print(f"    ! {tab}: {ambiguous_query_rows} rows had multiple query results matching their record keys")

    cn.close()
    out_wb.save(out_path)
    print(f"\nDebtorid lookups that returned a value: {lookups_hit}")
    print(f"Saved: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
