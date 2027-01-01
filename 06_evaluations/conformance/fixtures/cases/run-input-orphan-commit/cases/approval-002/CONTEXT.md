---
type: case
protocol: v0.14.0
id: case:approval-002
process_revision: git-tree:@PROCESS_REVISION@
attempts:
  - step_ref: step:start
    number: 1
    status: completed
    status_since: "2026-11-10T09:00:00+01:00"
    selected_route: weiter
    read:
      - input: input/auftrag.md
        path: records/approval-001/start/001/auftrag.md
        revision: git-commit:@SOURCE_COMMIT@
        sha256: sha256:ac62571dcadb11f2406d2d4277de2ee1b567a998bc1bf2bc9f7130db57a75438
    written:
      - path: cases/approval-002/start/001/output/ergebnis.md
        sha256: sha256:e8d9c68e5fd1700b327ec88d270d3f010b4f523668f0049253fb15935beacdc0
  - step_ref: step:pruefen
    number: 1
    status: active
    status_since: "2026-11-10T09:05:00+01:00"
    read:
      - input: input/auftrag.md
        path: records/approval-001/pruefen/001/auftrag.md
        revision: git-commit:@ORPHAN_COMMIT@
        sha256: sha256:2c0ccdc3e4d7f7fca9f90361d913549ce1dd4093fac1e6d0175f1f3a3a432859
---

# Synthetic orphan commit read 2 (run-input-orphan-commit approval-002)
