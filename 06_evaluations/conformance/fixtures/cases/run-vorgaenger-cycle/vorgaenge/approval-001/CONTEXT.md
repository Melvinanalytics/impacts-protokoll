---
type: vorgang
protocol: v0.10.0
id: vorgang:approval-001
hauptprozess_revision: git-tree:@HAUPTPROZESS_REVISION@
vorgaenger: vorgaenge/beta/CONTEXT.md
laufpfad:
- arbeitsschritt_ref: arbeitsschritt:start
  nummer: 1
  status: aktiv
  gelesen:
  - eingabe: input/auftrag.md
    pfad: records/approval-001/start/001/auftrag.md
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:ac62571dcadb11f2406d2d4277de2ee1b567a998bc1bf2bc9f7130db57a75438
---

Case probe: run-vorgaenger-cycle-approval-001.
