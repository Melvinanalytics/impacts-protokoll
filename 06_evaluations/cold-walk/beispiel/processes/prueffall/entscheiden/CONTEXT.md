---
type: step
id: step:entscheiden
inputs:
  - material/pruefbericht.md
  - material/pruefbericht-provenance.md
outputs:
  - output/entscheidung.md
check: Entscheidung nennt Prüfbericht und Begründung
gate: human
routes:
  approved: end:entschieden
  rejected: step:pruefen
customer_touchpoint: sacred
---

# Entscheiden

## Ein Job

Aus dem bestandenen Prüfbericht eine Entscheidungsvorlage erzeugen, die ein Mensch freigibt oder ablehnt.

## Eingaben

`material/pruefbericht.md` und `material/pruefbericht-provenance.md`. Das Producer-Mapping steht einmalig im erzeugenden Schritt `step:pruefen`; der konkrete Fall belegt hier den versuchsqualifizierten Ursprung.

## Nicht laden

Nachforderungen; sie sind im Bericht aufgegangen.

## Verarbeitung

1. Vor `open()` müssen Bericht, versuchsqualifizierter Ursprung, Content-Digest und Kontrollnachweis vollständig sein.
2. Menschliche Entscheidung mit Bezug auf den Befund formulieren.
3. Ausgabe schreiben; `check` bewertet danach diese Ausgabe.

## Ausgaben

`output/entscheidung.md`.

## Prüfung

Die Vorlage nennt den Prüfbericht und eine Begründung.

## Human Check

Der offene Gate-Schritt besitzt weder Route noch `approval`. Der Mensch liest Bericht und Herkunftsnachweis, schreibt Entscheidung und `approval` in `attempts`. `approved` beendet den Fall. `rejected` führt zurück zur Prüfung. Der synthetische Cold Walk erhält diese Angaben aus einer externen Fixture und authentifiziert keine Person.
