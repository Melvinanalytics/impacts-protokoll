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
  abbrechen: end:abgebrochen
---
# Record request

Synthetic W6 case: w6-duplicate-id; hauptprozesse/approval/produktion/01-start/CONTEXT.md.
