---
type: vorgang
protocol: v0.10.0
id: vorgang:restart-two
hauptprozess_revision: git-tree:@HAUPTPROZESS_REVISION@
vorgaenger: vorgaenge/approval-001/CONTEXT.md
laufpfad:
- arbeitsschritt_ref: arbeitsschritt:pruefen
  nummer: 1
  status: aktiv
  gelesen:
  - eingabe: input/auftrag.md
    pfad: vorgaenge/approval-001/start/001/output/ergebnis.md
    sha256: sha256:7e32f8d5d966b6fc20727d012729337bb4b815d4b3932d187f4d29e4a1f26172
---

Synthetic second restart.

Case probe: run-predecessor-not-judged-successor.
