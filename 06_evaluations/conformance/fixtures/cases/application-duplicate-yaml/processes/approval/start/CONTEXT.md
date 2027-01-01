---
type: step
id: step:start
inputs:
  - input/auftrag.md
outputs:
  - output/ergebnis.md
check: Request fields are recorded
check: Duplicate key fixture
routes:
  weiter: step:pruefen
  abbrechen: end:abgebrochen
---

# Duplicate YAML key fixture
