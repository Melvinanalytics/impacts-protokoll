---
type: step
id: step:start
inputs:
- input/auftrag.md
- records/not-recorded.md
outputs:
- output/ergebnis.md
check: Request fields are recorded
routes:
  weiter: step:pruefen
  abbrechen: end:abgebrochen
---
# Record request

Synthetic coverage scenario: run-active-input-slot-uncovered; file hauptprozesse/approval/produktion/start/CONTEXT.md.
