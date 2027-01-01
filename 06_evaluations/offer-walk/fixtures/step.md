---
type: step
id: step:entwerfen
inputs:
  - material/angebotsdaten.json
  - material/angebotsdaten-provenance.md
  - material/angebotsregeln.md
  - material/angebotsregeln-provenance.md
  - material/angebotsvorlage.md
  - material/angebotsvorlage-provenance.md
outputs:
  - output/angebot.md
  - output/pruefbericht.md
check: Prüfbericht bestätigt vollständige Füllung, passende Beträge und belegte Aussagen.
routes:
  bestanden: step:freigeben
  fehlerhaft: step:vorbereiten
---

# Angebot entwerfen

## Ein Job
Einen prüfbaren internen Angebotsentwurf aus den gebundenen Daten erzeugen.

## Verarbeitung
Die in den Herkunftsdateien gebundene Fachdefinition, Rechenregel und Vorlage
verwenden. Zuerst den nötigen Vorbereitungsnachweis prüfen. Dann die Vorlage
als Ausgabekopie füllen; Zahlen deterministisch berechnen und vergleichen.
Keine Liefer-, Annahme- oder Versandbestätigung hinzufügen.

## Prüfung
Der lokale Füllprüfer kontrolliert Pflichtwerte, Einheiten, Beträge und offene
Platzhalter. Die Aussageprüfung verfolgt entscheidende Behauptungen zu ihren
Quellen und Regeln. Der Prüfbericht nennt tatsächlich ausgeführte Checks und
offene Nutzungsgrenzen. Fehlende Pflichtchecks erlauben keinen bestandenen
Abschluss. Dieses Beispiel selbst dokumentiert keine ausgeführte Freigabe.

## Übergabe
On route `bestanden`: `output/angebot.md -> step:freigeben:material/angebot.md`.
On route `bestanden`: `output/pruefbericht.md -> step:freigeben:material/pruefbericht.md`.
Das produktive Harness muss beide Übergaben tragen. Das bestehende
Referenz-Harness unterstützt nur eine Übergabe je Route; dieser Vertrag
behauptet deshalb keinen damit ausführbaren vollständigen Angebotslauf.
