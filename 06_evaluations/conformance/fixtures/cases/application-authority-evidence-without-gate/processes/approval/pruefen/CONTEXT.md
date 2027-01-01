---
type: step
id: step:pruefen
inputs:
- material/antrag.md
outputs:
- output/pruefbericht.md
check: Check names source
evidence:
  output/pruefbericht.md: Authority-bound
routes:
  bestanden: end:fertig
---
Check body (authority evidence without gate).
