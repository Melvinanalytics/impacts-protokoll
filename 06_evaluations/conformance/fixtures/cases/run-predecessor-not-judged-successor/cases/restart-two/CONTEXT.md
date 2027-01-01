---
type: case
protocol: v0.14.0
id: case:restart-two
process_revision: git-tree:@PROCESS_REVISION@
predecessor: cases/approval-001/CONTEXT.md
attempts:
- step_ref: step:pruefen
  number: 1
  status: active
  status_since: '2026-11-10T09:00:00+01:00'
  read:
  - input: input/auftrag.md
    path: cases/approval-001/start/001/output/ergebnis.md
    sha256: sha256:7e32f8d5d966b6fc20727d012729337bb4b815d4b3932d187f4d29e4a1f26172
---
Synthetic second restart.

Case probe: run-predecessor-not-judged-successor.
