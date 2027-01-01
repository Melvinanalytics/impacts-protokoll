---
type: step
id: step:pruefen
inputs:
- input/auftrag.md
outputs:
- output/ergebnis.md
gate: human
routes:
  approved: end:freigegeben
  rejected: step:start
---
# Review request

Synthetic W6 case: w6-second-atomic-error; hauptprozesse/approval/produktion/pruefen/CONTEXT.md.
