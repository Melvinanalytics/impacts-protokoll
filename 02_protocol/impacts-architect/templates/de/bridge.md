<!-- Translation source: 02_protocol/impacts-architect/templates/bridge.md; sha256: fe77b228e5d61e4884626fcb7768bb680384728df42b8963d55ca1dcdf5d66ad -->

# Realitäts- und Leistungsstücklisten-Brücke: <Ergebnis>

Diese Seite hilft bei unklarem Ergebnis oder offenen Voraussetzungen. Bei den zugehörigen Belegen ablegen. Bei einer bekannten Aufgabe direkt die Arbeitsanweisung schreiben. Für eine detaillierte Aufnahme des heutigen Ablaufs dient [ist-prozess.md](ist-prozess.md).

Zu jeder Aussage Quelle und Evidenzstand festhalten (`verified`, `reported`, `hypothesis`, `open`). Unbenutzte Beispiele entfernen.

## 1. Ergebnisgrenze

- Wer schuldet wem was, ab welchem Ereignis und mit welchen möglichen Enden?
- Was prüft der Empfänger und was muss geschützt bleiben?
- Wer ist bei einem Geschäft auf wen angewiesen? Was prüft der Kunde? Woran erkennt der Kunde die Erfüllung, wenn ein Auftrag zustande kommt? Falls eine individuelle Offerte nötig ist, welche Entscheidung ermöglicht sie?

## 2. Leistungsstückliste

Jeden Bestandteil (`C#`) und jede Verbindung (`J#`) bis zur nötigen Arbeit und Quelle zurückverfolgen. Fallwerte im Fall belassen. Gemeinsame Regeln an ihrer Quelle verlinken. Siehe `02_protocol/impacts-method.md#leistungsstückliste`.

| ID | Lieferbestandteil oder Beziehung | Feste Regel oder Spielraum | Falleingabe, Zuständigkeit und Quelle | Arbeit und Prüfung | Evidenz |
|---|---|---|---|---|---|
| C1 | `<Bestandteil>` | `<anwendbarer Standard>` | `<Quellstand und Zugriff>` | `<Bearbeitung und Prüfung>` | `open` |
| C2 | `<Bestandteil>` | `<Präferenz und Geltungsbereich>` | `<Anfrage oder Entscheidung>` | `<zulässige Abweichung und Prüfung>` | `open` |
| J1 | `<was zwischen C1 und C2 übereinstimmen muss>` | `<Regel>` | `<gemeinsamer Wert oder fehlende Entscheidung>` | `<Abgleich und Folge>` | `open` |

Für jede Lücke die betroffene Nutzung und die nötige Klärung benennen. Welche unabhängige Arbeit kann weitergehen?

## 3. Heutiger Ablauf und Änderungsvorschlag

| Tätigkeit | Dient | Beobachtung, Quelle und Evidenzstand | Vorschlag und alternative Erklärung | Ziel |
|---|---|---|---|---|
| A1 | C1 | `<Arbeit, Wartezeit oder Nacharbeit>` | `<was bleiben oder sich ändern soll und warum>` | `<Abschnitt oder Prozess>` |
| A2 | `<noch unklar>` | `<mögliche Doppelarbeit>` | `<vor dem Streichen Nutzer und Pflichten prüfen>` | `open` |

Vorgeschlagene Kürzungen nach `02_protocol/impacts-method.md#minimize` prüfen. Beschlossene Streichungen als `entfaellt` festhalten. Für ein wiederkehrendes Ergebnis kann direkt eine einfache Pipeline entstehen. Die Arbeitsanweisung direkt am gewählten Ort entwerfen.
