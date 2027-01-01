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
    trigger: Owner decision after a conflict with the bound definition
    continuation_ref: cases/approval-001/pruefen/001/output/draft.md
  number: 1
  read:
  - input: input/auftrag.md
    path: records/approval-001/pruefen/001/auftrag.md
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:cb3d6091fe7c3351568a4548dae4f62f37b4689b1b5191bd266a55e4d777a165
---
# Waiting for response

## Friction

Synthetic protocol break: always-loaded rule conflicts with the bound Arbeitsschritt; work stopped.

Synthetic fixture identity: run-protocol-break.
