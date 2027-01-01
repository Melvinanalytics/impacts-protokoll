---
type: case
protocol: v0.14.0
id: case:approval-001
process_revision: git-tree:@PROCESS_REVISION@
attempts:
- step_ref: step:start
  status: completed
  status_since: '2026-11-10T09:00:00+01:00'
  selected_route: abbrechen
  number: 1
  read:
  - input: input/auftrag.md
    path: records/approval-001/start/001/auftrag.md
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:ac62571dcadb11f2406d2d4277de2ee1b567a998bc1bf2bc9f7130db57a75438
  written:
  - path: cases/approval-001/start/001/output/ergebnis.md
    sha256: sha256:84b75e686f4c325e685dd696172176e4727360a69769a3fae33647d5684d05b9
---
Synthetic routed-ended predecessor; a successor naming it must be rejected.

Synthetic fixture identity: run-predecessor-ended.
