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
  ok: end:fertig
---
# Review request
