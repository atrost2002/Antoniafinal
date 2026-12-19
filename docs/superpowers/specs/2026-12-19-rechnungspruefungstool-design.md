# Design: Rechnungsprüfungstool (Insolvenzberatung) — v2

- **Datum:** 2026-12-19
- **Status:** v2 nach nachträglicher Anforderungsklärung; Spec zum Review
- **Projektordner:** `Rechnungsprüfungstool/`

## 1. Zweck

Lokale Web-App für die Insolvenzberatung. Pro **Projekt** (Insolvenzverfahren) werden
**Zahlläufe** angelegt; in einen Zahllauf werden Rechnungen als einzelne PDFs oder als
Sammel-PDF hochgeladen. Ein KI-Modell liest jede Rechnung (alle Seiten inkl. Anhänge)
aus, das Tool sortiert sie anhand des **Leistungsdatums/-zeitraums** per Ampel ein
(rot/gelb/grün), berechnet eine **taggenaue Abgrenzung des Rechnungsbetrags**, der
Berater reviewt jede Rechnung einzeln, und am Ende wird pro Zahllauf eine Excel-Datei
exportiert. Zahlläufe bleiben dauerhaft gespeichert und abrufbar (Nachvollziehbarkeit
im Verfahrensverlauf).

## 2. Domänenmodell

**Projekt → Zahllauf → Rechnung** (Hierarchie, 1:n:1).

- `projekt`: id, name, datum_antragsstellung (Pflicht), datum_eroeffnung (optional), created_at
- `zahllauf`: id, projekt_id (FK), name/bezeichnung, typ (einzelne_pdfs | sammel_pdf), created_at
- `rechnung`: id, zahllauf_id (FK), dateiname, seitenanzahl, upload_am,
  rechnungsnummer, rechnungsdatum, leistungsdatum_text (Originalangabe),
  leistungs_start, leistungs_ende, leistungstage_gesamt, leistungstage_vor_stichtag,
  gesamtbetrag, betrag_insolvenzforderung, betrag_zahhlbar, ampel (rot/gelb/gruen),
  ki_anmerkung, status (offen/bestaetigt/korrigiert/manuelle_pruefung),
  korrektur_json (nullable), reviewed_am

## 3. Funktionale Anforderungen

1. **Projektverwaltung:** Projekt anlegen mit Name, Datum Antragsstellung (Pflicht),
   optional Datum Eröffnung. Startseite = Projektliste.
2. **Zahlläufe:** Pro Projekt beliebig viele Zahlläufe anlegen (Name + Typ).
   Zahlläufe sind persistent und jederzeit wieder abrufbar.
3. **Upload:** Pro Zahllauf entweder mehrere einzelne PDFs (jede Datei = **eine**
   Rechnung inkl. Anhänge wie Lieferscheine/Mailanhänge) oder ein Sammel-PDF, das
   das Tool automatisch in Einzelrechnungen splittet (Rechnungsgrenzen erkennen).
4. **Automatische Extraktion (KI, alle Seiten):** Aus jedem PDF werden **alle Seiten**
   gescannt (inkl. Anhänge). Ausgelesen werden: Rechnungsnummer, Rechnungsdatum,
   Leistungsdatum/-zeitraum (Originaltext), Gesamtbetrag. Siehe Abschnitt 6.
5. **Automatische Prüfung:** Einordnung des Leistungsdatums/-zeitraums per Ampel
   (Abschnitt 4) + taggenaue Abgrenzung des Betrags (Abschnitt 5) + KI-Anmerkung.
6. **Übersicht vor der Review:** Pro Zahllauf gruppierte Übersicht: grün (eindeutig
   zuordenbar, im aktuellen Verfahrenszeitraum), gelb (zu prüfen/unsicher), rot
   (eindeutig Insolvenzforderung — darf nicht bezahlt werden).
7. **Review:** Gesamtliste aller Rechnungen eines Zahllaufs; jede Rechnung einzeln
   öffnen, KI-Werte **bestätigen** oder **korrigieren**; Status setzen.
8. **Export:** Excel (.xlsx) pro Zahllauf mit allen Feldern inkl. Abgrenzung, Ampel,
   KI-Anmerkung, Review-Status (Spalten siehe Abschnitt 7).
9. **Manuelle Nachfassung:** Nicht lesbare/widersprüchliche Dokumente → Status
   „manuelle Prüfung" (gelb), Berater trägt Werte von Hand ein.
10. **Zugangsschutz:** Die App ist über den freigegebenen Port des GitHub Codespaces
    von außen erreichbar (github.com/codespaces → Codespace → Ports). Zugriff nur mit
    Passwort (HTTP-Basic-Auth). Passwort aus Umgebungsvariable `RECHNUNGSTOOL_PASSWORD`;
    ohne gesetzte Variable wird beim Start einmalig ein Passwort generiert und im
    Terminal ausgegeben.

## 4. Ampel-Logik (vom aktuellen Tag aus)

Maßgeblicher Stichtag **S** = Eröffnungsdatum, falls gesetzt, sonst Antragsstellungsdatum.
Der **aktuelle Verfahrenszeitraum** = [S, heute]. "Heute" ist jeweils der Tag der Prüfung.

- **grün:** Leistungsdatum/-zeitraum eindeutig zuordenbar und vollständig in [S, heute]
  → eindeutig dem laufenden Verfahren zuordenbar.
- **rot:** Leistungsdatum/-zeitraum liegt nicht im Insolvenz-Zeitraum (komplett vor S,
  oder gemischter Zeitraum, der auch Tage vor S enthält) → eindeutige Insolvenzforderung,
  **darf nicht bezahlt werden**. Bei gemischtem Zeitraum bleibt die Rechnung rot, die
  Abgrenzung (Abschnitt 5) ist ein zusätzlicher Vorschlag.
- **gelb:** unsicher / nicht eindeutig zuordenbar (Prüffall): kein oder widersprüchliches
  Leistungsdatum, Datum in der Zukunft, KI unsicher, Widerspruch zwischen Rechnung und
  Anhang (z. B. Mail bestätigt abweichendes Lieferdatum). Jede gelbe Markierung enthält
  einen konkreten KI-Hinweis, worauf sich die Anmerkung/Einschätzung bezieht.

## 5. Taggenaue Abgrenzung des Rechnungsbetrags

Leistungszeitraum L wird in Kalendertage umgerechnet:
- Datumsspanne „TT.MM.JJJJ–TT.MM.JJJJ" → inkl. Endtag
- „Oktober 2026" → alle Kalendertage des Monats (31)
- Kalenderwoche → Mo–So; Quartal „Q4 2026" → 01.10.–31.12.2026; Jahr → 365/366 Tage
- Einzelleistung „am TT.MM.JJJJ" / „sofort" → 1 Tag

Berechnung mit Stichtag S:
- `n_gesamt` = Tage in L; `n_pre` = Tage in L, die **vor** S liegen; `n_im_zeitraum` = n_gesamt − n_pre
- `betrag_insolvenzforderung` = round(gesamtbetrag × n_pre / n_gesamt, 2) — darf nicht gezahlt werden
- `betrag_zahhlbar` = gesamtbetrag − betrag_insolvenzforderung (= gesamtbetrag × n_im_zeitraum / n_gesamt)

**Beispiel:** Antragstellung 09.10.2026, Leistungszeitraum 01.10.–31.10.2026 (n_gesamt = 31 Tage).
- Insolvenzforderung (vor S): 01.–08.10. = **8 Tage** → Betrag × 8/31 = `betrag_insolvenzforderung`
- Zahlbarer Anteil (im Verfahrenszeitraum ab S): 09.–31.10. = **23 Tage** → Betrag × 23/31 = `betrag_zahhlbar`
- Rechnung bleibt rot mit Abgrenzungsvorschlag (beide Beträge werden ausgewiesen).

## 6. Extraktionslogik (KI)

- **Alle Seiten** eines PDFs scannen (Rechnung + Anhänge wie Lieferscheine, Mails).
- Zuerst auf Seite 1 nach **Leistungsdatum/-zeitraum** suchen; gleichrangig:
  Lieferdatum, Zeitpunkt etc. (meint meist dasselbe).
- Steht „Lieferdatum entspricht Rechnungsdatum" → Rechnungsdatum = Leistungsdatum.
- **Stempel und handschriftliche Ergänzungen** mit auslesen (Vision-Modell).
- Leistungsnachweise: enthaltene Daten, die auf das Leistungsdatum rückschließen lassen, auswerten.
- **Widersprüche** zwischen Rechnung und Anhang (z. B. Anhang bestätigt abweichendes
  Lieferdatum) → Ampel gelb + KI-Anmerkung, die den Widerspruch konkret benennt.
- Ausgabe als strukturiertes JSON; unsichere Felder = null → „manuelle Prüfung".
- Mistral-API-Key aus Umgebung (`MISTRAL_API_KEY` / `~/.vibe/.env`), nie im Repo.

## 7. Excel-Export (pro Zahllauf, .xlsx via openpyxl)

Spalten: Rechnungsnr., Rechnungsdatum, Leistungsdatum (Originaltext), Leistungsstart,
Leistungsende, Leistungstage gesamt, Tage vor Stichtag, Gesamtbetrag,
Betrag Insolvenzforderung, Betrag zahlbar, Ampel, KI-Anmerkung, Review-Status,
Berater-Korrektur/Kommentar, Dateiname, Upload-Zeitpunkt.

## 8. Architektur

**FastAPI-Monolith + SQLite + Jinja2-Templates** (serverseitiges Rendering), lokal,
ohne Login. Alternativen (React-Frontend, Streamlit) verworfen: Overkill bzw. Export/
Korrektur umständlicher.

## 9. Projektstruktur

```
Rechnungsprüfungstool/
├── app.py            # FastAPI: Routen, Upload, Review, Export-Download
├── db.py             # SQLite: Schema + CRUD (projekt, zahllauf, rechnung)
├── extraction.py     # Mistral-Vision: alle Seiten scannen, JSON-Extraktion, Splitting
├── pruefung.py       # Ampel-Logik + taggenaue Abgrenzung + KI-Anmerkung
├── export.py         # Excel-Export (openpyxl)
├── templates/        # Jinja2: projektliste, projekt_detail, zahllauf_detail, review, upload
├── static/           # CSS
├── uploads/          # Originaldateien (git-ignored)
└── requirements.txt
```

## 10. Annahmen und Nicht-Ziele

- Betrieb lokal im Codespace (localhost), zusätzlich über den freigegebenen
  Codespaces-Port erreichbar — immer mit Passwortschutz (Abschnitt 3, Punkt 10).
  Keine Mehrbenutzerverwaltung, ein gemeinsames Passwort.
- Daten lokal (SQLite + `uploads/`); externe Übertragung nur der Dokumentseiten an die
  Mistral-API zur Extraktion.
- API-Keys bleiben in `~/.vibe/.env`, nicht im Repo.
- Zahlläufe und Rechnungen werden **nicht gelöscht**, nur ergänzt (Nachvollziehbarkeit).

## 11. Erfolgskriterien

- Projekt → Zahllauf anlegen, einzelne PDFs und Sammel-PDF hochladen (Sammel-PDF wird
  korrekt in Einzelrechnungen gesplittet).
- KI liest Rechnungsnr., Daten, Beträge aus allen Seiten inkl. Anhänge; Widersprüche
  werden gelb markiert mit konkretem Hinweis.
- Ampel + Abgrenzung stimmen mit Beispielrechnung (09.10.2026, „Oktober 2026") überein.
- Übersicht gruppiert grün/gelb/rot korrekt; Review erlaubt Bestätigen/Korrigieren.
- Excel-Export enthält alle Spalten und ist in Excel/LibreOffice öffnenbar.
- Zahlläufe bleiben nach Neustart der App abrufbar.
