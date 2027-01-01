---
type: step
id: step:start
inputs:
- input/auftrag.md
outputs:
- output/ergebnis.md
check: Request fields are recorded
routes:
  weiter: step:pruefen
  abbrechen: step:missing
---
# Record request
