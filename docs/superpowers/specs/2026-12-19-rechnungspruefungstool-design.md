# Design: Rechnungsprüfungstool (Insolvenzberatung)

- **Datum:** 2026-12-19
- **Status:** Von Nutzer freigegeben (Design-Review am 2026-12-19), Spec zum Review
- **Projektordner:** `Rechnungsprüfungstool/`

## 1. Zweck

Lokale Web-App für die Insolvenzberatung: Pro Projekt (Insolvenzverfahren) werden
Rechnungen (PDF oder Bild) hochgeladen. Ein KI-Modell liest die Rechnungsdaten aus,
das Tool sortiert jede Rechnung anhand ihres **Leistungsdatums** in Zeiträume ein
(Ampel rot/gelb/grün), der Berater geht jede Rechnung einzeln durch, bestätigt oder
korrigiert die KI-Vorschläge, und am Ende wird alles als Excel-Datei exportiert.

## 2. Funktionale Anforderungen

1. **Projektverwaltung:** Projekt anlegen mit Name, Datum der Insolvenzantragsstellung
   (Pflicht) und optional Datum der Verfahrenseröffnung. Projektliste als Startseite.
2. **Upload:** Pro Projekt können eine oder mehrere Rechnungen als PDF oder Bild
   hochgeladen werden (Mehrfachauswahl möglich).
3. **Automatische Extraktion (KI):** Aus jedem Dokument werden ausgelesen:
   Rechnungsnummer, Rechnungsdatum, Leistungsdatum, Gesamtbetrag, abgegrenzter Betrag
   (falls vorhanden). Ausgabe als strukturiertes JSON.
4. **Automatische Prüfung:** Einordnung des Leistungsdatums in einen von drei Zeiträumen
   und Vergabe einer Ampel:
   - **rot:** Leistungsdatum vor dem Tag der Antragsstellung (anfechtungsrelevant)
   - **gelb:** Leistungsdatum zwischen Antragsstellung und Eröffnung (kritisch zu prüfen)
   - **grün:** Leistungsdatum ab Eröffnung
   - Ist kein Eröffnungsdatum hinterlegt, entfällt die gelbe Stufe (Grenze nur am Antragstag).
   - Pro Rechnung wird eine kurze KI-Anmerkung erzeugt (z. B. „Leistungsdatum liegt 14 Tage
     vor Antragstellung — Anfechtungsrisiko prüfen").
5. **Review (manueller Durchlauf):** Gesamtliste aller Rechnungen eines Projekts
   („Zahlungslauf") mit Ampel und KI-Anmerkung. Jede Rechnung kann einzeln geöffnet,
   vom Berater **bestätigt** oder **korrigiert** werden (Korrektur der extrahierten
   Felder). Status pro Rechnung: `offen` → `bestätigt` / `korrigiert`.
6. **Export:** Excel-Datei (.xlsx) pro Projekt mit einer Zeile pro Rechnung:
   Rechnungsnummer, Rechnungsdatum, Leistungsdatum, Gesamtbetrag, abgegrenzter Betrag,
   Zeitraum, Ampel, KI-Anmerkung, Review-Status, ggf. Berater-Korrektur.
7. **Manuelle Nachfassung:** Dokumente, die die KI nicht lesen kann, erhalten den
   Status „manuelle Prüfung"; der Berater trägt die Werte von Hand ein.

## 3. Datenmodell (SQLite)

- `projekt`: id, name, datum_antragsstellung (DATE, Pflicht), datum_eroeffnung (DATE, optional), created_at
- `rechnung`: id, projekt_id (FK), dateiname, upload_am, rechnungsnummer, rechnungsdatum,
  leistungsdatum, gesamtbetrag, abgegrenzter_betrag, zeitraum (rot/gelb/gruen), ampel,
  ki_anmerkung, status (offen/bestaetigt/korrigiert/manuelle_pruefung), korrektur_json (nullable), reviewed_am

## 4. Architektur

**Ansatz A (gewählt):** FastAPI-Monolith, serverseitiges Rendering mit Jinja2-Templates,
SQLite als Datei-Datenbank. Eine App, ein Repo, lokaler Betrieb ohne Login.

Abgelehnte Alternativen: FastAPI + React (Overkill für den Review-Workflow),
Streamlit/Gradio (Export und Korrektur-Tabelle umständlicher).

## 5. Workflow

Projekt anlegen → Rechnungen hochladen (Mehrfach-Upload) → automatische Extraktion
(Mistral Vision, JSON-Schema) → automatische Zeitraum-Prüfung + Ampel + Anmerkung →
Review-Ansicht: Berater bestätigt/korrigiert jede Rechnung einzeln → Excel-Export.

## 6. Extraktion (KI)

- Mistral Vision liest die erste Seite eines PDFs bzw. das Bild.
- Prompt fordert strikt strukturiertes JSON gemäß festem Schema (Felder siehe Datenmodell).
- Unsichere/fehlende Felder werden als `null` markiert und landen im Review als
  „manuelle Prüfung".
- Der Mistral-API-Key wird aus der Umgebung gelesen (bestehende Vibe-Konfiguration
  `~/.vibe/.env` bzw. Umgebungsvariable `MISTRAL_API_KEY`) und niemals ins Repo geschrieben.

## 7. Projektstruktur

```
Rechnungsprüfungstool/
├── app.py            # FastAPI-App, Routen, Upload, Review, Export-Download
├── db.py             # SQLite-Zugriff, Schema, CRUD
├── extraction.py     # Mistral-Vision-Aufruf, JSON-Extraktion
├── pruefung.py       # Zeitraum-/Ampel-Logik, KI-Anmerkung
├── export.py         # Excel-Export (openpyxl)
├── templates/        # Jinja2: projektliste, projekt_detail, review, upload
├── static/           # CSS
├── uploads/          # hochgeladene Originaldateien (git-ignored)
└── requirements.txt
```

## 8. Annahmen und Nicht-Ziele

- Nur lokaler Betrieb (localhost), **kein Login**, keine Mehrbenutzerfähigkeit.
- Alle Daten bleiben lokal (SQLite + `uploads/`); nichts wird an externe Server gesendet
  außer der Dokumenten-Auszug an die Mistral-API zur Extraktion.
- Kein öffentliches Deployment in dieser Version.
- API-Keys und Secrets bleiben in `~/.vibe/.env` und werden nicht committet.
- Excel-Export via `openpyxl`; PDF-Uploads werden seitenweise an die Vision-API gegeben.

## 9. Erfolgskriterien

- Projekt anlegen, Rechnungen hochladen, KI-Werte erscheinen korrekt in der Review-Tabelle.
- Ampel und Zeitraum stimmen mit den Projektdaten (Antrag/Eröffnung) überein.
- Berater kann pro Rechnung Werte korrigieren und Status setzen.
- Excel-Export enthält alle geforderten Spalten und ist in Excel/LibreOffice öffnenbar.
