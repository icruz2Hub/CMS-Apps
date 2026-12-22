r"""LP-ESMDS — set up a provider for eMDR/esMD on qca_ssl and log the request txn.

Runs, in order, inside ONE transaction (all-or-nothing):
  1. update masterprovider  set emdrflag = 'E'        (by prvdrnpi + prvdrlegacyid)
  2. update account         set prvdrnpi / prvdrlegacyid / billprvdrnpi / billprvdrlegacyid
                                                      (by debtorid)
  3. select max(txnserialnum) from transactionhist
  4. insert into transactionhist with txnserialnum = max + 1

Credentials come from .dsn.creds (UID / PWD); the DSN is QCA_SSL (ODBC, Windows).

Nothing is committed unless every statement succeeds — any failure rolls the whole
thing back. Use --dry-run first to see what would change without writing.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

DEFAULT_DSN = "qca_ssl"

# --- the values this skill was written for (all overridable on the command line) ---
DEFAULT_NPI = "1003996000"
DEFAULT_LEGACYID = "017031"
DEFAULT_DEBTORID = 5673445
DEFAULT_EMDRFLAG = "E"

# transactionhist row: everything except txnserialnum / debtorid / accountid / agentid
# is fixed per the spec. posteddatetime uses the Informix `today` keyword, so it stays
# inline in the SQL rather than being bound as a parameter.
TXN_ACCOUNTID = 1
TXN_AGENTID = 18426
TXN_FIXED = {
    "stepactivity": "L",
    "stepeffect": "Rq",
    "functionid": "R",
    "stepevent": "006",
    "stepsource": "XX",
    "steptargetparty": "D",
    "targetpriority": "01",
    "destparty": "D",
    "destpartypriority": "01",
    "desttype": "X",
    "destpriority": "99",
    "systemtype": "PL",
    "details": "|0",
    "remarks": " ",
}

TXN_COLUMNS = [
    "txnserialnum", "debtorid", "accountid", "stepactivity", "stepeffect", "functionid",
    "stepevent", "stepsource", "steptargetparty", "targetpriority", "destparty",
    "destpartypriority", "desttype", "destpriority", "posteddatetime", "systemtype",
    "agentid", "details", "remarks",
]

INSERT_SQL = (
    "insert into transactionhist (" + ", ".join(TXN_COLUMNS) + ") "
    "values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,today,?,?,?,?)"
)


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Credentials
# ---------------------------------------------------------------------------
def find_creds() -> str:
    """Walk up from the script dir and CWD looking for .dsn.creds."""
    for seed in (os.path.dirname(os.path.abspath(__file__)), os.getcwd()):
        d = seed
        while True:
            cand = os.path.join(d, ".dsn.creds")
            if os.path.isfile(cand):
                return cand
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent
    raise FileNotFoundError(".dsn.creds not found (walked up from script dir and CWD)")


def read_creds(path: str) -> dict:
    creds = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if "=" in line:
                k, v = line.split("=", 1)
                creds[k.strip().upper()] = v.strip()
    if "UID" not in creds or "PWD" not in creds:
        raise ValueError(f"{path} must define UID and PWD")
    return creds


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------
def show_before(cur, npi: str, legacyid: str, debtorid: int) -> None:
    """Report current values so the change is auditable."""
    try:
        cur.execute("select prvdrnpi, prvdrlegacyid, emdrflag from masterprovider "
                    "where prvdrnpi = ? and prvdrlegacyid = ?", npi, legacyid)
        rows = cur.fetchall()
        if rows:
            for r in rows:
                log(f"    masterprovider before: npi={r[0]} legacyid={r[1]} emdrflag={r[2]!r}")
        else:
            log(f"    ! masterprovider: NO row matches npi={npi} legacyid={legacyid}")
    except Exception as e:  # noqa: BLE001
        log(f"    ! masterprovider read failed: {str(e)[:160]}")

    try:
        cur.execute("select debtorid, prvdrnpi, prvdrlegacyid, billprvdrnpi, billprvdrlegacyid "
                    "from account where debtorid = ?", debtorid)
        rows = cur.fetchall()
        if rows:
            for r in rows:
                log(f"    account before: debtorid={r[0]} prvdrnpi={r[1]} prvdrlegacyid={r[2]!r} "
                    f"billprvdrnpi={r[3]} billprvdrlegacyid={r[4]!r}")
        else:
            log(f"    ! account: NO row with debtorid={debtorid}")
    except Exception as e:  # noqa: BLE001
        log(f"    ! account read failed: {str(e)[:160]}")


def next_serial(cur) -> int:
    cur.execute("select max(txnserialnum) from transactionhist")
    row = cur.fetchone()
    current = row[0] if row and row[0] is not None else None
    if current is None:
        log("    max(txnserialnum) is NULL (empty table) — starting at 1")
        return 1
    nxt = int(current) + 1
    log(f"    max(txnserialnum) = {current}  ->  next = {nxt}")
    return nxt


def run(dsn: str, creds: dict, npi: str, legacyid: str, debtorid: int,
        emdrflag: str, accountid: int, agentid: int, dry_run: bool,
        role: str | None) -> int:
    import pyodbc

    log(f"Connecting to DSN={dsn} as {creds['UID']}"
        f"{'  [DRY RUN — no writes]' if dry_run else ''}")
    cn = pyodbc.connect(f"DSN={dsn};UID={creds['UID']};PWD={creds['PWD']}", timeout=30)
    try:
        # `set role` cannot run inside an open transaction on Informix, so do it first
        # under autocommit, then switch to transactional mode for the writes.
        if role:
            cn.autocommit = True
            cn.cursor().execute(f"set role {role}")
            log(f"set role {role} — OK")
        cn.autocommit = False

        cur = cn.cursor()
        log("Current values:")
        show_before(cur, npi, legacyid, debtorid)

        # --- 1) masterprovider -------------------------------------------------
        sql1 = ("update masterprovider set emdrflag = ? "
                "where prvdrnpi = ? and prvdrlegacyid = ?")
        if dry_run:
            cur.execute("select count(*) from masterprovider "
                        "where prvdrnpi = ? and prvdrlegacyid = ?", npi, legacyid)
            log(f"[dry-run] masterprovider: {cur.fetchone()[0]} row(s) would be set "
                f"emdrflag={emdrflag!r}")
        else:
            cur.execute(sql1, emdrflag, npi, legacyid)
            log(f"masterprovider: {cur.rowcount} row(s) updated (emdrflag={emdrflag!r})")
            if cur.rowcount == 0:
                raise RuntimeError(
                    f"masterprovider update matched 0 rows for npi={npi} "
                    f"legacyid={legacyid} — rolling back")

        # --- 2) account --------------------------------------------------------
        sql2 = ("update account set prvdrnpi = ?, prvdrlegacyid = ?, "
                "billprvdrnpi = ?, billprvdrlegacyid = ? where debtorid = ?")
        if dry_run:
            cur.execute("select count(*) from account where debtorid = ?", debtorid)
            log(f"[dry-run] account: {cur.fetchone()[0]} row(s) would be updated "
                f"(prvdrnpi={npi}, prvdrlegacyid={legacyid!r} + bill* the same)")
        else:
            cur.execute(sql2, int(npi), legacyid, int(npi), legacyid, debtorid)
            log(f"account: {cur.rowcount} row(s) updated for debtorid={debtorid}")
            if cur.rowcount == 0:
                raise RuntimeError(
                    f"account update matched 0 rows for debtorid={debtorid} — rolling back")

        # --- 3/4) transactionhist ---------------------------------------------
        serial = next_serial(cur)
        cur.execute("select count(*) from transactionhist where txnserialnum = ?", serial)
        if cur.fetchone()[0]:
            raise RuntimeError(f"txnserialnum {serial} already exists — refusing to insert")

        params = [
            serial, debtorid, accountid,
            TXN_FIXED["stepactivity"], TXN_FIXED["stepeffect"], TXN_FIXED["functionid"],
            TXN_FIXED["stepevent"], TXN_FIXED["stepsource"], TXN_FIXED["steptargetparty"],
            TXN_FIXED["targetpriority"], TXN_FIXED["destparty"],
            TXN_FIXED["destpartypriority"], TXN_FIXED["desttype"], TXN_FIXED["destpriority"],
            TXN_FIXED["systemtype"], agentid, TXN_FIXED["details"], TXN_FIXED["remarks"],
        ]
        if dry_run:
            log(f"[dry-run] would insert transactionhist txnserialnum={serial}, "
                f"debtorid={debtorid}, accountid={accountid}, agentid={agentid}, "
                f"posteddatetime=today")
            log(f"[dry-run] SQL: {INSERT_SQL}")
            cn.rollback()
            log("Dry run complete — nothing written.")
            return 0

        cur.execute(INSERT_SQL, *params)
        log(f"transactionhist: {cur.rowcount} row inserted (txnserialnum={serial})")

        cn.commit()
        log("COMMITTED.")

        # --- verify ------------------------------------------------------------
        log("After commit:")
        show_before(cur, npi, legacyid, debtorid)
        cur.execute("select txnserialnum, debtorid, stepevent, posteddatetime, agentid "
                    "from transactionhist where txnserialnum = ?", serial)
        row = cur.fetchone()
        if row:
            log(f"    transactionhist row: txnserialnum={row[0]} debtorid={row[1]} "
                f"stepevent={row[2]!r} posteddatetime={row[3]} agentid={row[4]}")
        else:
            log(f"    ! could not read back txnserialnum={serial}")
        return 0

    except Exception as e:  # noqa: BLE001
        try:
            cn.rollback()
            log("ROLLED BACK — no changes were saved.")
        except Exception:
            pass
        log(f"! FAILED: {type(e).__name__}: {str(e)[:400]}")
        return 1
    finally:
        cn.close()


def main() -> int:
    ap = argparse.ArgumentParser(
        description="LP-ESMDS — set emdrflag / account provider ids and log a "
                    "transactionhist request row on qca_ssl.")
    ap.add_argument("--dsn", default=DEFAULT_DSN)
    ap.add_argument("--npi", default=DEFAULT_NPI)
    ap.add_argument("--legacyid", default=DEFAULT_LEGACYID)
    ap.add_argument("--debtorid", type=int, default=DEFAULT_DEBTORID)
    ap.add_argument("--emdrflag", default=DEFAULT_EMDRFLAG)
    ap.add_argument("--accountid", type=int, default=TXN_ACCOUNTID)
    ap.add_argument("--agentid", type=int, default=TXN_AGENTID)
    ap.add_argument("--role", help="Run 'set role <ROLE>' before the writes, if needed")
    ap.add_argument("--dry-run", action="store_true",
                    help="Report what would change; write nothing")
    ap.add_argument("--creds", help="Path to .dsn.creds (default: search upward)")
    args = ap.parse_args()

    creds = read_creds(args.creds or find_creds())
    log(f"npi={args.npi}  legacyid={args.legacyid}  debtorid={args.debtorid}  "
        f"emdrflag={args.emdrflag!r}  accountid={args.accountid}  agentid={args.agentid}")
    return run(args.dsn, creds, args.npi, args.legacyid, args.debtorid, args.emdrflag,
               args.accountid, args.agentid, args.dry_run, args.role)


if __name__ == "__main__":
    sys.exit(main())
