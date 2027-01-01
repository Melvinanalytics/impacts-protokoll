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
