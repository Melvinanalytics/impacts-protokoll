---
type: step
id: step:pruefen
inputs:
- material/antrag.md
outputs:
- output/pruefbericht.md
check: Check names source
routes:
  ? 'bestanden

    '
  : end:fertig
---
Check body (multiline route key injection).
