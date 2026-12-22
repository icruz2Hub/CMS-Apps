"""Drive the whole DocScanner document-entry flow against an already logged-in app.

Stages: media -> form -> load -> process -> confirm -> ok -> close

`media` lists the PDFs already sitting in the input folder — it never creates or renames
files.  `load` puts them all on the media grid in one Browse and then ticks the FIRST row
whose checkbox is enabled: a row the app has rejected refuses to tick, so selection moves
down to the next row.

Rows get refused for reasons the app owns, e.g.:
  * "Same media already exists"        — DocScanner dedupes media BY FILENAME
  * "No matching claim"                — name must be <NPI>-<Claim>-YYYY-MM-DD-HHmmss.pdf
                                         and the claim must be in the Claim(s) grid
  * "ADR letter has not been printed"  — case-state prerequisite, no file will fix it
See the skill's SKILL.md.
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import subprocess
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = r"C:\SMOKETEST-APP\CMSDOCSCANNER"
CLAIM_FILE = os.path.join(FOLDER, "CLAIMNUMBER.txt")

# name       script          what it does
STAGES = [
    ("media",   None,           "list the PDFs in the input folder"),
    ("form",    "ds_form.py",   "F2 radio, claim + Enter, Description, Doc Type #21"),
    ("load",    None,           "Acquire/Browse/Open every PDF, then tick the first row "
                                "whose checkbox is enabled"),
    ("process", "ds_process.py", "Process Selected (without preview)"),
    ("confirm", "ds_confirm.py", "Yes on the Save confirmation"),
    ("ok",      "ds_ok.py",     "OK on the save-result message box"),
    ("close",   "ds_close.py",  "close the Load From Media screen"),
]
NAMES = [n for n, _, _ in STAGES]

# <NPI>-<claim>-<YYYY-MM-DD>-<HHmmss>.pdf
PATTERN = re.compile(r"^(?P<npi>\d+)-(?P<claim>[A-Za-z0-9]+)-\d{4}-\d{2}-\d{2}-\d{6}$")

RC_REFUSED = 3          # ds_select's "no row on this screen can be selected"


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def claim_number() -> str:
    return open(CLAIM_FILE, encoding="utf-8-sig").read().strip()


def candidates() -> list[str]:
    """Every PDF in the input folder, oldest first — tried in that order."""
    pdfs = sorted(glob.glob(os.path.join(FOLDER, "*.pdf")), key=os.path.getmtime)
    if not pdfs:
        raise SystemExit(f"no PDF in {FOLDER} — drop this run's file in first")
    return pdfs


def advise(pdf: str, claim: str) -> None:
    """Name the problems the app is about to complain about, before it does."""
    m = PATTERN.match(os.path.splitext(os.path.basename(pdf))[0])
    if not m:
        log("  ! filename is not <NPI>-<ClaimNumber>-YYYY-MM-DD-HHmmss.pdf — "
            "the app will reject it")
    elif m.group("claim").upper() != claim.upper():
        log(f"  ! filename claim {m.group('claim')!r} != CLAIMNUMBER.txt {claim!r} — "
            "the app will report 'No matching claim'")


def stream(script: str, *args: str) -> int:
    """Run a stage, letting it print as it goes (the long-watching ones need this)."""
    return subprocess.call([sys.executable, script, *args], cwd=HERE)


def load_media(pdfs: list[str], claim: str) -> int:
    """Load every PDF onto the media grid, then tick the first row that will accept it.

    All the files go in on one Browse (quoted multi-select), so the grid ends up with a
    row per file; `ds_select.py` walks those rows and takes the first enabled checkbox.
    """
    for pdf in pdfs:
        advise(pdf, claim)
    # Start from an empty grid: a media screen left open by an earlier attempt still
    # holds its rows, and those stale rows shift the row numbering.
    stream("ds_close.py")
    rc = stream("ds_browse.py", *pdfs)
    if rc != 0:
        raise SystemExit(f"browse failed (exit {rc})")
    return stream("ds_select.py")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", choices=NAMES, default="media")
    ap.add_argument("--stop", choices=NAMES, default="close")
    ap.add_argument("--only", choices=NAMES)
    ap.add_argument("--pdf", help="try only this PDF instead of every one in the folder")
    args = ap.parse_args()

    wanted = [args.only] if args.only else NAMES[NAMES.index(args.start):
                                                 NAMES.index(args.stop) + 1]
    log(f"stages: {' -> '.join(wanted)}")

    claim = claim_number()
    pdfs = [os.path.abspath(args.pdf)] if args.pdf else None

    for name, script, what in STAGES:
        if name not in wanted:
            continue
        log("=" * 70)
        log(f"STAGE {name} — {what}")

        if name == "media":
            log(f"claim = {claim}")
            pdfs = pdfs or candidates()
            for p in pdfs:
                log(f"  candidate: {os.path.basename(p)}")
            continue

        if name == "load":
            pdfs = pdfs or candidates()
            rc = load_media(pdfs, claim)
            if rc != 0:
                log(f"! stage load failed (exit {rc}) — stopping")
                if rc == RC_REFUSED:
                    log("  no row on the media screen could be selected — that is the "
                        "app's decision, not a UI failure; see each row's Status above "
                        "(fresh filename / matching claim / case state)")
                log("  resume with:  py ds_run.py --start load")
                return rc
            log("stage load OK")
            continue

        rc = stream(script)
        if rc != 0:
            log(f"! stage {name} failed (exit {rc}) — stopping")
            log(f"  resume with:  py ds_run.py --start {name}")
            return rc
        log(f"stage {name} OK")

    log("=" * 70)
    log("all requested stages complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
