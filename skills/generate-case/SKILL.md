---
name: generate-case
description: Use when generating a RAC (Recovery Audit Contractor) audit case from claims/member/provider data — building a case packet, producing a finding with supporting evidence and rationale, or extending the case-generation pipeline. Triggers on "generate a case", "create a RAC case", "build the case packet", "case generation".
---

# Generate a RAC case

> DRAFT scaffold. Fill in the real steps once the generation pipeline exists.

Generate a structured audit case from input claim data, following the project's data models
and validation rules.

## Before you start

- Read [CLAUDE.md](../../../CLAUDE.md) for the domain glossary and repo layout.
- Confirm the input source and the expected output shape (schema/model). TODO: link the model.
- Use only synthetic / de-identified data — never real PHI.

## Steps

1. **Load and validate input.** Run the `validate-data` skill (or the project's validation
   layer) on the incoming claim(s). Reject malformed input loudly.
2. **Identify the finding.** Apply the audit rule(s) to determine the finding type
   (e.g. overpayment, coding error). TODO: document where rules live.
3. **Collect evidence.** Gather the supporting records that justify the finding.
4. **Assemble the case packet.** Populate the case model with finding + evidence + rationale.
5. **Validate output.** Re-run validation on the generated case before emitting it.
6. **Emit / persist** the case in the expected format. TODO: destination.

## Checklist

- [ ] Input validated
- [ ] Finding determined from a documented rule
- [ ] Evidence attached and traceable to the finding
- [ ] Rationale is human-readable
- [ ] Output validated against the case schema
- [ ] No real PHI in code, fixtures, or logs

## TODO

- Link the case data model and the rule definitions.
- Add a concrete end-to-end example (sample input → sample case).
