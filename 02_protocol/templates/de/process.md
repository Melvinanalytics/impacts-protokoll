---
type: process
id: process:review-case
result:
  summary: Entschiedener Prüffall
  metric: Durchlaufzeit von Antrag bis Entscheidung
  acceptance:
    - Prüfbericht liegt vor
    - Entscheidung ist menschlich freigegeben
  achieved:  # optional: jedes Ende, das das Ergebnis erreicht; jedes andere Ende ist negativ
    - end:decided
entry_ref: step:check
---

<!-- Translation source: 02_protocol/templates/process.md; sha256: f786bc11aae4196e2a3f42f57265785120369faea7dc5ad03f4197f01539d7b5 -->

# Prüffall entscheiden

Der Core-Prozess ist die Wurzel: `processes/<slug>/CONTEXT.md`; seine Schritte liegen unmittelbar unter `processes/<slug>/<NN-><step>/CONTEXT.md`. Er ist der vollständige Weg bis zum eingebetteten Ergebnis. `entry_ref` nennt den ersten Schritt; dessen „Ablauf“ nennt den Auslöser, der einen Fall öffnet. Die Routen stehen an den Schritten. Dieser Body trägt das Identify-Ergebnis der IMPACTS-Methode; er ist Kontext für Mensch und Harness, kein Schema. Beispielwerte ersetzen.

## Ergebnis und Geltungsbereich

Das Ergebnis, Empfänger, beabsichtigte Nutzung und Prozessgrenze in einem kompakten Abschnitt festhalten. `result.summary`, `metric` und jede `acceptance`-Bedingung beobachtbar machen. Angefragte, angebotene, vereinbarte und gelieferte Ergebnisse unterscheiden; ihre bestehenden Definitionen und Evidenz referenzieren. Hat das Ergebnis mehr als einen Bestandteil, die erforderlichen Bestandteile, Baugruppen und Verbindungen innerhalb der Abnahmegrenze dieses Prozesses gemäß `02_protocol/impacts-method.md#service-blueprint` nachvollziehbar machen, einschließlich der Schritte, die das jeweilige Teilergebnis einzeln oder gemeinsam erzeugen oder vollenden, sowie des konsumierenden Folgeschritts oder finalen Empfängers. Eine vorhandene vollständige Darstellung oder ein Verweis darauf genügt. Mehrere Bestandteile allein erfordern keine gesonderte Liste oder zusätzliche Baugruppe.

## Relevantes Umfeld

Empfänger, Beteiligte, Abhängigkeiten und Grenzen des Ergebnisses. Markt-, Nachfrage- oder Vermittlungsbeziehungen nur aufnehmen, wenn sie für die betrachtete Entscheidung relevant sind.

## Wertfluss

Wertobjekt und Empfänger; Kunde, Zahler und beteiligte Externe nur bei Relevanz. Jede geforderte Bedingung samt Urheber und Grundlage mit erzeugendem Job, Voraussetzungen und Abnahmenachweis verbinden. Für verbleibende Koordination die von ihr geregelte Abhängigkeit verlinken. Den Nachweis an seiner Quelle verlinken. Bei einem Produkt oder Service dessen zugesagten oder vereinbarten Umfang vom Ergebnis dieses Prozesses und tatsächlicher Erfüllung unterscheiden. Bestehende Definitionen und Records referenzieren; ungeklärte Abhängigkeiten als `open` mit nächster Aktion und Nutzungsgrenze kennzeichnen.

## Zielgröße und Leitplanken

Ein primäres Ziel und seine beobachtbare Abnahme. Qualität, Zeit und Kosten durch entschiedene Leitplanken, Schwellen und Abnahmegrenzen schützen.

## Kundenkontaktpunkte

Jeden Kundenkontaktpunkt dieses Prozesses mit seinem Grund nennen; sein Wert, `standard` oder `sacred`, wird einmal in `customer_touchpoint` des Schritts erklärt, der ihn enthält (`02_protocol/impacts-method.md#identify` bestimmt die Werte). Interne Human Gates stehen am Schritt.

## Automationsgrenze

Welche menschlichen Grenzen gelten, warum und wer darf sie ändern? Eingangsvarianz, Ergebnistoleranz, Schadenshöhe, Umkehrbarkeit und Entdeckbarkeit bestimmen die erlaubte Unterstützung. Gewohnte Arbeitsteilung von erforderlicher Autorität und tatsächlicher Verfügbarkeit unterscheiden; konkrete Beiträge stehen im jeweiligen Schritt.

## Weg zum Ergebnis

Welche Schritte welches erforderliche Teilergebnis oder welche Voraussetzung beitragen (auch wenn mehrere Schritte gemeinsam eine nutzbare Lieferung erzeugen), wie Voraussetzungen und Ausschlüsse beim konsumierenden Schritt geprüft werden und wie Erfolg, Ablehnung oder ein unvollständiger Fall endet beziehungsweise wartet. Jedes `end:<slug>`, das das Ergebnis erreicht, in `result.achieved` aufführen; jedes andere Ende ist ein negatives Ende. `entry_ref` und Schrittrouten bestimmen die Reihenfolge; optionale Felder `phase` und `owner` am Schritt dienen nur der Darstellung und der primären Ausführung, und diese Erklärung führt keine zweite Routentabelle. Unabhängige Prozesse übergeben belegte Ergebnisse zwischen getrennten Fällen, nicht durch prozessübergreifende Schrittrouten. Gegenstandsstufen stehen im Record nach `02_protocol/binding.md#record-writeback`; Fortschrittsgewichte gehören in die Analyse.

## Einrichtungsabschluss

Die Definitionseinrichtung ist abgeschlossen, wenn jede anwendbare erforderliche Bedingung im erklärten Geltungsbereich dieses Prozesses, einschließlich `acceptance`, erforderlicher Bestandteile, Baugruppen, Verbindungen, Pflichten und wesentlicher Voraussetzungen, zu verantwortlicher Arbeit/Prüfung oder einer belegten Voraussetzung mit Nutzungsgrenze zurückverfolgt ist. Bedingungen behalten ihre Rolle; nicht jede muss zur Ausgabe oder zu einem neuen Schritt werden. Bei fortdauernden Pflichten die innerhalb dieses Prozesses erforderliche Handlung oder Kontrolle und den fortdauernden Verantwortlichen belegen; siebenjährige Aufbewahrung erfordert keinen siebenjährigen aktiven Fall. Zum Abschluss gehört außerdem, dass `entry_ref` und jede Schrittroute eine Route `end:<slug>` erreichen kann, jede wesentliche Aussage Quelle und Evidenzstand trägt und jede ungeklärte Abhängigkeit nächste Aktion und Nutzungsgrenze nennt. Vor dem Kandidaten-Commit hier einen gestützten Pfad, eine fehlende oder widersprüchliche Voraussetzung und eine plausible unzulässige Schlussfolgerung festhalten und prüfen. Je Fall Voraussetzung und erwartetes Ergebnis festhalten. Die Prüfevidenz nach `02_protocol/impacts-method.md#maintain-agent-instructions` verlinken.
