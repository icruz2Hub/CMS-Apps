"""CMSTDL — CMS Trailing-Duplicate Locator.

For a supplied subfolder under the RAC MAS CASE FILE UPLOAD share, find every
"R-5-A-C-..." run folder inside it. Each run folder holds exactly one CSV whose
column H ("File Name") lists the PDF files that should live in that same folder.

For each run folder this script:
  1. Reads column H of the CSV.
  2. Finds duplicate filenames and writes ALL their occurrences to a duplicates
     CSV (single column A + header), named after the run folder.
  3. Writes a "<original> - unique.csv" copy of the CSV with duplicate rows
     removed (one kept per filename).
  4. Compares the unique filename count against the actual PDF files in the run
     folder and, on any mismatch, writes "discrepancy - csv vs pdf.txt".

Outputs are written into each run folder itself (next to the source CSV), unless
an --output directory is given, in which case they go to <output>/<run-folder-name>/.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

DEFAULT_BASE = r"\\lm-cms\RAC\IRENECRUZ\CMS-TDL-2025-R1"

FILE_NAME_HEADER = "File Name"
COLUMN_H_INDEX = 7  # column H, zero-based

# Suffixes of CSVs this tool generates — excluded when locating the source
# manifest so re-runs stay idempotent (outputs may sit in the source folder).
OUTPUT_CSV_SUFFIXES = (" - duplicates.csv", " - unique.csv", " - summary.csv")

# R-5-A-C-<datefrom>-<dateto>-<item>-of-<totalitems>-<rundate>-<runtime>
RUN_FOLDER_RE = re.compile(
    r"^R-1-A-C-\d{8}-\d{8}-\d+-of-\d+-\d{8}-\d{6}$",
    re.IGNORECASE,
)


def has_csv(folder: Path) -> bool:
    return any(
        p.is_file() and p.suffix.lower() == ".csv" and not is_output_csv(p.name)
        for p in folder.iterdir()
    )


def resolve_target(base: Path, name: str) -> Path:
    """Locate the supplied folder: directly under base, else anywhere beneath it.

    On the real share the run folders sit one level deeper (e.g. base\\cms1\\R-5-A-C-...),
    so a direct base\\<name> lookup misses them. Fall back to a recursive search by
    exact folder name.
    """
    # Accept a nested relative path (e.g. "cms1\\R-5-A-C-...") and tolerate a
    # leading separator, which would otherwise re-anchor the join.
    rel = name.strip().lstrip("\\/")
    direct = base / rel
    if direct.is_dir():
        return direct
    leaf = Path(rel).name
    matches = [p for p in base.rglob(leaf) if p.is_dir()]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise FileNotFoundError(f"Folder '{name}' not found under {base}")
    raise ValueError(
        f"Folder name '{name}' is ambiguous under {base} ({len(matches)} matches):\n  "
        + "\n  ".join(str(m) for m in matches)
    )


def find_run_folders(target: Path) -> list[Path]:
    """Run folders to process.

    If the target has R-5-A-C-... subfolders that hold a CSV, process each of them.
    Otherwise, if the target itself holds a CSV, treat the target as the run folder.
    """
    children = sorted(
        p for p in target.iterdir()
        if p.is_dir() and RUN_FOLDER_RE.match(p.name) and has_csv(p)
    )
    if children:
        return children
    if has_csv(target):
        return [target]
    return []


def is_output_csv(name: str) -> bool:
    low = name.casefold()
    return any(low.endswith(sfx) for sfx in OUTPUT_CSV_SUFFIXES)


def find_single_csv(folder: Path) -> Path:
    csvs = sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() == ".csv" and not is_output_csv(p.name)
    )
    if not csvs:
        raise FileNotFoundError(f"No CSV file found in {folder}")
    if len(csvs) > 1:
        raise ValueError(
            f"Expected exactly 1 CSV in {folder}, found {len(csvs)}: "
            + ", ".join(c.name for c in csvs)
        )
    return csvs[0]


def read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    """Read a CSV as (header_row, data_rows). Tolerates a UTF-8 BOM."""
    with path.open("r", newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    if not rows:
        raise ValueError(f"CSV is empty: {path}")
    return rows[0], rows[1:]


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)


def locate_filename_column(header: list[str]) -> int:
    """Prefer the 'File Name' header; fall back to column H (index 7)."""
    for i, cell in enumerate(header):
        if cell.strip().casefold() == FILE_NAME_HEADER.casefold():
            return i
    if len(header) > COLUMN_H_INDEX:
        return COLUMN_H_INDEX
    raise ValueError(
        f"Could not find a '{FILE_NAME_HEADER}' column and CSV has fewer than "
        f"{COLUMN_H_INDEX + 1} columns (header: {header})"
    )


def cell(row: list[str], idx: int) -> str:
    return row[idx].strip() if idx < len(row) else ""


def process_run_folder(folder: Path, output_root: Path | None) -> dict:
    """Process one R-5-A-C run folder. Returns a summary dict.

    Outputs are written into the run folder itself (next to the source CSV) unless
    an ``output_root`` override is given, in which case they go to
    ``output_root/<folder-name>/``.
    """
    csv_path = find_single_csv(folder)
    header, data_rows = read_csv(csv_path)
    col = locate_filename_column(header)
    header_label = header[col].strip() if col < len(header) else FILE_NAME_HEADER

    out_dir = folder if output_root is None else output_root / folder.name
    out_dir.mkdir(parents=True, exist_ok=True)

    # Occurrence counts of non-empty filenames in column H.
    filenames = [cell(r, col) for r in data_rows]
    counts = Counter(fn for fn in filenames if fn)
    duplicated = {fn for fn, n in counts.items() if n > 1}

    # 1) Duplicates CSV — ALL occurrences of any duplicated filename, in order.
    # Named after the run folder, but never the source CSV's own name: when
    # outputs go into the source folder and the folder is named like the CSV,
    # a bare "<folder>.csv" would overwrite the manifest — disambiguate instead.
    dup_rows = [[fn] for fn in filenames if fn in duplicated]
    dup_path = out_dir / f"{folder.name}.csv"
    if dup_path.name.casefold() == csv_path.name.casefold() and out_dir == csv_path.parent:
        dup_path = out_dir / f"{folder.name} - duplicates.csv"
    write_csv(dup_path, [header_label], dup_rows)

    # 2) Unique CSV — full copy minus redundant rows (keep first per filename).
    seen: set[str] = set()
    unique_rows: list[list[str]] = []
    for row, fn in zip(data_rows, filenames):
        if fn and fn in seen:
            continue
        if fn:
            seen.add(fn)
        unique_rows.append(row)
    unique_path = out_dir / f"{csv_path.stem} - unique{csv_path.suffix}"
    write_csv(unique_path, header, unique_rows)

    # 3) Compare unique CSV filenames against actual PDF files in the folder.
    unique_names = [cell(r, col) for r in unique_rows if cell(r, col)]
    pdf_files = [p.name for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"]

    # Filesystem is case-insensitive on Windows — match case-insensitively.
    pdf_by_key = {p.casefold(): p for p in pdf_files}
    csv_by_key = {n.casefold(): n for n in unique_names}

    csv_not_in_folder = [csv_by_key[k] for k in csv_by_key if k not in pdf_by_key]
    folder_not_in_csv = [pdf_by_key[k] for k in pdf_by_key if k not in csv_by_key]

    total_pdf = len(pdf_files)
    total_csv = len(unique_names)
    discrepancy_path = None
    if total_csv != total_pdf or csv_not_in_folder or folder_not_in_csv:
        discrepancy_path = out_dir / "discrepancy - csv vs pdf.txt"
        lines = [
            f"Total PDF files from folder: {total_pdf}",
            f"Total PDF files from CSV: {total_csv}",
            "List of PDF from CSV not in folder:",
        ]
        lines += [f"- {n}" for n in sorted(csv_not_in_folder)] or ["- (none)"]
        lines += ["", "List of PDF from folder not in CSV:"]
        lines += [f"- {n}" for n in sorted(folder_not_in_csv)] or ["- (none)"]
        discrepancy_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "folder": folder.name,
        "csv": csv_path.name,
        "total_rows": len(data_rows),
        "duplicate_names": len(duplicated),
        "duplicate_rows": len(dup_rows),
        "unique_count": total_csv,
        "pdf_count": total_pdf,
        "duplicates_csv": dup_path,
        "unique_csv": unique_path,
        "discrepancy": discrepancy_path,
        "match": discrepancy_path is None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CMSTDL — CMS Trailing-Duplicate Locator")
    parser.add_argument(
        "--subfolder",
        required=True,
        help="Subfolder name under the base share containing the R-5-A-C-... run folders.",
    )
    parser.add_argument(
        "--base",
        default=DEFAULT_BASE,
        help=f"Base share path (default: {DEFAULT_BASE}).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional output directory. By default, outputs are written into each "
        "run folder next to its source CSV. If set, outputs go to "
        "<output>/<run-folder-name>/ instead.",
    )
    args = parser.parse_args(argv)

    try:
        subfolder = resolve_target(Path(args.base), args.subfolder)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    output_root = Path(args.output) if args.output else None
    run_folders = find_run_folders(subfolder)
    if not run_folders:
        print(
            f"ERROR: no run folder with a CSV found at or under {subfolder}",
            file=sys.stderr,
        )
        return 2

    print(f"Subfolder : {subfolder}")
    print(f"Output    : {output_root if output_root else '(source run folder)'}")
    print(f"Run folders found: {len(run_folders)}")
    print("-" * 60)

    had_error = False
    summary_rows: list[list[str]] = []
    for folder in run_folders:
        try:
            s = process_run_folder(folder, output_root)
        except Exception as exc:  # noqa: BLE001 - report per folder, keep going
            had_error = True
            print(f"[FAIL] {folder.name}: {exc}", file=sys.stderr)
            summary_rows.append(
                [folder.name, "", "", "", "", "", "", "FAIL", "", "", "", str(exc)]
            )
            continue

        status = "MATCH" if s["match"] else "DISCREPANCY"
        print(f"[{status}] {s['folder']}")
        print(f"    CSV rows            : {s['total_rows']}")
        print(f"    duplicated names    : {s['duplicate_names']} "
              f"({s['duplicate_rows']} rows written to duplicates CSV)")
        print(f"    unique CSV count    : {s['unique_count']}")
        print(f"    PDF files in folder : {s['pdf_count']}")
        print(f"    -> {s['duplicates_csv']}")
        print(f"    -> {s['unique_csv']}")
        if s["discrepancy"]:
            print(f"    -> {s['discrepancy']}")
        print()

        summary_rows.append([
            s["folder"],
            s["csv"],
            str(s["total_rows"]),
            str(s["duplicate_names"]),
            str(s["duplicate_rows"]),
            str(s["unique_count"]),
            str(s["pdf_count"]),
            status,
            str(s["duplicates_csv"]),
            str(s["unique_csv"]),
            str(s["discrepancy"]) if s["discrepancy"] else "",
            "",
        ])

    # Roll every processed run folder up into one summary CSV for the subfolder.
    summary_dir = output_root if output_root else subfolder
    summary_dir.mkdir(parents=True, exist_ok=True)
    summary_path = summary_dir / f"{subfolder.name} - summary.csv"
    summary_header = [
        "Run Folder", "Source CSV", "CSV Rows", "Duplicated Names",
        "Duplicate Rows Written", "Unique Count", "PDF Count", "Status",
        "Duplicates CSV", "Unique CSV", "Discrepancy File", "Error",
    ]
    write_csv(summary_path, summary_header, summary_rows)
    print("-" * 60)
    print(f"Summary written: {summary_path}")

    return 1 if had_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
