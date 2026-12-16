---
type: arbeitsschritt
id: arbeitsschritt:pruefen
eingaben:
  - material/antrag.md
ausgaben:
  - output/pruefbericht.md
pruefung: Check names source
owner: agent:drafter
gate: human
routen:
  freigegeben: end:fertig
  abgelehnt: end:abgelehnt
---
Check body (non-human owner on human gate).
