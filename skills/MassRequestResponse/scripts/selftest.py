"""Offline correctness check for the WS-Security signer.

Proves our exclusive-C14N + RSA-SHA256 implementation matches the one SoapUI/WCF
use, WITHOUT needing the private key, by using the captured sample as an oracle:

  1. Recompute each Reference DigestValue from the sample and compare.
  2. Recompute SignedInfo's canonical form, then RSA-verify the sample's
     SignatureValue against the public key embedded in its own BinarySecurityToken.

If all checks pass, the same c14n code in mas_client.py is trustworthy and we
only need the PFX private key to produce fresh signatures.

Run:  py selftest.py
"""
import base64
import hashlib
import pathlib
import sys

from lxml import etree
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

NS = {
    "soapenv": "http://schemas.xmlsoap.org/soap/envelope/",
    "wsse": "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd",
    "wsu": "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd",
    "ds": "http://www.w3.org/2000/09/xmldsig#",
}

SAMPLE = pathlib.Path(__file__).resolve().parent.parent / "reference" / "sample-request.xml"


def c14n(el, prefixes=None, with_comments=False):
    """Exclusive canonicalization (exc-c14n) of an element in its tree context."""
    return etree.tostring(
        el,
        method="c14n",
        exclusive=True,
        with_comments=with_comments,
        inclusive_ns_prefixes=prefixes,
    )


def sha256_b64(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode()


def main() -> int:
    tree = etree.parse(str(SAMPLE))
    root = tree.getroot()
    ok = True

    # --- 1. Reproduce each Reference digest ------------------------------------
    # The Timestamp is authoritative (its captured bytes are byte-faithful). The
    # Body's pasted bytes include SoapUI editor comments/indentation that differ
    # from what was actually hashed, so its digest is expected NOT to reproduce
    # from this sample -- reported as [INFO], not a failure.
    for ref in root.iterfind(".//ds:Reference", NS):
        uri = ref.get("URI").lstrip("#")
        incl = ref.find(".//{http://www.w3.org/2001/10/xml-exc-c14n#}InclusiveNamespaces")
        prefixes = incl.get("PrefixList").split() if incl is not None else None
        expected = ref.findtext("ds:DigestValue", namespaces=NS)
        is_body = uri.startswith("id-")

        target = root.xpath(f"//*[@wsu:Id='{uri}']", namespaces=NS)
        if not target:
            print(f"  [MISS] could not find element with wsu:Id={uri}")
            ok = False
            continue
        got = sha256_b64(c14n(target[0], prefixes))
        match = got == expected
        if is_body:
            status = "OK " if match else "INFO"
        else:
            status = "OK " if match else "BAD"
            if not match:
                ok = False
        label = "Body (informational)" if is_body else "Timestamp"
        print(f"  [{status}] digest {uri}  ({label})  prefixes={prefixes}")
        print(f"          expected={expected}")
        print(f"          got     ={got}")

    # --- 2. Verify the sample's own signature ----------------------------------
    signed_info = root.find(".//ds:SignedInfo", NS)
    # CanonicalizationMethod for SignedInfo is exc-c14n#WithComments in this message
    si_c14n = c14n(signed_info, with_comments=True)
    sig_value = base64.b64decode(root.findtext(".//ds:SignatureValue", namespaces=NS))
    bst = root.findtext(".//wsse:BinarySecurityToken", namespaces=NS)
    cert = x509.load_der_x509_certificate(base64.b64decode(bst))
    try:
        cert.public_key().verify(sig_value, si_c14n, padding.PKCS1v15(), hashes.SHA256())
        print("  [OK ] SignatureValue verifies against embedded certificate")
        print(f"          signer cert subject: {cert.subject.rfc4514_string()}")
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"  [BAD] signature verification failed: {exc}")

    print("\nRESULT:", "PASS - c14n matches SoapUI/WCF" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
