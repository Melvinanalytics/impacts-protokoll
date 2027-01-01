---
type: step
id: step:pruefen
inputs:
- input/auftrag.md
outputs:
- output/ergebnis.md
check: Decision follows recorded request
gate: human
routes:
  decided: end:freigegeben
---
# Review request

The readable output records a selection over several subjects.
