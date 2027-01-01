---
type: case
protocol: v0.14.0
id: case:review-case-001
process_revision: git-tree:0000000000000000000000000000000000000000
# predecessor: cases/review-case-old/CONTEXT.md
attempts:
  - step_ref: step:check
    number: 1
    status: completed
    status_since: "2026-01-05T08:30:00+01:00"
    read:
      - input: material/request.md
        path: records/review-case-001/request.md
        revision: git-commit:0000000000000000000000000000000000000000
        sha256: sha256:0000000000000000000000000000000000000000000000000000000000000000
      - input: material/request-provenance.md
        path: records/review-case-001/request-provenance.md
        revision: git-commit:0000000000000000000000000000000000000000
        sha256: sha256:0000000000000000000000000000000000000000000000000000000000000000
    selected_route: passed
    written:
      - path: cases/review-case-001/check/001/output/check-report.md
        sha256: sha256:0000000000000000000000000000000000000000000000000000000000000000
      - path: cases/review-case-001/check/001/output/check-report-provenance.md
        sha256: sha256:0000000000000000000000000000000000000000000000000000000000000000
  - step_ref: step:decide
    number: 1
    status: waiting
    status_since: "2026-01-05T09:00:00+01:00"
    read:
      - input: material/check-report.md
        path: cases/review-case-001/check/001/output/check-report.md
        sha256: sha256:0000000000000000000000000000000000000000000000000000000000000000
      - input: material/check-report-provenance.md
        path: cases/review-case-001/check/001/output/check-report-provenance.md
        sha256: sha256:0000000000000000000000000000000000000000000000000000000000000000
    resume:
      trigger: "gate: human (approved | rejected)"
      continuation_ref: cases/review-case-001/decide/001/output/decision.md
      due: "2026-01-07T17:00:00+01:00"
---

# Review case 001

A Core case executes one subject of a committed process. Obtain `process_revision` from `git rev-parse HEAD:processes/<slug>`. `attempts` lists the attempts, each with its folder at `<step>/<nnn>/`. Every attempt requires `status_since`, a quoted timestamp with offset stating when it received its current status: set by the harness at the transition or recovered from a source retained in its attempt folder. Replace example values and explain the case in the customer's bound working language.

## Subject

What its result is owed for, under the subject cut rule (`02_protocol/impacts-architect/references/zuschnitt.md#process`). Link the existing business record at its local home or source-system reference. Its stage stays in that record.

## Progress

Derive position, status and result achievement under `02_protocol/binding.md#case-progress` at the workspace's recorded protocol source and revision.

Explain usable results, restricted drafts, missing evidence or decision, responsible person and next permitted work with links to their files. A prepared draft establishes neither sending nor approval. A `waiting` attempt with its declared continuation preserves usable preparation while the required decision or evidence remains open. Retain its event, next check in `resume.due` and responsible follow-up under Waits (`02_protocol/binding.md#waits`), including the expiry transition table. An event alone authorizes no transition.

## Friction

Did the work run cleanly, or did friction push the agent off the protocol? Record the observation and bound revision here; classify and correct it under `02_protocol/impacts-method.md#reviewed-correction`.
