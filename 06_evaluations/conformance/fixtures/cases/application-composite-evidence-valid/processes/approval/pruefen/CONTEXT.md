---
type: step
id: step:pruefen
inputs:
- material/antrag.md
outputs:
- output/pruefbericht.md
check: Check names source
owner: human:release-lead
evidence:
  output/pruefbericht.md:
  - Environment-bound
  - Authority-bound
gate: human
routes:
  approved: end:fertig
  rejected: end:abgelehnt
---
Check body (valid composite evidence with human gate and human owner).
