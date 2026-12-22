"""Copy R-1-A run folders from cms1 through cms20 into one archive folder."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

DEFAULT_SOURCE_ROOT = Path(r"\\lm-cms\RAC\IRENECRUZ\CMS-TDL-2025-R1")
DEFAULT_DESTINATION_ROOT = Path(r"\\lm-cms\RAC\CMS TDL R1 2025")


def copy_run_folders(source_root: Path, destination_root: Path, what_if: bool) -> int:
    if not source_root.is_dir():
        print(f"ERROR: Source root not found or unavailable: {source_root}", file=sys.stderr)
        return 1

    failures: list[str] = []
    matched_count = 0
    copied_count = 0

    for index in range(1, 21):
        cms_path = source_root / f"cms{index}"
        if not cms_path.is_dir():
            message = f"Source folder not found or unavailable: {cms_path}"
            failures.append(message)
            print(f"ERROR: {message}", file=sys.stderr)
            continue

        try:
            run_folders = sorted(
                folder
                for folder in cms_path.iterdir()
                if folder.is_dir() and folder.name.casefold().startswith("r-1-a")
            )
        except OSError as exc:
            message = f"Failed to inspect {cms_path}: {exc}"
            failures.append(message)
            print(f"ERROR: {message}", file=sys.stderr)
            continue

        if not run_folders:
            print(f"WARNING: No folders starting with 'R-1-A' found in {cms_path}")
            continue

        for source in run_folders:
            matched_count += 1
            destination = destination_root / source.name

            if what_if:
                print(f"Would copy {source} -> {destination}")
                continue

            try:
                destination_root.mkdir(parents=True, exist_ok=True)
                shutil.copytree(
                    source,
                    destination,
                    dirs_exist_ok=True,
                    copy_function=shutil.copy2,
                    symlinks=True,
                )
            except OSError as exc:
                message = f"Failed to copy {source}: {exc}"
                failures.append(message)
                print(f"ERROR: {message}", file=sys.stderr)
                continue

            copied_count += 1
            print(f"Copied {source} -> {destination}")

    print(f"Matching folders found: {matched_count}")
    print(f"Folders copied: {copied_count}")

    if failures:
        print(f"{len(failures)} error(s) occurred.", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Copy folders starting with R-1-A from cms1 through cms20."
    )
    parser.add_argument(
        "--source-root",
        type=Path,
        default=DEFAULT_SOURCE_ROOT,
        help=f"Source root (default: {DEFAULT_SOURCE_ROOT}).",
    )
    parser.add_argument(
        "--destination-root",
        type=Path,
        default=DEFAULT_DESTINATION_ROOT,
        help=f"Destination root (default: {DEFAULT_DESTINATION_ROOT}).",
    )
    parser.add_argument(
        "--what-if",
        action="store_true",
        help="List planned copies without copying files.",
    )
    args = parser.parse_args()
    return copy_run_folders(args.source_root, args.destination_root, args.what_if)


if __name__ == "__main__":
    raise SystemExit(main())
