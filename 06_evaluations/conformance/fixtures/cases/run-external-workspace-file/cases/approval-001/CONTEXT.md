---
type: case
protocol: v0.14.0
id: case:approval-001
process_revision: git-tree:@PROCESS_REVISION@
attempts:
- step_ref: step:start
  status: active
  status_since: '2026-11-10T09:00:00+01:00'
  number: 1
  read:
  - input: input/auftrag.md
    store: synthetic-external-store
    key: records/approval-001/start/001/auftrag.md
    sha256: sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
---
Synthetic external-store boundary: run-external-workspace-file.
