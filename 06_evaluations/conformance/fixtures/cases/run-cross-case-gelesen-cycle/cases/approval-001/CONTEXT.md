---
type: case
protocol: v0.14.0
id: case:approval-001
process_revision: git-tree:@PROCESS_REVISION@
attempts:
- step_ref: step:start
  number: 1
  status: completed
  status_since: '2026-11-10T09:00:00+01:00'
  selected_route: weiter
  read:
  - input: input/auftrag.md
    path: cases/beta/start/001/output/ergebnis.md
    sha256: sha256:36760ccfb431c897984140d20e7d73dcfe9bf04c9b3061b296d9dad9222c714a
  written:
  - path: cases/approval-001/start/001/output/ergebnis.md
    sha256: sha256:7e32f8d5d966b6fc20727d012729337bb4b815d4b3932d187f4d29e4a1f26172
---
Case probe: run-cross-case-gelesen-cycle-approval-001.
