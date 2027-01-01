---
type: step
id: step:pruefen
inputs:
- input/revised-request.md
outputs:
- output/ergebnis.md
check: Decision follows the revised request
gate: human
routes:
  approved: end:freigegeben
  rejected: step:start
---
# Updated current Arbeitsschritt definition
