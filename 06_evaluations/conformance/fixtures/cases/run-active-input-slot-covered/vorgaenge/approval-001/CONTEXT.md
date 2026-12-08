---
type: vorgang
protocol: v0.10.0
id: vorgang:approval-001
hauptprozess_revision: git-tree:@HAUPTPROZESS_REVISION@
laufpfad:
- arbeitsschritt_ref: arbeitsschritt:start
  status: aktiv
  nummer: 1
  gelesen:
  - eingabe: records/not-recorded.md
    ablage: synthetic-fixture
    schluessel: covered-extra-slot
    sha256: sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
  - eingabe: input/auftrag.md
    pfad: records/approval-001/start/001/auftrag.md
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:ac62571dcadb11f2406d2d4277de2ee1b567a998bc1bf2bc9f7130db57a75438
---

Synthetic closed producer with unopened successor.

Synthetic fixture identity: run-active-input-slot-covered.

Synthetic coverage scenario: run-active-input-slot-covered; file vorgaenge/approval-001/CONTEXT.md.
