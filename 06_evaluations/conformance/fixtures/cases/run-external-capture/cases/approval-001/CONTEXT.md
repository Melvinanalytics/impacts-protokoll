---
type: case
protocol: v0.14.0
id: case:approval-001
process_revision: git-tree:@PROCESS_REVISION@
attempts:
- step_ref: step:start
  number: 1
  status: active
  status_since: '2026-11-10T09:00:00+01:00'
  read:
  - input: input/auftrag.md
    path: cases/approval-001/_sources/export.json
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:31a05711bcf05385b0f833f757b51af806272488509ca7289d2efb6e386dc15a
  - input: input/auftrag.md
    path: cases/approval-001/_sources/export-herkunft.md
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:a10098d9a6d23714d432cc54edc963304db5fc955280d97c062e27194c63444c
---
Synthetic external export capture.
