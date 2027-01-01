<!-- Translation source: 02_protocol/impacts-architect/templates/bridge.md; sha256: 041b0e286d2086400719ca63157af83000239ed45a40841d483ccdde649e55d5 -->

# Realitäts- und Service-Blueprint-Brücke: <Ergebnis>

Diese Seite hilft bei unklarem Ergebnis oder offenen Voraussetzungen. Bei den zugehörigen Belegen ablegen. Bei einer bekannten Aufgabe direkt die Arbeitsanweisung schreiben. Für eine detaillierte Aufnahme des heutigen Ablaufs dient [as-is-process.md](as-is-process.md).

Zu jeder Aussage Quelle und Evidenzstand festhalten (`verified`, `reported`, `hypothesis`, `open`). Unbenutzte Beispiele entfernen.

## 1. Ergebnisgrenze

- Wer schuldet wem was, ab welchem Ereignis und mit welchen möglichen Enden?
- Was prüft der Empfänger, was würde seine Entscheidung oder seinen nächsten Schritt verbessern, und was muss geschützt bleiben?
- Wer ist bei einem Geschäft auf wen angewiesen? Was prüft der Kunde? Woran erkennt der Kunde die Erfüllung, wenn ein Auftrag zustande kommt? Falls eine individuelle Offerte nötig ist, welche Entscheidung ermöglicht sie?
- Wo eine relevante Alternative besteht, Wahl, Grund und etwa verschobene Last kurz benennen oder Optionen in dieser Tabelle gegenüberstellen:

| Option | Variierter Hebel | Empfängerwirkung und harte Bedingungen | Einordnung |
|---|---|---|---|
| Heutiger Weg | Ausgangsumfang und Kanal | Ausgangsergebnis; alle zwingenden Pflichten erfüllt (`reported`) | Ausgangswert `A` |
| Alternative | `<Umfang, Reihenfolge, Kanal oder verschobener Beitrag>` | `<Empfängernutzen oder verschobene Last; harte Bedingungen und Ausschlüsse prüfen>` | `<gewählt, zurückgestellt oder verworfen mit Grund>` |

## 2. Service-Blueprint

Jeden Bestandteil (`C#`) sowie jede Verbindung oder jeden Ausschluss (`J#`) bis zur nötigen Arbeit und Quelle zurückverfolgen. Fallwerte im Fall belassen. Gemeinsame Regeln an ihrer Quelle verlinken. Siehe `02_protocol/impacts-method.md#service-blueprint`.

| ID | Lieferbestandteil oder Beziehung | Feste Regel oder Spielraum | Falleingabe, Zuständigkeit und Quelle | Arbeit und Prüfung | Evidenz |
|---|---|---|---|---|---|
| C1 | Bepreiste Angebotspositionen | Katalogpreisregel v3 | Kundenanfrage und gültige Preisliste (`records/`, `foundations/`) | Positionssummen berechnen und Währung/Einheit prüfen | `open` |
| C2 | Lieferterminzusage | Standard-Lieferzeitregel oder Expressfenster | Verfügbares Kapazitätsfenster aus dem Betrieb (`records/`) | Frühestes machbares Fenster binden oder als Schätzung kennzeichnen | `open` |
| J1 | Verbindung und Ausschluss zwischen C1 und C2 | Umfangs- und Zuschlagsregel; Expresszuschlag ausgeschlossen bei Standardlieferzeit | Gemeinsame Mengen, Wunschtermin und Zuschlagsberechtigung | Prüfen, dass C1-Mengen zur C2-Kapazitätslast passen, und Expresszuschlag ausschließen, sofern kein Expressfenster gewählt ist | `open` |

Für jede Lücke die betroffene Nutzung und die nötige Klärung benennen. Welche unabhängige Arbeit kann weitergehen?

## 3. Heutiger Ablauf und Änderungsvorschlag

| Tätigkeit | Dient | Beobachtung, Quelle und Evidenzstand | Vorschlag und alternative Erklärung | Ziel |
|---|---|---|---|---|
| A1 | C1 | `<Arbeit, Wartezeit oder Nacharbeit>` | `<was bleiben oder sich ändern soll und warum>` | `<Abschnitt oder Prozess>` |
| A2 | `<noch unklar>` | `<mögliche Doppelarbeit>` | `<vor dem Streichen Nutzer und Pflichten prüfen>` | `open` |

Vorgeschlagene Kürzungen nach `02_protocol/impacts-method.md#minimize` prüfen und etwa verschobenen Aufwand, Prüfbedarf oder Wartezeit benennen. Eine vorgeschlagene Streichung als `removed` kennzeichnen und die Entscheidung des Regeleigentümers getrennt verlinken; `removed` selbst erteilt keine Befugnis. Für ein wiederkehrendes Ergebnis kann direkt eine einfache Pipeline entstehen. Die Arbeitsanweisung direkt am gewählten Ort entwerfen.
