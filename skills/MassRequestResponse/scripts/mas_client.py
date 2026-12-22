"""Build, WS-Security sign, and send a RACCFMockRequest to the MAS Case Gen service.

The MASCaseGenService endpoint enforces BOTH:
  * TLS mutual authentication (it resets the connection with no client cert), and
  * a message-level WS-Security signature (X.509 BinarySecurityToken + XML-DSig
    over the wsu:Timestamp and the soapenv:Body).

Both use the same client keystore (racmasqa_client). This script reproduces the
exact signature SoapUI/WSS4J produced -- verified byte-for-byte by selftest.py:
exclusive C14N (exc-c14n), RSA-SHA256 signature, SHA-256 digests, SignedInfo
canonicalized with exc-c14n#WithComments, Direct Reference to the token.

Usage:
    py mas_client.py --transaction-id 20260714001 \
                     --appeal-number QA-20260714001 \
                     --claim-number 21430300833504OHA \
                     --contract-number 15201

    py mas_client.py ... --dry-run      # print the signed envelope, do not send
    py mas_client.py ... --save-request out.xml
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import os
import pathlib
import sys
import tempfile
import uuid

from lxml import etree
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import pkcs12

# --- Namespaces -------------------------------------------------------------
SOAPENV = "http://schemas.xmlsoap.org/soap/envelope/"
MAS = "http://mas.schema.services.cms.cgi.com/"
WSSE = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
WSU = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
DS = "http://www.w3.org/2000/09/xmldsig#"
EXC = "http://www.w3.org/2001/10/xml-exc-c14n#"

ENC_B64 = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary"
VT_X509 = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-x509-token-profile-1.0#X509v3"
ALG_C14N = EXC
ALG_C14N_WC = EXC + "WithComments"
ALG_RSA_SHA256 = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
ALG_SHA256 = "http://www.w3.org/2001/04/xmlenc#sha256"

SOAP_ACTION = "requestForRACCaseFile"
DEFAULT_CREDS = pathlib.Path(__file__).resolve().parents[4] / ".pfx.creds"


def _q(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


def wsu_id() -> str:
    return uuid.uuid4().hex.upper()


# --- Credentials ------------------------------------------------------------
def read_creds(path: pathlib.Path) -> dict:
    if not path.exists():
        sys.exit(f"ERROR: credentials file not found: {path}")
    creds: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        creds[key.strip()] = val.strip()
    if not creds.get("PFX_PASSWORD"):
        sys.exit(f"ERROR: PFX_PASSWORD is blank in {path}. Add the keystore password.")
    return creds


def load_keystore(pfx_path: str, password: str):
    data = pathlib.Path(pfx_path).read_bytes()
    key, cert, extra = pkcs12.load_key_and_certificates(data, password.encode())
    if key is None or cert is None:
        sys.exit("ERROR: PFX did not contain both a private key and a certificate.")
    return key, cert, (extra or [])


# --- Canonicalization / digest ----------------------------------------------
def c14n(el, prefixes=None, with_comments=False) -> bytes:
    return etree.tostring(
        el,
        method="c14n",
        exclusive=True,
        with_comments=with_comments,
        inclusive_ns_prefixes=prefixes,
    )


def sha256_b64(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode()


# --- Envelope construction + signing ----------------------------------------
def build_signed_envelope(fields: dict, key, cert, ttl: int) -> bytes:
    x509_id = f"X509-{wsu_id()}"
    sig_id = f"SIG-{wsu_id()}"
    ts_id = f"TS-{wsu_id()}"
    body_id = f"id-{wsu_id()}"
    ki_id = f"KI-{wsu_id()}"
    str_id = f"STR-{wsu_id()}"

    env = etree.Element(_q(SOAPENV, "Envelope"), nsmap={"soapenv": SOAPENV, "mas": MAS})
    header = etree.SubElement(env, _q(SOAPENV, "Header"))
    sec = etree.SubElement(header, _q(WSSE, "Security"), nsmap={"wsse": WSSE, "wsu": WSU})
    sec.set(_q(SOAPENV, "mustUnderstand"), "1")

    # BinarySecurityToken (the signing certificate, DER, base64)
    bst = etree.SubElement(sec, _q(WSSE, "BinarySecurityToken"))
    bst.set("EncodingType", ENC_B64)
    bst.set("ValueType", VT_X509)
    bst.set(_q(WSU, "Id"), x509_id)
    bst.text = base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode()

    # Body (built compact -- no comments / inter-element whitespace -- so its
    # canonical form is unambiguous and matches what we hash).
    body = etree.SubElement(env, _q(SOAPENV, "Body"), nsmap={"wsu": WSU})
    body.set(_q(WSU, "Id"), body_id)
    req = etree.SubElement(body, _q(MAS, "RACCFMockRequest"))
    for tag in ("transactionId", "appealNumber", "claimNumber", "contractNumber"):
        child = etree.SubElement(req, _q(MAS, tag))
        child.text = fields[tag]

    # Timestamp
    now = dt.datetime.now(dt.timezone.utc)
    ts = etree.SubElement(sec, _q(WSU, "Timestamp"))
    ts.set(_q(WSU, "Id"), ts_id)
    fmt = "%Y-%m-%dT%H:%M:%S.%f"
    etree.SubElement(ts, _q(WSU, "Created")).text = now.strftime(fmt)[:-3] + "Z"
    etree.SubElement(ts, _q(WSU, "Expires")).text = (
        (now + dt.timedelta(seconds=ttl)).strftime(fmt)[:-3] + "Z"
    )

    # Signature element (inserted between BST and Timestamp, mirroring SoapUI).
    # DigestValue / SignatureValue are left empty here and filled in below.
    sig = etree.Element(_q(DS, "Signature"), nsmap={"ds": DS})
    sig.set("Id", sig_id)
    sec.insert(list(sec).index(ts), sig)
    signed_info = etree.SubElement(sig, _q(DS, "SignedInfo"))
    etree.SubElement(signed_info, _q(DS, "CanonicalizationMethod")).set("Algorithm", ALG_C14N_WC)
    etree.SubElement(signed_info, _q(DS, "SignatureMethod")).set("Algorithm", ALG_RSA_SHA256)

    # References. ref_prefixes[wsu:Id] -> PrefixList used to c14n that part.
    ref_prefixes = {ts_id: ["wsse", "mas", "soapenv"], body_id: ["mas"]}
    for ref_id, prefixes in ref_prefixes.items():
        ref = etree.SubElement(signed_info, _q(DS, "Reference"))
        ref.set("URI", "#" + ref_id)
        transform = etree.SubElement(etree.SubElement(ref, _q(DS, "Transforms")), _q(DS, "Transform"))
        transform.set("Algorithm", ALG_C14N)
        incl = etree.SubElement(transform, _q(EXC, "InclusiveNamespaces"), nsmap={None: EXC})
        incl.set("PrefixList", " ".join(prefixes))
        etree.SubElement(ref, _q(DS, "DigestMethod")).set("Algorithm", ALG_SHA256)
        etree.SubElement(ref, _q(DS, "DigestValue"))  # filled after reparse

    etree.SubElement(sig, _q(DS, "SignatureValue"))  # filled after reparse
    ki = etree.SubElement(sig, _q(DS, "KeyInfo"))
    ki.set("Id", ki_id)
    str_el = etree.SubElement(ki, _q(WSSE, "SecurityTokenReference"))
    str_el.set(_q(WSU, "Id"), str_id)
    ref_el = etree.SubElement(str_el, _q(WSSE, "Reference"))
    ref_el.set("URI", "#" + x509_id)
    ref_el.set("ValueType", VT_X509)

    # Serialize + reparse so that all subsequent canonicalization runs against a
    # parsed tree -- identical to what the server parses. Computing digests on a
    # programmatically-built tree yields different inherited-namespace output and
    # would make the server's recomputed digests disagree with ours.
    env = etree.fromstring(etree.tostring(env))
    ns = {"ds": DS, "wsse": WSSE, "wsu": WSU}

    def by_id(wid):
        return env.xpath("//*[@wsu:Id=$i]", namespaces=ns, i=wid)[0]

    for ref in env.iterfind(".//ds:Reference", ns):
        rid = ref.get("URI").lstrip("#")
        digest = sha256_b64(c14n(by_id(rid), ref_prefixes[rid]))
        ref.find("ds:DigestValue", ns).text = digest

    signed_info = env.find(".//ds:SignedInfo", ns)
    signature = key.sign(c14n(signed_info, with_comments=True), padding.PKCS1v15(), hashes.SHA256())
    env.find(".//ds:SignatureValue", ns).text = base64.b64encode(signature).decode()

    return etree.tostring(env, xml_declaration=True, encoding="UTF-8")


# --- Transport --------------------------------------------------------------
def send(envelope: bytes, endpoint: str, key, cert, extra, verify, timeout: int):
    import requests
    import urllib3

    verify_arg: object
    if isinstance(verify, str) and verify.lower() not in ("false", "0", "no", ""):
        verify_arg = verify  # path to a CA bundle
    else:
        verify_arg = False
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    # requests needs the client cert + key as PEM files for TLS mutual auth.
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    for ca in extra:  # include the chain so the server can build the path
        cert_pem += ca.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    )
    cf = tempfile.NamedTemporaryFile("wb", suffix=".pem", delete=False)
    kf = tempfile.NamedTemporaryFile("wb", suffix=".pem", delete=False)
    try:
        cf.write(cert_pem); cf.close()
        kf.write(key_pem); kf.close()
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": f'"{SOAP_ACTION}"',
        }
        return requests.post(
            endpoint, data=envelope, headers=headers,
            cert=(cf.name, kf.name), verify=verify_arg, timeout=timeout,
        )
    finally:
        for f in (cf.name, kf.name):
            try:
                os.unlink(f)
            except OSError:
                pass


def pretty(xml_bytes: bytes) -> str:
    try:
        return etree.tostring(etree.fromstring(xml_bytes), pretty_print=True).decode()
    except Exception:  # noqa: BLE001
        return xml_bytes.decode(errors="replace")


def main() -> int:
    ap = argparse.ArgumentParser(description="Send a WS-Security signed RACCFMockRequest.")
    ap.add_argument("--transaction-id", default=None,
                    help="Defaults to the current timestamp YYYYMMDDHHMMSS.")
    ap.add_argument("--appeal-number", default=None,
                    help="Defaults to 'QA-<transaction-id>'.")
    ap.add_argument("--claim-number", required=True)
    ap.add_argument("--contract-number", required=True)
    ap.add_argument("--creds", type=pathlib.Path, default=DEFAULT_CREDS)
    ap.add_argument("--ttl", type=int, default=None, help="Timestamp validity seconds")
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("--dry-run", action="store_true", help="Print signed envelope, do not send")
    ap.add_argument("--save-request", type=pathlib.Path, help="Write the signed request here")
    args = ap.parse_args()

    creds = read_creds(args.creds)
    key, cert, extra = load_keystore(creds["PFX_PATH"], creds["PFX_PASSWORD"])
    ttl = args.ttl if args.ttl is not None else int(creds.get("TIMESTAMP_TTL", "300"))

    # transactionId defaults to a YYYYMMDDHHMMSS timestamp; appealNumber defaults
    # to that same string prefixed with "QA-". Both can be overridden explicitly.
    stamp = dt.datetime.now().strftime("%Y%m%d%H%M%S")
    transaction_id = args.transaction_id or stamp
    appeal_number = args.appeal_number or f"QA-{transaction_id}"
    fields = {
        "transactionId": transaction_id,
        "appealNumber": appeal_number,
        "claimNumber": args.claim_number,
        "contractNumber": args.contract_number,
    }
    print(f"transactionId={transaction_id}  appealNumber={appeal_number}")
    envelope = build_signed_envelope(fields, key, cert, ttl)

    if args.save_request:
        args.save_request.write_bytes(envelope)
        print(f"Signed request written to {args.save_request}")

    if args.dry_run:
        print(pretty(envelope))
        return 0

    resp = send(envelope, creds["ENDPOINT"], key, cert, extra, creds.get("VERIFY", "false"), args.timeout)
    print(f"HTTP {resp.status_code} {resp.reason}")
    print("-" * 60)
    print(pretty(resp.content))
    return 0 if resp.ok else 2


if __name__ == "__main__":
    sys.exit(main())
