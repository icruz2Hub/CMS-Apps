"""Parse a fixed-width B-File .txt using BFileMapping.xls and write ParsedBFile.xlsx.

Layout of the mapping workbook (one tab per record type, e.g. F01, F20, F25 ...):
    column A = field name        -> used to name each parsed value
    column B = start position    -> 1-based start column in the txt line
    column C = length            -> number of characters to read

For each line in the txt file, the first 3 characters are the record type. That
record type is matched to a tab of the same name in the mapping workbook, and the
line is sliced into named fields per that tab's layout.

Output: one sheet per record type, header row = field names, one data row per line.
"""

from __future__ import annotations

import argparse
import glob
import os
import sys

import xlrd
from openpyxl import Workbook

DEFAULT_DIR = r"C:\Automation\B-File"
MAPPING_NAME = "BFileMapping.xls"
OUTPUT_NAME = "ParsedBFile.xlsx"


def find_txt_file(folder: str) -> str:
    """Return the single .txt file in the folder (error if not exactly one)."""
    txts = sorted(glob.glob(os.path.join(folder, "*.txt")))
    if not txts:
        raise FileNotFoundError(f"No .txt file found in {folder}")
    if len(txts) > 1:
        raise ValueError(
            f"Expected exactly one .txt file in {folder}, found {len(txts)}: "
            + ", ".join(os.path.basename(t) for t in txts)
        )
    return txts[0]


def _as_int(value) -> int | None:
    """Coerce an xls cell value to int, or None if it isn't a number."""
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        s = value.strip()
        if s.replace(".", "", 1).isdigit():
            return int(float(s))
    return None


def load_layouts(mapping_path: str) -> dict[str, list[tuple[str, int, int]]]:
    """Read the mapping workbook into {record_type: [(name, start, length), ...]}.

    A tab is treated as a record-type layout only when it contains data rows whose
    column B (start) and column C (length) are numeric. Non-layout tabs (notes,
    logic sheets) are skipped automatically because their rows fail that test.
    """
    wb = xlrd.open_workbook(mapping_path)
    layouts: dict[str, list[tuple[str, int, int]]] = {}
    for sheet_name in wb.sheet_names():
        sheet = wb.sheet_by_name(sheet_name)
        fields: list[tuple[str, int, int]] = []
        for r in range(sheet.nrows):
            name = sheet.cell_value(r, 0) if sheet.ncols > 0 else ""
            start = _as_int(sheet.cell_value(r, 1)) if sheet.ncols > 1 else None
            length = _as_int(sheet.cell_value(r, 2)) if sheet.ncols > 2 else None
            name = str(name).strip()
            if not name or start is None or length is None:
                continue  # header, blank, or note row
            fields.append((name, start, length))
        if fields:
            layouts[sheet_name.strip()] = fields
    return layouts


def parse_line(line: str, fields: list[tuple[str, int, int]]) -> list[str]:
    """Slice a line into values using (name, start, length) field specs."""
    values = []
    for _name, start, length in fields:
        begin = start - 1  # start positions are 1-based
        values.append(line[begin:begin + length].rstrip())
    return values


def main() -> int:
    ap = argparse.ArgumentParser(description="Parse a B-File txt into ParsedBFile.xlsx")
    ap.add_argument("--folder", default=DEFAULT_DIR,
                    help=f"Folder containing the txt + mapping (default: {DEFAULT_DIR})")
    ap.add_argument("--txt", help="Explicit path to the txt file (default: the one .txt in --folder)")
    ap.add_argument("--mapping", help=f"Path to mapping workbook (default: <folder>\\{MAPPING_NAME})")
    ap.add_argument("--out", help=f"Output path (default: <folder>\\{OUTPUT_NAME})")
    args = ap.parse_args()

    folder = args.folder
    txt_path = args.txt or find_txt_file(folder)
    mapping_path = args.mapping or os.path.join(folder, MAPPING_NAME)
    out_path = args.out or os.path.join(folder, OUTPUT_NAME)

    if not os.path.isfile(mapping_path):
        raise FileNotFoundError(f"Mapping workbook not found: {mapping_path}")

    print(f"Text file : {txt_path}")
    print(f"Mapping   : {mapping_path}")
    print(f"Output    : {out_path}")

    layouts = load_layouts(mapping_path)
    print(f"Loaded {len(layouts)} record-type layouts: {', '.join(sorted(layouts))}")

    out_wb = Workbook()
    out_wb.remove(out_wb.active)  # drop the default sheet
    sheets: dict[str, object] = {}
    counts: dict[str, int] = {}
    unmapped: dict[str, int] = {}
    line_no = 0

    with open(txt_path, "r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.rstrip("\r\n")
            if not line.strip():
                continue
            line_no += 1
            rectype = line[:3]
            fields = layouts.get(rectype)
            if fields is None:
                unmapped[rectype] = unmapped.get(rectype, 0) + 1
                continue
            if rectype not in sheets:
                ws = out_wb.create_sheet(title=rectype)
                ws.append([name for name, _s, _l in fields])  # header = field names
                sheets[rectype] = ws
            sheets[rectype].append(parse_line(line, fields))
            counts[rectype] = counts.get(rectype, 0) + 1

    if not sheets:
        raise RuntimeError("No lines matched any record-type tab. Nothing to write.")

    out_wb.save(out_path)

    print(f"\nParsed {line_no} lines into {len(sheets)} sheets:")
    for rt in sorted(counts):
        print(f"  {rt}: {counts[rt]} rows, {len(layouts[rt])} fields")
    if unmapped:
        print("\nWARNING: record types with no matching tab (skipped):")
        for rt in sorted(unmapped):
            print(f"  {rt}: {unmapped[rt]} lines")
    print(f"\nSaved: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
