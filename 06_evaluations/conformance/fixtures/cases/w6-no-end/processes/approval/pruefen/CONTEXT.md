---
type: step
id: step:pruefen
inputs:
- input/auftrag.md
outputs:
- output/ergebnis.md
check: Decision follows recorded request
routes:
  abgelehnt: step:start
---
# Review request

Synthetic W6 case: w6-no-end; hauptprozesse/approval/produktion/pruefen/CONTEXT.md.
