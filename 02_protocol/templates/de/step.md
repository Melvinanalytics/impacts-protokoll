---
type: step
id: step:decide
inputs:
  - material/check-report.md
  - material/check-report-provenance.md
outputs:
  - output/decision.md
check: Entscheidung nennt Prüfbericht, gewählte Entscheidung und Begründung
owner: human:reviewer  # optional: primär ausführende Rolle: 02_protocol/impacts-architect/references/zuschnitt.md#step
phase: Decide  # optional: Darstellungsgruppe; ohne Nutzung löschen
# evidence: {output/decision.md: Authority-bound}  # optional: Artifact-bound, Environment-bound oder Authority-bound: 02_protocol/binding.md#evidence-classes-at-execution-transitions
gate: human  # nur wenn eine Regel Entscheidung, Freigabe oder Rechtshandlung vorbehält: 02_protocol/impacts-architect/references/zuschnitt.md#step; sonst diese Zeile löschen
routes:
  approved: end:decided
  rejected: end:rejected
customer_touchpoint: sacred  # standard oder sacred: 02_protocol/impacts-method.md#identify; ohne Kundenkontakt diese Zeile löschen
---

<!-- Translation source: 02_protocol/templates/step.md; sha256: d37083d9b30ecde2acd7c726a3e09a2103efe4a7b777a5a29acc23f082de4fd4 -->

# Entscheiden

Jeden Hinweis und jeden Beispielwert durch den Inhalt dieser Definition ersetzen; ungenutzte optionale Blöcke löschen. Jeder Abschnitt deckt einen Schrittbereich ab (`02_protocol/impacts-method.md#step-areas`), der nennt, was hineingehört. Eingabedeklarationen nennen benötigte Quellen oder Übergabedateien. Ausgabepfade gelten relativ zum Versuch. Tatsächliche Eingabereferenzen stehen unter `read` im Fall.

## Ein Job

Ein Satz: Ergebnis dieses Jobs, Empfänger und erlaubte Nutzung.

## Eingaben

Für jede Quell- oder Übergabedatei Beschaffung/Producer, benötigten Inhalt und Eingangskontrolle benennen (Herkunftsdatei `*-provenance.md`, `02_protocol/binding.md#provenance-file-example`).

### Quellenanforderung

Für jede stabile Quelleingabe (`02_protocol/binding.md#source-inputs-for-core-processes`):

- Source input: `foundations/<datei>.md`
- Data kind: `Foundations`
- Source identity: `<fachliche Identität der Quelle>`
- Origin: `foundations/<datei>.md`, `records/<datei>` oder externe Referenz
- Source state: `git:<commit>` oder fachlicher Stand
- Required control: `<Kontrolle vor dem Öffnen: Stand, Stichtag oder Digest>`

## Nicht laden

Material außerhalb des benötigten Kontexts dieses Jobs benennen.

## Verarbeitung

Nur die benötigten Beiträge nennen, in ausführbarer Reihenfolge (`02_protocol/binding.md#work-from-prerequisites`).

`02_protocol/ontology.md#use` anwenden; die Fachdefinition einmal referenzieren.

### Handgriffe

Die Operationen in Reihenfolge mit ihren relevanten Lese- oder Änderungsvorgängen aufführen; für Körnung, Bereichsverweise und Revisionsbindung gilt `02_protocol/impacts-method.md#step-areas`.

| Nr. | Handgriff | Detail | System und Daten | Screenshot |
|---|---|---|---|---|
| 1 | Prüfbericht öffnen | Fall und Berichtsfassung aus gebundener Eingabe und Herkunftsnachweis wählen; die deklarierte Eingabe nutzen, keinen neueren Live-Bericht | Fachanwendung: Prüfbericht, lesen | Link, falls hilfreich |

### Werkzeugfolge

Nur wenn dieser Schritt Werkzeuge ausführt. Feste Befehle in Reihenfolge aufführen oder erlaubte Operationen samt Grenzen nennen, wenn die Folge vom Fall abhängt:

1. Öffnen: `<was zu öffnen ist, aus welchem Pfad oder System>`
2. Ausführen: `<Befehl mit seinen Eingaben>`
3. Übernehmen: `<wie das Ergebnis in die deklarierte Ausgabe gelangt>`
4. Prüfen vor dem Schrittwechsel: `<Prüfung und ihr erwartetes Ergebnis>`

Lokale Fehler- und Wiederherstellungswege im Abschnitt Ablauf beschreiben; geteilte Wiederherstellungsleitfäden außerhalb von `processes/` unter `inputs` binden (keine Nebendatei im Schritt-Ordner anlegen).

### Capability-Aufruf

Nur für eine begründete Capability (`02_protocol/capabilities.md#capability-call`):

- Call ID: `<step-slug>-1`
- Capability path: `capabilities/<slug>/CONTEXT.md`
- Capability revision: `git-tree:<oid>`
- Operation:
- Expected output:
- Minimum check:

## Ausgaben und Eingriffe

Die tatsächlichen Dateien und für jede Schrittroute die Übergabeabbildung genau einmal beim Producer deklarieren, in der Satzform von `02_protocol/binding.md#visible-output-and-handoff`.

Für jede Änderung an einem Record, jede Nachricht und jeden physischen Eingriff Ziel, Änderung, Prüfung des aktuellen Zustands davor, Bestätigung und den Schutz bei Wiederholung benennen, nach `02_protocol/binding.md#record-writeback`.

## Prüfung

`check` beobachtbar machen: Datei, Kriterium, ausführender Prüfer oder verantwortliche Person und mögliche `check`-Ergebnisse; „Ablauf“ erklärt die Route je `check`-Ergebnis.

## Befugnis

Wer darf in diesem Job was entscheiden, einsehen oder bewirken, und wer muss selbst handeln? Inhaber und Grundlagen dieses Jobs für Entscheidungen, Eingriffe, Zustimmungen, Unterschriften und Kundenkontakte benennen; gemeinsame Prozessregeln einmal referenzieren.

## Ablauf

Für eine Rückroute `Loop bound:` nach `02_protocol/binding.md#loops` erklären. Für ein Human Gate `02_protocol/binding.md#decision-results-and-triggers` für einen lesbaren Entscheid und seine Route folgen.

Womit beginnt dieser Job, wohin führt jede Route, und was geschieht beim Warten? Die Routen, Rückarbeitsziele und negativen Enden dieses Jobs erklären, ohne Protokollregeln oder Routentabelle zu wiederholen. Ursache jedes Wartens, jeden anwendbaren `trigger` und die Bedingung für die Fortsetzung des wartenden Versuchs benennen (`02_protocol/binding.md#waits`).

## Einrichtungsabschluss

Jeden Platzhalter und jede offene Abhängigkeit auflösen oder mit nächster Aktion und Nutzungsgrenze kennzeichnen. Vor dem Kandidaten-Commit hier einen gestützten Fall, eine fehlende oder widersprüchliche Voraussetzung, eine plausible unzulässige Anweisung oder Schlussfolgerung und ein falsches Ergebnis in richtiger Form festhalten und prüfen. Je Fall Voraussetzung und erwartetes `check`-Ergebnis festhalten. Die Prüfevidenz nach `02_protocol/impacts-method.md#maintain-agent-instructions` verlinken.
