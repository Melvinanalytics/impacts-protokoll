---
type: case
protocol: v0.14.0
id: case:approval-001
process_revision: git-tree:@PROCESS_REVISION@
attempts:
- step_ref: step:start
  status: aborted
  status_since: '2026-11-10T09:00:00+01:00'
  approval:
    by: human:fixture-owner
    at: '2026-11-10T10:00:00+01:00'
  number: 1
  read:
  - input: input/auftrag.md
    path: records/approval-001/start/001/auftrag.md
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:ac62571dcadb11f2406d2d4277de2ee1b567a998bc1bf2bc9f7130db57a75438
  written:
  - path: cases/approval-001/start/001/output/ergebnis.md
    sha256: sha256:df2bd5ef09c69054ed780e24041fa9fbd20c9c2708c5fc8ca5782e88871e286e
---
Synthetic closed producer with unopened successor.

Synthetic fixture identity: run-owner-ended.
