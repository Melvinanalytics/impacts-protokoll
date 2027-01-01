---
type: case
protocol: v0.14.0
id: case:approval-001
process_revision: git-tree:@PROCESS_REVISION@
attempts:
- step_ref: step:start
  status: completed
  status_since: '2026-11-10T09:00:00+01:00'
  selected_route: weiter
  number: 1
  read:
  - input: input/auftrag.md
    path: records/approval-001/start/001/auftrag.md
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:ac62571dcadb11f2406d2d4277de2ee1b567a998bc1bf2bc9f7130db57a75438
  written:
  - path: cases/approval-001/start/001/output/ergebnis.md
    sha256: sha256:7e32f8d5d966b6fc20727d012729337bb4b815d4b3932d187f4d29e4a1f26172
- step_ref: step:pruefen
  status: waiting
  status_since: '2026-11-10T09:01:00+01:00'
  resume:
    trigger: Supplier response
    continuation_ref: cases/approval-001/pruefen/001/output/missing.md
  number: 1
  read:
  - input: input/auftrag.md
    path: records/approval-001/pruefen/001/auftrag.md
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:1f57d64e616a5954cf260b92dbc6879db98913a63796a6015d571a820fced2d2
---
# Waiting for response

Synthetic coverage scenario: run-continuation-missing; file vorgaenge/approval-001/CONTEXT.md.
