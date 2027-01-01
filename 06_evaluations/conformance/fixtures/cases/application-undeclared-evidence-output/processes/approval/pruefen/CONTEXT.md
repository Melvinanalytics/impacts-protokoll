---
type: step
id: step:pruefen
inputs:
- material/antrag.md
outputs:
- output/pruefbericht.md
check: Check names source
evidence:
  output/ghost.md: Artifact-bound
routes:
  bestanden: end:fertig
---
Check body (undeclared evidence output).
