---
type: step
id: step:pruefen
inputs:
- input/daten
outputs:
- output/ergebnis.md
check: Decision follows recorded request
gate: human
routes:
  approved: end:freigegeben
  rejected: step:start
---
# Review request
