---
type: step
id: step:start
inputs:
- input/auftrag.md
outputs:
- output/ergebnis.md
check: Request fields are recorded
routes:
  wiederholen: step:start
  weiter: step:pruefen
  abgeschlossen: end:abgeschlossen
---
# Start step with explicit retry loop
