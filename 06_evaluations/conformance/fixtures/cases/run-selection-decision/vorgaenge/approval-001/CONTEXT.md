---
type: vorgang
protocol: v0.10.0
id: vorgang:approval-001
hauptprozess_revision: git-tree:@HAUPTPROZESS_REVISION@
laufpfad:
- arbeitsschritt_ref: arbeitsschritt:start
  status: abgeschlossen
  gewaehlte_route: weiter
  nummer: 1
  gelesen:
  - eingabe: input/auftrag.md
    pfad: records/approval-001/start/001/auftrag.md
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:ac62571dcadb11f2406d2d4277de2ee1b567a998bc1bf2bc9f7130db57a75438
  geschrieben:
  - pfad: vorgaenge/approval-001/start/001/output/ergebnis.md
    sha256: sha256:7e32f8d5d966b6fc20727d012729337bb4b815d4b3932d187f4d29e4a1f26172
- arbeitsschritt_ref: arbeitsschritt:pruefen
  status: abgeschlossen
  gewaehlte_route: entschieden
  freigabe:
    by: human:fixture-reviewer
    at: '2026-08-30T10:00:00+02:00'
  nummer: 1
  gelesen:
  - eingabe: input/auftrag.md
    pfad: records/approval-001/pruefen/001/auftrag.md
    revision: git-commit:@SOURCE_COMMIT@
    sha256: sha256:4c616cb8721a616d61c3f10bd6bf70866bd9255041c927a26dadc6ad33461d68
  geschrieben:
  - pfad: vorgaenge/approval-001/pruefen/001/output/ergebnis.md
    sha256: sha256:808f374e34175108dca7fb0134732f966d3499d9a3e8ce64c28dc62bddf6d473
---

# Synthetic review recorded after wait

Synthetic fixture identity: run-selection-decision.
