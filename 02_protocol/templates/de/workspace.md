---
type: workspace
protocol: v0.14.0
---

<!-- Translation source: 02_protocol/templates/workspace.md; sha256: 1134585bb4b2dc6efec87d60219abf13c49f3f3d1a394d896d331a3bc67d223c -->

Working language: de

# IMPACTS-Arbeitsbereich

Kundenarbeit erfolgt in dieser Arbeitssprache nach `02_protocol/language.md`. Jeder `02_protocol/`-Pfad hier bezieht sich auf die unten benannte Protokollquelle und Revision, nicht auf diesen Kundenbaum.

## Quelle, Harness und Heimaten

Vor Anwendung eines Protokollpfads Quelle, Revision und Architect-Einstieg nach der Root-`README.md` der Quelle, Abschnitt „Version and entry points“, festhalten. Fehlt die Quelle nach `init`? Das Paket mit `python -m pip show impacts-protocol` identifizieren und die vollständige Quelle von den [Releases](https://github.com/Melvinanalytics/impacts-protokoll/releases) beziehen; die Paketversion allein nennt keine genaue Revision. Bei Fortsetzung das hier Festgehaltene verwenden. Änderungen an Anweisungen oder Arbeitssprache folgen `02_protocol/impacts-method.md#maintain-agent-instructions`.

- Ort der vollständigen Quelle (Release-Pin im Frontmatter): `<Pfad oder URL>`
- Quell-Commit und lokale Änderungen: `<Commit und jede lokale Änderung>`
- Architect-Einstieg: `<auflösbarer Pfad von 02_protocol/impacts-architect/SKILL.md>`
- Harness und Einrichtungsreferenz, wenn Core-Ausführung gewählt ist: `<Harness und Einrichtungsreferenz, oder nicht gewählt>`
- Fachliche Heimaten: `<Link und Zweck jeder Heimat>`
- Wertschöpfungskette, bei mehr als einem Core-Prozess (`02_protocol/impacts-architect/references/formwahl.md#composition`): `<je Prozess: Links auf Ergebnis und Auslöser, Einheit, was ihn öffnet, wer sein Ende nutzt>`

`Store: <name> <Ort oder System>, <Ort der Zugriffsregel>`: eine nicht eingerückte Body-Zeile je externem Store.

`Form: <folder>/ <form> per <unit>` (oder ohne `per <unit>` für Code-Ordner: `Form: <folder>/ <Capability|Tool|Check>`, z. B. `Form: capabilities/ Capability`, `Form: tools/ Tool`, `Form: checks/ Check`): eine nicht eingerückte Body-Zeile je Top-Level-Ordner (`02_protocol/impacts-architect/references/formwahl.md#folder-structure-by-form`).

Jede Heimat über die Formwahl wählen; Fakten bleiben an ihrer Quelle. Bei vorliegenden Produkten oder Services `02_protocol/impacts-method.md#reverse-engineer-a-product-or-service` anwenden, bevor eine Pipeline angenommen wird. Fachliche Bedeutung nach `02_protocol/ontology.md#author-or-change` aufnehmen oder ändern, nach `02_protocol/ontology.md#use` anwenden. Für Capabilities aus einem Fachrepository oder einer anderen Heimat deren zuständigen Router unter „Fachliche Heimaten“ verlinken und `02_protocol/impacts-architect/references/formwahl.md#capability-orientation` anwenden.

## Routing

Arbeit von reinen Lese-Fragen trennen (`02_protocol/impacts-method.md#load-context-locally-first`). Platzhalterzeilen nur durch befüllte Links ersetzen; unbefüllte Bereiche weglassen.

### Arbeit (erzeugt oder ändert Ausgabe)

| Anliegen | Öffnen | Zusätzlich, nur bei Anlass | Ausgabe und Ziel | Prüfung |
|---|---|---|---|---|
| `<wiederkehrender Job ohne Core-Schritt>` | `<Link auf zuständige Datei#Job-Abschnitt>` | `<wenn <beobachtbarer Auslöser>: <Link auf die dann nötige Quelle>>` | `<Artefakt und Zielpfad>` | `<beobachtbare Prüfung>` |
| `<einfache Pipeline oder Abhängigkeitsplan>` | `<Link auf <pipeline-heimat>/<slug>/CONTEXT.md>` | `<wenn <beobachtbarer Auslöser>: <Link auf die dann nötige Quelle>>` | `<Ergebnis und Zielpfad>` | `<ausgeführte Empfängerprüfung oder expliziter Blocker; plus impacts validate falls strukturiert>` |
| `<gewählte Core-Pipeline>` | `<Link auf processes/<slug>/CONTEXT.md>` | — | `<Fallausgabe>` | `impacts validate` plus `<ausgeführte Empfängerprüfung / erreichter Abnahmezustand oder expliziter Wartepunkt/Blocker>` |

Der Standardfall liest nur „Öffnen“; „Zusätzlich“ nennt einen Auslöser und die dann nötige Quelle, so weiß der Bearbeiter des Standardfalls, was er überspringt. Jeder Ebenen-Router folgt `impacts template level --language de`.

### Reine Lese-Fragen

Eine reine Lese-Frage geht direkt in diese Tabelle und überspringt die Arbeitsregeln oben.

| Frage zu | Öffnen | Stoppbedingung |
|---|---|---|
| `<Grundlagen, Regeln, Angebote>` | `<Link auf foundations/CONTEXT.md>` | `<zitierte Regel und Evidenzstatus>` |
| `<Fälle, Vereinbarungen, Gegenstände>` | `<Link auf records/CONTEXT.md>` | `<zitierter Datensatz und Standzeit>` |
| `<Erfassungen, Kandidaten>` | `<Link auf analysis/CONTEXT.md>` | `<zitierte Analyse und offene Lücken>` |

## Einrichtung

`init` erzeugt `AGENTS.md`, diesen Router, `processes/`, `cases/`, `.gitattributes` (`* -text`, damit ein Checkout gebundene Bytes und Hashes erhält) und eine `.gitignore` für System- und Office-Reste. Fehlende `processes/` oder `cases/` gelten als leer. Ein leerer gültiger Arbeitsbereich ist noch kein ausführbarer Prozess.

`analysis/`, `capabilities/`, `foundations/`, `records/` und einfache Pipeline-Heimaten nur mit Inhalt anlegen. Neue oder verschobene Dateien nach `02_protocol/impacts-architect/references/formwahl.md#folder-structure-by-form` und `02_protocol/impacts-architect/references/formwahl.md#data-kinds` platzieren. Fachordner nach `02_protocol/impacts-architect/references/zuschnitt.md#naming` benennen; Core-Bäume, Slugs und Identitäten folgen `02_protocol/binding.md#process-tree-rules`.

<a id="tree-clearance-and-imports"></a>
## Tree-Freigaben und Importe

Form der Freigabezeile:

`process:<slug> cleared for real work: human:<id>, <YYYY-MM-DD>, git-tree:<oid>, tested by case:<id>[, ...]`

Nur die verantwortliche Person schreibt sie, in ihrem eigenen Commit oder diktiert und bestätigt. Eine abgelöste Zeile löschen; die Git-Historie behält sie. Die Zeile authentifiziert niemanden; der Core prüft sie nicht.

Eine Importzeile je importiertem Tree, außerhalb dieses Trees; Erstimport und geprüfte Übernahme folgen `02_protocol/impacts-method.md#scale`:

`Imported <process|capability>:<slug>: source repository <repository>, commit <commit>, tree git-tree:<oid>, source protocol <domain-repo protocol pin>`

## Betriebsvertrag

1. Für Core-Fälle ist der Arbeitsbereichs-Root der Git-Root.
2. Einen Core-Prozess an seiner gewählten Heimat entwerfen; `impacts template <art> --language de` liefert jede `CONTEXT.md`. Aus einem anderen Repository nur nach `02_protocol/impacts-method.md#scale` übernehmen; eine Übersetzung ist eine neue Revision.
3. Vor einem echten Fall eine Freigabezeile für den aktuellen Prozess-Tree finden. Fehlt sie, den verantwortlichen Kunden fragen und nichts öffnen. Einen synthetischen Testgegenstand als "synthetischer Testfall" markieren.
4. Fälle nach `02_protocol/binding.md#execution` des gepinnten Releases ausführen.
5. Für erforderliche Core-Konformität `impacts validate` ausführen; der Lauf endet mit Exit 1, wenn der Pin eine andere Release-Linie nennt (`02_protocol/binding.md#snapshot-and-provenance`). Exit 0 prüft nur Struktur (`02_protocol/ontology.md#enforcement-and-completion`) und ersetzt keine Fachprüfung und keine menschliche Entscheidung; da ein strukturell gültiger Fall weiter `waiting` oder unabgenommen sein kann, verlangt Lieferung die ausgeführte Empfängerprüfung und den erreichten Abnahmezustand oder einen expliziten Blocker.
6. Der gebundene Schritt-Body liefert Prompt, Operationen, erlaubte Eingriffe und Checks; das eingerichtete Harness lädt deklarierte Eingaben und hält tatsächliche Ergebnisnachweise fest (`02_protocol/impacts-method.md#compose-a-step`).
7. Jeden wiederkehrenden Job ohne Core-Schritt in einem Abschnitt seiner zuständigen Datei festhalten (`02_protocol/impacts-method.md#document-a-recurring-job`, `02_protocol/impacts-method.md#maintain-agent-instructions`) oder als einfache Pipeline (`02_protocol/impacts-architect/references/formwahl.md#ordinary-pipeline`) mit optionalem Abhängigkeitsplan (`02_protocol/binding.md#dependency-plans`) führen, wenn parallele Beiträge zusammentreffen müssen.
8. Agenten erfinden keinen `Store`, schreiben keine Freigabezeile und erzeugen keine menschliche Entscheidung.
9. Zeigt laufende Arbeit einen nachgewiesenen Mangel oder folgenreiche wiederholte Reibung, den eingetragenen Architect-Einstieg (`Choose a mode`) öffnen und `02_protocol/impacts-method.md#reviewed-correction` anwenden.
