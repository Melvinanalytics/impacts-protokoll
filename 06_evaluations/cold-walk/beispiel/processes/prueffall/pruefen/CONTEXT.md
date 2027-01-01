---
type: step
id: step:pruefen
inputs:
  - material/antrag.md
  - material/antrag-provenance.md
  - material/pruefregeln.md
  - material/pruefregeln-provenance.md
outputs:
  - output/pruefbericht.md
check: Prüfbericht nennt jede Pflichtangabe des Antrags mit Befund
routes:
  bestanden: step:entscheiden
  klaerung: step:nachfordern
---

# Prüfen

## Ein Job

Aus dem Antrag einen Prüfbericht erzeugen, der jede Pflichtangabe mit Befund nennt.

## Eingaben

`material/antrag.md`: der eingereichte Antrag, bei einer Wiederholung die vollständige berichtigte Fassung. `material/antrag-provenance.md` bindet den Eingang beziehungsweise die Übergabe aus dem vorherigen Versuch.

`material/pruefregeln.md`: materialisierter Snapshot. `material/pruefregeln-provenance.md`: gebundener Herkunfts- und Kontrollnachweis.

## Nicht laden

Frühere Prüfberichte anderer Fälle.

## Verarbeitung

### Capability call

- Call ID: `pruefen-1`
- Capability path: `capabilities/vollstaendigkeitsgrad/CONTEXT.md`
- Capability revision: `git-tree:{{CAPABILITY_TREE_OID}}`
- Operation: `vollstaendigkeitsgrad-berechnen`
- Expected output: `output/pruefbericht.md`
- Minimum check: gebundene Rechenautorität, Source-Snapshot und sichtbarer Vollständigkeitsgrad

### Source requirement

- Source input: `material/pruefregeln.md`
- Data kind: `Foundations`
- Source identity: `synthetischer Prüfkatalog`
- Origin: `foundations/pruefregeln.md`
- Source state: `git:{{SOURCE_REVISION}}`
- Required control: `revisionsgebunden materialisieren`

1. Gebundene Capability mit den materialisierten Eingaben ausführen.
2. Befund je Pflichtfeld festhalten.
3. Bericht mit Rechenbeleg formulieren.

## Ausgaben

`output/pruefbericht.md`.

On route `bestanden`: `output/pruefbericht.md -> step:entscheiden:material/pruefbericht.md`.

On route `klaerung`: `output/pruefbericht.md -> step:nachfordern:material/pruefbericht.md`.

## Prüfung

Fehlt eine Pflichtangabe, führt die Route `klaerung` zur Nachforderung. Sonst `bestanden`.

## Human Check

Kein Gate. Der Mensch liest den Bericht am nächsten Schritt.
