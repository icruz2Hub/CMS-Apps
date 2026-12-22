---
name: MassRequestResponse
description: Use to submit a WS-Security signed RACCFMockRequest to the MAS Case Gen SOAP service (https://racmasqa.dcswins.com/MASCaseGenService.svc) with a given transactionId, appealNumber, claimNumber, and contractNumber, and read back the response. Triggers on "send a MAS request", "call MASCaseGenService", "submit a RACCF request", "RACCFMockRequest", "MassRequestResponse".
---

# MassRequestResponse — signed MAS Case Gen request

Send a `RACCFMockRequest` to the MAS Case Gen service and return the response. The
endpoint requires **both** TLS mutual authentication **and** a message-level
WS-Security signature (X.509 `BinarySecurityToken` + XML-DSig over the `Timestamp`
and `Body`), so a plain HTTP POST will not work — use the script below, which
rebuilds and re-signs the message for the exact field values each call.

## Prerequisites

- Python packages (install once): `py -m pip install lxml cryptography requests`
- The client keystore `racmasqa_clientauth_2025.pfx` and its password.
- Credentials file [.pfx.creds](../../../.pfx.creds) at the project root. Fill in
  `PFX_PASSWORD` (and adjust `PFX_PATH` / `ENDPOINT` if they ever change). It uses
  the same `KEY = VALUE` format as `.dsn.creds`. **Never commit the real password.**

## Run

From the skill's `scripts/` directory:

Only the claim and contract numbers are required. `transactionId` defaults to the
current timestamp `YYYYMMDDHHMMSS`, and `appealNumber` defaults to `QA-<transactionId>`:

```
py mas_client.py \
  --claim-number    21430300833504OHA \
  --contract-number 15201
```

Prints the identifiers used, then `HTTP <status>` followed by the pretty-printed
SOAP response body.

Useful flags:
- `--transaction-id 20260714001` — override the auto timestamp id.
- `--appeal-number QA-...` — override the auto `QA-<transactionId>` appeal number.
- `--dry-run` — build and print the signed envelope without sending (no network).
- `--save-request out.xml` — write the exact signed request that is/was sent.
- `--ttl 6000` — Timestamp validity window in seconds (default 300).
- `--creds <path>` — use a different credentials file.
- `--timeout 60` — HTTP timeout in seconds.


### To run this in claude terminal, use the following slash command:

```
/MassRequestResponse claimNumber=21430300833504OHA contractNumber=15201
```

(transactionId / appealNumber are generated automatically; pass them only to override.)

## How the signing works (so you can trust / debug it)

`scripts/mas_client.py`:
1. Loads the private key + certificate from the PFX.
2. Builds the SOAP envelope (BinarySecurityToken, Body with `wsu:Id`, Timestamp).
3. **Serializes and reparses** the envelope, then computes everything on the parsed
   tree — this is essential so our canonicalization matches what the server parses.
4. Digests the `Timestamp` and `Body` with exclusive C14N (`exc-c14n#`) using the
   `InclusiveNamespaces` prefix lists `wsse mas soapenv` and `mas` respectively;
   SHA-256; base64.
5. Canonicalizes `SignedInfo` with `exc-c14n#WithComments` and signs it with
   RSA-SHA256 (`xmldsig-more#rsa-sha256`), Direct Reference to the token.
6. POSTs with `Content-Type: text/xml; charset=utf-8`, `SOAPAction: "requestForRACCaseFile"`,
   presenting the PFX as the TLS client certificate.

## Verify the signer is correct

`scripts/selftest.py` is an offline oracle. It reproduces the digests and verifies
the signature of the captured request in `reference/sample-request.xml`:

```
py selftest.py
```

Expected: the **Timestamp digest reproduces exactly** and the **SignatureValue
verifies** against the certificate embedded in the sample — proving the exclusive
C14N and RSA-SHA256 code paths are byte-correct. (The sample's *Body* digest does
not reproduce, because the pasted sample body contains SoapUI editor comments and
indentation that are not byte-identical to what was actually hashed. This does not
affect generated requests, whose digests are computed over the exact bytes sent.)

## Notes

- TLS server-cert verification defaults to **off** (`VERIFY = false`) because the
  server uses an internal dcswins CA. Point `VERIFY` at a CA bundle to enable it.
- The private key is written to short-lived temp PEM files only for the duration of
  the request and deleted immediately after (requests needs files for client certs).
- This is healthcare-adjacent tooling: keep the keystore and password out of git.
