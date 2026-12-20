# Rechnungsprüfungstool

Web-App für die Rechnungsprüfung in der Insolvenzberatung: Projekte (Insolvenzverfahren)
mit Zahlläufen, Rechnungs-Upload (PDF/Bild, einzelne Dateien oder Sammel-PDF), automatische
KI-Extraktion aller Seiten (Mistral Vision), Ampel-Prüfung des Leistungsdatums
(rot/gelb/grün), taggenaue Abgrenzung des Rechnungsbetrags, Review durch den Berater
und Excel-Export pro Zahllauf.

## Start

```bash
cd Rechnungsprüfungstool
pip install -r requirements.txt
export RECHNUNGSTOOL_PASSWORD=dein-passwort   # sonst wird beim Start eines generiert (im Terminal angezeigt)
python3 -m uvicorn app:app --port 8000
```

Dann Browser: http://localhost:8000 (Login: beliebiger Nutzername + das Passwort).

**Von außen erreichbar (Codespaces):** Auf github.com/codespaces deinen Codespace öffnen,
Reiter **Ports**, Port 8000 auf **Public** stellen — dann ist die App über die
Port-URL mit dem Passwort erreichbar.

## Umgebungsvariablen

| Variable | Bedeutung |
|---|---|
| `RECHNUNGSTOOL_PASSWORD` | Passwort für den Basic-Auth-Zugang (Pflicht empfohlen; ohne wird eines generiert) |
| `MISTRAL_API_KEY` | Mistral-Key für die Rechnungs-Extraktion; fallback: `~/.vibe/.env` |
| `MISTRAL_VISION_MODEL` | Vision-Modell (Default: `mistral-large-latest`) |
| `RECHNUNGSTOOL_DB` | Pfad zur SQLite-Datei (Default: `rechnungspruefung.db` im App-Ordner) |

## Workflow

1. **Projekt anlegen** (Name, Datum Antragsstellung, optional Eröffnungsdatum)
2. **Zahllauf anlegen** (einzelne PDFs = 1 Datei pro Rechnung inkl. Anhänge, oder Sammel-PDF wird automatisch gesplittet)
3. **Rechnungen hochladen** — die KI liest alle Seiten inkl. Anhänge, Stempel und handschriftliche Notizen
4. **Übersicht + Review**: Ampel gruppiert (rot = Insolvenzforderung/nicht zahlen, gelb = Prüffall, grün = laufendes Verfahren); jede Rechnung bestätigen oder korrigieren
5. **Excel-Export** pro Zahllauf (alle Felder inkl. Abgrenzung)

## Ampel-Logik

Stichtag = Eröffnungsdatum (falls gesetzt), sonst Antragsstellung. „Heute" ist der jeweilige Prüftag.
- **grün**: Leistungsdatum/-zeitraum eindeutig im Zeitraum [Stichtag, heute]
- **rot**: Leistungsdatum/-zeitraum vor dem Stichtag (ggf. gemischt) → Insolvenzforderung, nicht zahlen; bei gemischtem Zeitraum wird der Betrag taggenau abgegrenzt (z. B. Antrag 09.10.2026, „Oktober 2026" → 8/31 Tage = Insolvenzforderung)
- **gelb**: nicht eindeutig zuordenbar (fehlende/widersprüchliche Angaben, Zukunft, KI unsicher) — mit konkretem KI-Hinweis

## Bekannte Grenzen

- KI-Extraktion bei reinen Bild-Scans: Datum nur per Vision; PDF-Markierung dann als farbige Notiz oben (kein Wort-Highlight); unsichere Fälle landen gelb zur manuellen Prüfung
- Duplikat-Erkennung: Datei-Hash ODER Rechnungsnummer ODER (Betrag + Leistungsdatum) — gleiche Rechnung mit abweichender Nummer UND abweichendem Betrag fällt nicht auf
- Ampel bezieht sich auf den jeweiligen Prüftag („heute“); Zukunftsdaten → gelb
- Single-User: ein Passwort für alle, kein Mehrbenutzer-Zugriff
- Große PDFs werden in Chargen à 10 Seiten an die KI gegeben
- Markierungen werden nur in der Anzeige gerendert, nie in der Datei gespeichert; beim Upload werden vorhandene Annotationen entfernt

## Tests

```bash
python3 -m pytest tests/ -v
```
