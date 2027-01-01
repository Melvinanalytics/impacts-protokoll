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
  status: completed
  status_since: '2026-11-10T09:01:00+01:00'
  selected_route: decided
  approval:
    by: human:fixture-reviewer
    at: '2026-08-30T10:00:00+02:00'
  number: 1
  read:
  - input: input/auftrag.md
    path: records/approval-001/pruefen/001/auftrag.md
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:4c616cb8721a616d61c3f10bd6bf70866bd9255041c927a26dadc6ad33461d68
  written:
  - path: cases/approval-001/pruefen/001/output/ergebnis.md
    sha256: sha256:808f374e34175108dca7fb0134732f966d3499d9a3e8ce64c28dc62bddf6d473
---
# Synthetic review recorded after wait

Synthetic fixture identity: run-selection-decision.
