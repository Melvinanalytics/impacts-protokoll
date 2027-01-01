---
type: case
protocol: v0.14.0
id: case:review-case-001
process_revision: git-tree:0000000000000000000000000000000000000000
# predecessor: cases/review-case-old/CONTEXT.md
attempts:
  - step_ref: step:check
    number: 1
    status: completed
    status_since: "2026-01-05T08:30:00+01:00"
    read:
      - input: material/request.md
        path: records/review-case-001/request.md
        revision: git-commit:0000000000000000000000000000000000000000
        sha256: sha256:0000000000000000000000000000000000000000000000000000000000000000
      - input: material/request-provenance.md
        path: records/review-case-001/request-provenance.md
        revision: git-commit:0000000000000000000000000000000000000000
        sha256: sha256:0000000000000000000000000000000000000000000000000000000000000000
    selected_route: passed
    written:
      - path: cases/review-case-001/check/001/output/check-report.md
        sha256: sha256:0000000000000000000000000000000000000000000000000000000000000000
      - path: cases/review-case-001/check/001/output/check-report-provenance.md
        sha256: sha256:0000000000000000000000000000000000000000000000000000000000000000
  - step_ref: step:decide
    number: 1
    status: waiting
    status_since: "2026-01-05T09:00:00+01:00"
    read:
      - input: material/check-report.md
        path: cases/review-case-001/check/001/output/check-report.md
        sha256: sha256:0000000000000000000000000000000000000000000000000000000000000000
      - input: material/check-report-provenance.md
        path: cases/review-case-001/check/001/output/check-report-provenance.md
        sha256: sha256:0000000000000000000000000000000000000000000000000000000000000000
    resume:
      trigger: "gate: human (approved | rejected)"
      continuation_ref: cases/review-case-001/decide/001/output/decision.md
      due: "2026-01-07T17:00:00+01:00"
---

<!-- Translation source: 02_protocol/templates/case.md; sha256: b80c6ba99eec8626913c1215bb93fe30642a996d8d2b0303a47ca3f5e7866bf3 -->

# Prüffall 001

Ein Core-Fall führt einen Gegenstand eines committeten Prozesses aus. `process_revision` kommt aus `git rev-parse HEAD:processes/<slug>`. Allein `attempts` besitzt den Ausführungszustand; es listet die Versuche, jeder mit seinem Ordner unter `<step>/<nnn>/`. Jeder Versuch verlangt `status_since` als Zeitpunkt mit Offset in Anführungszeichen und hält fest, seit wann der Versuch seinen aktuellen Status hat: vom Harness beim Übergang gesetzt oder aus einer im Versuchsordner aufbewahrten Quelle nachgetragen. Eine Commit-Zeit hält nur die Dateiänderung fest, nicht den Statusbeginn. Beispielwerte ersetzen.

## Gegenstand

Wofür sein Ergebnis geschuldet ist, nach der Gegenstands-Schnittregel (`02_protocol/impacts-architect/references/zuschnitt.md#process`). Vorhandenen Geschäftsrecord über seine lokale Heimat oder Quellsystem-Referenz verlinken. Seine Stufe bleibt in diesem Record.

## Fortschritt

Position, Status und Ergebniserreichung nach `02_protocol/binding.md#case-progress` an der im Arbeitsbereich festgehaltenen Protokollquelle und Revision ableiten.

Verwendbare Ergebnisse, noch begrenzte Entwürfe, fehlende Evidenz oder Entscheidung, zuständigen Menschen und nächste erlaubte Arbeit mit Links auf ihre Dateien erklären. Ein vorbereiteter Entwurf bedeutet weder Versand noch Freigabe. Ein `waiting`-Versuch mit seiner erklärten Fortsetzung erhält verwendbare Vorbereitung, während die erforderliche Entscheidung oder Evidenz offen ist. Sein Ereignis, die nächste Prüfung in `resume.due` und die zuständige Nachverfolgung nach Waits (`02_protocol/binding.md#waits`) erhalten, einschließlich der Übergangstabelle für Fristablauf. Ein Ereignis allein erlaubt keinen Übergang.

## Reibung

Lief die Arbeit reibungslos, oder drängte Reibung den Agenten aus dem Protokoll? Beobachtung und gebundene Revision hier festhalten; Einordnung und Korrektur folgen `02_protocol/impacts-method.md#reviewed-correction`.
