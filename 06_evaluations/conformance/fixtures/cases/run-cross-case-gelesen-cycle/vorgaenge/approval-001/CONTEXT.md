---
type: vorgang
protocol: v0.10.0
id: vorgang:approval-001
hauptprozess_revision: git-tree:@HAUPTPROZESS_REVISION@
laufpfad:
- arbeitsschritt_ref: arbeitsschritt:start
  nummer: 1
  status: abgeschlossen
  gewaehlte_route: weiter
  gelesen:
  - eingabe: input/auftrag.md
    pfad: vorgaenge/beta/start/001/output/ergebnis.md
    sha256: sha256:36760ccfb431c897984140d20e7d73dcfe9bf04c9b3061b296d9dad9222c714a
  geschrieben:
  - pfad: vorgaenge/approval-001/start/001/output/ergebnis.md
    sha256: sha256:7e32f8d5d966b6fc20727d012729337bb4b815d4b3932d187f4d29e4a1f26172
---

Case probe: run-cross-case-gelesen-cycle-approval-001.
