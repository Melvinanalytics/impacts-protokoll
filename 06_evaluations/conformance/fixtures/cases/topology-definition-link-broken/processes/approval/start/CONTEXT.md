---
type: step
id: step:start
inputs:
- input/auftrag.md
outputs:
- output/ergebnis.md
check: Request fields are recorded
routes:
  weiter: step:pruefen
  abbrechen: end:abgebrochen
---
# Record request

The rule lives beside the source repository and is lost in a copy: [sibling case](../../../../topology-root-unlinked-level/CONTEXT.md).
