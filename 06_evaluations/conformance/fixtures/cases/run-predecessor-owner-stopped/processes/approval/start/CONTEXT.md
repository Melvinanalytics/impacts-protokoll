---
type: step
id: step:start
inputs:
- input/auftrag.md
outputs:
- output/owed-result.md
check: Request fields are recorded
routes:
  weiter: step:pruefen
  abbrechen: end:abgebrochen
---
# Record request

Synthetic owner termination before the owed job result exists.

Synthetic fixture identity: run-predecessor-owner-stopped.
