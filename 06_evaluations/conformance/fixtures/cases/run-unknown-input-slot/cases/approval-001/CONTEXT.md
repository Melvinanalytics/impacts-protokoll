---
type: case
protocol: v0.14.0
id: case:approval-001
process_revision: git-tree:@PROCESS_REVISION@
attempts:
  - step_ref: step:start
    number: 1
    status: active
    status_since: "2026-11-10T09:00:00+01:00"
    read:
      - input: input/auftrag.md
        path: records/approval-001/start/001/auftrag.md
        revision: git-commit:@SOURCE_COMMIT@
        sha256: sha256:ac62571dcadb11f2406d2d4277de2ee1b567a998bc1bf2bc9f7130db57a75438
      - input: input/unknown.md
        path: records/approval-001/start/001/auftrag.md
        revision: git-commit:@SOURCE_COMMIT@
        sha256: sha256:ac62571dcadb11f2406d2d4277de2ee1b567a998bc1bf2bc9f7130db57a75438
---

# Synthetic unknown input slot with covered declared slot (run-unknown-input-slot)
