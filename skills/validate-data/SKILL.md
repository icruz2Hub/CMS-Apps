---
name: validate-data
description: Use when validating input or output data against schemas or business rules in RACCASEGEN — checking incoming claim/member/provider records before case generation, or verifying a generated case packet before it's emitted. Triggers on "validate the data", "check the schema", "is this claim valid", "validate the case".
---

# Validate data

> DRAFT scaffold. Fill in the real validation layer details once they exist.

Validate that data conforms to the project's schemas and business rules. Fail loudly with a
clear message; never let malformed data flow silently into case generation.

## What to validate

- **Input claims/records:** required fields present, correct types, values in valid ranges,
  referential integrity (e.g. member/provider IDs resolve). TODO: link the input schema.
- **Generated cases:** conform to the case model; finding, evidence, and rationale populated;
  evidence references are resolvable. TODO: link the case schema.

## How

1. Load the schema/model (TODO: `pydantic` models under `src/raccasegen/models/`?).
2. Parse the data through the model; collect *all* validation errors, don't stop at the first.
3. Apply business rules beyond structural validation (domain constraints).
4. Report: return a structured result (valid: bool, errors: list) — don't just print.

## Rules of thumb

- Distinguish *structural* validation (schema) from *business* validation (domain rules).
- Validation must be pure and unit-testable — no network/DB access buried inside it.
- Never log full records containing PHI; redact identifiers in error messages.

## TODO

- Point to the actual schemas/models.
- List the concrete business rules.
