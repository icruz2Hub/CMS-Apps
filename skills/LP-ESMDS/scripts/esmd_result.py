"""Compare letterId in the newest esMD RRL pickup-response JSON against
max(letterrequestid) in providerletterclms, and write a timestamped result file."""
from __future__ import annotations

import glob
import json
import os
from datetime import datetime

SHARE = r"\\Lv-qamediafs01\esmd\esMDPickupResponseDocs\RRL\ES0019"
OUT_DIR = r"C:\SMOKETEST-APP\CMSLPESMD"
OUT_STEM = "ESMD-RESULT-RESULT"
DEBTORID = 5673445
SQL = "select max(letterrequestid) from providerletterclms where debtorid = ?"
MATCH_TEXT = "ESMD Successfully PickUp the RRL package"
NOMATCH_TEXT = "ESMD Unsuccessfully PickUp the RRL package"
from lphelp import find_creds

CREDS = find_creds()


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


# --- newest JSON on the share ----------------------------------------------
files = glob.glob(os.path.join(SHARE, "*.json"))
if not files:
    raise SystemExit(f"no JSON files under {SHARE}")
latest = max(files, key=os.path.getmtime)
mtime = datetime.fromtimestamp(os.path.getmtime(latest))
log(f"Latest JSON: {os.path.basename(latest)}  ({mtime:%Y-%m-%d %H:%M:%S})")

with open(latest, encoding="utf-8-sig") as fh:
    doc = json.load(fh)

# The field is spelled "letterId" in the file; accept near-variants defensively.
key = next((k for k in doc
            if k.lower().replace("_", "") in ("letterid", "letteid")), None)
if key is None:
    raise SystemExit(f"no letterId-like field in {latest}; keys={list(doc)}")
json_val = str(doc[key]).strip()
log(f"JSON {key} = {json_val!r}")
log(f"JSON status = {doc.get('status')!r} / {doc.get('statusDescription')!r}")

# --- DB value ---------------------------------------------------------------
import pyodbc

creds = {}
for line in open(CREDS, encoding="utf-8"):
    if "=" in line:
        k, v = line.split("=", 1)
        creds[k.strip().upper()] = v.strip()
cn = pyodbc.connect(f"DSN=qca_ssl;UID={creds['UID']};PWD={creds['PWD']}", timeout=30)
try:
    cur = cn.cursor()
    cur.execute(SQL, DEBTORID)
    row = cur.fetchone()
    db_raw = row[0] if row else None
finally:
    cn.close()
db_val = "" if db_raw is None else str(db_raw).strip()
log(f"DB max(letterrequestid) = {db_raw!r}")

# --- compare ----------------------------------------------------------------
# The JSON zero-pads the id to 10 chars ("0003542994") while the DB holds an int
# (3542994), so compare numerically; fall back to a string compare if either side
# isn't purely numeric.
def as_int(s):
    try:
        return int(str(s).strip())
    except (TypeError, ValueError):
        return None


ji, di = as_int(json_val), as_int(db_val)
if ji is not None and di is not None:
    matched = ji == di
    how = f"numeric ({ji} == {di})" if matched else f"numeric ({ji} != {di})"
else:
    matched = json_val == db_val
    how = "string"
verdict = MATCH_TEXT if matched else NOMATCH_TEXT
log(f"Comparison: {how} -> {'MATCH' if matched else 'NO MATCH'}")
log(f"Verdict: {verdict}")

# --- write the file ---------------------------------------------------------
now = datetime.now()
os.makedirs(OUT_DIR, exist_ok=True)
out_path = os.path.join(OUT_DIR, f"{OUT_STEM}-{now:%Y%m%d-%H%M%S}.txt")
lines = [
    f"letterId : {json_val}",
    "",
    f"Source JSON      : {os.path.basename(latest)}",
    f"JSON folder      : {SHARE}",
    f"JSON modified    : {mtime:%Y-%m-%d %H:%M:%S}",
    f"JSON status      : {doc.get('status', '')} - {doc.get('statusDescription', '')}",
    f"esmdtransactionid: {doc.get('esmdtransactionid', '')}",
    f"routingId        : {doc.get('routingId', '')}",
    "",
    f"DB query         : select max(letterrequestid) from providerletterclms "
    f"where debtorid = {DEBTORID}",
    f"DB value         : {db_val}",
    "",
    f"Compared as      : {how}",
    f"Result           : {'MATCH' if matched else 'NO MATCH'}",
    f"Captured         : {now:%Y-%m-%d %H:%M:%S}",
    "",
    verdict,
]
with open(out_path, "w", encoding="utf-8") as fh:
    fh.write("\n".join(lines) + "\n")
log(f"Wrote {out_path}")
