# Kumulative Buchfreischaltung — Freigabecheck

Stand: 2027-01-01. Herstellerbestätigung vom 01.01.2027, 18:29 Uhr.

- Anwendung noch nicht bereitgestellt. Patch basiert exakt auf dem aktuell von Railway bereitgestellten Commit 3be78f7800be387720e4d84a10891f0eda5a15b4. GitHub-Upload wurde abgelehnt; keine Änderung des laufenden Branches.
- Keine Änderung am bisherigen Stripe-Signatur-, Preis-, Zahlungs-, Mengen- und Erstattungscheck.
- Neue SQLite-Tabelle `book_enrollment_receipts` auf dem vorhandenen persistenten Volume; alte `fulfilled`-Zeilen bleiben erhalten.
- Vor Enrollment-POST wird der exakte Payload (Kontakt, Kurs, sortierte Modul-IDs) dauerhaft gespeichert. Ein 201-Ergebnis wird mit ID vor dem GET-Readback gespeichert. Bei Duplicate-422 ohne eindeutiges früheres 201 bleibt die ID ausdrücklich NULL; keine Zuordnung über geratenes GET.
- Kein PUT/PATCH/DELETE und kein Full-Access. Unbekannte 422-Fehler führen zu HTTP 503 für Wiederholung.
- Die konkrete Duplicate-Fehlermeldung wurde vom Support nicht wörtlich spezifiziert; nur eng definierte Meldungen werden anerkannt. Vor Freigabe mit echter API bestätigen.

## Lokale Tests

Im Verzeichnis `rainsoft-backend`:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -p test_book_fulfillment.py -v
```

16 Buchtests und zusätzlich 6 unveränderte UFO-Webhook-Tests bestanden. Darin enthalten: drei unterschiedliche Bücher im selben simulierten Leser, echte HMAC-Testsignatur, doppelte Zustellung, verlorene API-Antwort, falsche 422, 201 mit fehlgeschlagenem GET und Altbestände. Die Systeme.io-API und Stripe-Zahlungsdaten sind simuliert, keine realen Zahlungen.

## Noch notwendiger Live-Test (nicht ausgeführt)

Aus dem Kandidaten-Quellcode mit autorisierter Railway-CLI, vorhandener Systeme.io-API-Umgebung und ohne Änderung am laufenden Dienst:

```sh
railway run --project <project> --environment <environment> --service <service> -- python probe_cumulative_books.py --test-email <owner-controlled-fresh-alias> --confirm-test-enrollments
```

Dieses Skript erzeugt ausschließlich einen neuen separaten Testkontakt mit drei Testeinschreibungen und ihren Zugangsmails. Es führt keine Stripe-Zahlung aus und verwendet eine temporäre Testdatenbank. Nur einen zuvor unbenutzten Alias verwenden. Bei Fehler nicht blind neue IDs oder Adressen ausprobieren; genaue Ursache prüfen. Erst nach bestandener API-Probe und Öffnen aller drei Bücher im Test-Leserkonto (übrige Titel müssen gesperrt bleiben) den produktiv verbundenen Branch ändern. Keine kostenpflichtigen Ressourcen anlegen. Bestehende Kundenzugänge nicht bearbeiten oder löschen.
