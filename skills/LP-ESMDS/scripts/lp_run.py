"""Drive the full LP eMDR post-pay run: DB setup -> CMSLetterPrintingOS -> esMD check.

Each stage is a standalone script (they can still be run one at a time for debugging);
this just sequences them and stops at the first failure.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))

# name       script            what it does
STAGES = [
    ("db",      "lp_esmds.py",    "emdrflag/account update + transactionhist 006 insert"),
    ("login",   "lp_login.py",    "launch CMSLetterPrintingOS, Continue, creds, QA, Login"),
    ("region",  "lp_region.py",   "Change Region -> RAC CONTRACT 2017 - REGION 1 -> Ok"),
    ("letters", "lp_letters.py",  "Letters -> Review Results Letter - OP/UP (RRLF) -> Continue"),
    ("process", "lp_process.py",  "Process Letters, watch counters/status"),
    ("capture", "lp_capture.py",  "capture Status, write LP-ESMD-RESULT-*.txt, Close"),
    ("esmd",    "esmd_result.py", "newest esMD RRL JSON letterId vs max(letterrequestid)"),
]
NAMES = [n for n, _, _ in STAGES]


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def running_pids():
    import psutil
    return [p.pid for p in psutil.process_iter(["name"])
            if "cmsletterprinting" in (p.info["name"] or "").lower()]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", choices=NAMES, default="db", help="first stage to run")
    ap.add_argument("--stop", choices=NAMES, default="esmd", help="last stage to run")
    ap.add_argument("--only", choices=NAMES, help="run just this stage")
    ap.add_argument("--skip", action="append", default=[], choices=NAMES,
                    help="skip a stage (repeatable)")
    ap.add_argument("--dry-run", action="store_true",
                    help="dry-run the db stage; GUI stages are NOT run")
    ap.add_argument("--kill-existing", action="store_true",
                    help="kill a running CMSLetterPrintingOS before the login stage")
    args = ap.parse_args()

    if args.only:
        wanted = [args.only]
    else:
        wanted = NAMES[NAMES.index(args.start):NAMES.index(args.stop) + 1]
    wanted = [n for n in wanted if n not in args.skip]

    if args.dry_run:
        if "db" not in wanted:
            sys.exit("--dry-run only applies to the db stage, which is not selected")
        wanted = ["db"]
        log("DRY RUN — db stage only, nothing written and no GUI launched")

    log(f"stages: {' -> '.join(wanted)}")

    # A second instance would fight the first for the same windows.
    if "login" in wanted:
        pids = running_pids()
        if pids:
            if not args.kill_existing:
                sys.exit(f"CMSLetterPrintingOS already running (pid {pids}) — close it, "
                         f"pass --kill-existing, or resume with --start region")
            import psutil
            for pid in pids:
                log(f"killing existing CMSLetterPrintingOS pid={pid}")
                try:
                    psutil.Process(pid).kill()
                except psutil.Error as e:
                    log(f"! could not kill {pid}: {e}")
            time.sleep(1.5)

    for name, script, what in STAGES:
        if name not in wanted:
            continue
        cmd = [sys.executable, script]
        if name == "db" and args.dry_run:
            cmd.append("--dry-run")
        log("=" * 70)
        log(f"STAGE {name} — {what}")
        log("=" * 70)
        rc = subprocess.call(cmd, cwd=HERE)
        if rc != 0:
            log(f"! stage {name} failed (exit {rc}) — stopping")
            log(f"  resume with:  py lp_run.py --start {name}")
            return rc
        log(f"stage {name} OK")

    log("=" * 70)
    log("all requested stages complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
