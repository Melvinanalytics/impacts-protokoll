---
type: arbeitsschritt
id: arbeitsschritt:pruefen
eingaben:
  - material/antrag.md
ausgaben:
  - output/pruefbericht.md
pruefung: Check names source
owner: human:release-lead
evidence:
  output/pruefbericht.md:
    - Environment-bound
    - Authority-bound
gate: human
routen:
  freigegeben: end:fertig
  abgelehnt: end:abgelehnt
---
Check body (valid composite evidence with human gate and human owner).
