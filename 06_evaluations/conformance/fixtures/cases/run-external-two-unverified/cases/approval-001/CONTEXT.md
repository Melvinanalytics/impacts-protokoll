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
    key: external-object-one
    sha256: sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
  - input: input/auftrag.md
    store: another-synthetic-store
    key: external-object-two
    sha256: sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc
---
Synthetic external-store boundary: run-external-two-unverified.
