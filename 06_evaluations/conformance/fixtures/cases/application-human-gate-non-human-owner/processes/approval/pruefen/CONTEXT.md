---
type: step
id: step:pruefen
inputs:
- material/antrag.md
outputs:
- output/pruefbericht.md
check: Check names source
owner: agent:drafter
gate: human
routes:
  approved: end:fertig
  rejected: end:abgelehnt
---
Check body (non-human owner on human gate).
