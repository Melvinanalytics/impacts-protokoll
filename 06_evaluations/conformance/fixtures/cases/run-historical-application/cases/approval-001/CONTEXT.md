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
  selected_route: approved
  approval:
    by: human:fixture-reviewer
    at: '2026-08-30T10:00:00+02:00'
  number: 1
  read:
  - input: input/auftrag.md
    path: records/approval-001/pruefen/001/auftrag.md
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:4529668bbb2a094fd848dccc30487be6850c89145a11ed0f63b4730c588cbfda
  written:
  - path: cases/approval-001/pruefen/001/output/ergebnis.md
    sha256: sha256:5d7ba4fff8dc4119b9d95ce95453aa3602f25860f4b470617469dbf03c9a5d6c
---
# Vorgang bound before current Hauptprozess edit
