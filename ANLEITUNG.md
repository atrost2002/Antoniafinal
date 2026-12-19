# Anleitung: Wieder in diesen Chat / dieses Projekt einsteigen

## 0. Kurzfassung

| Willst du … | Befehl / Weg |
|---|---|
| Diesen Chat wiederhaben | Terminal: `vibe --resume cd94c1a3-d7e8-4dd6-5bc4-d15c7e2b7603` |
| Die Website testen | Terminal: `cd Rechnungsprüfungstool && RECHNUNGSTOOL_PASSWORD=vibe-test-2026 python3 -m uvicorn app:app --port 8000 --host 0.0.0.0` |

**Wichtig:** Chat und Website sind getrennt — `vibe --resume` startet nur den Chat, die Website läuft nicht automatisch mit (Prozess wurde beim Codespace-Stop beendet).

## 1. Codespace starten (Browser-Entwicklungsumgebung)

1. Browser öffnen: **https://github.com/atrost2002/Antoniafinal**
2. Oben rechts auf **Code** → Reiter **Codespaces** → **Create codespace on main**
   (alternativ: https://github.com/codespaces → dort das Repo wählen)
3. Warten, bis VS Code im Browser offen ist (1–2 Minuten)

**Terminal öffnen:** unten auf **Terminal** → **New Terminal** (oder ☰ → Terminal → New Terminal). Es wird keine Datei dafür gebraucht.

**Anmeldung:** Nur beim ersten Mal nötig. Danach bleibt der Mistral-Key in `~/.vibe/.env` im Codespace gespeichert — auch nach Pausieren. Nur ein gelöschter Codespace erfordert erneutes Login.

## 2. Diesen Chat wieder aufnehmen

Im Terminal:

```bash
vibe --resume cd94c1a3-d7e8-4dd6-5bc4-d15c7e2b7603
```

Dann **Trust folder** bestätigen. Session-ID: `cd94c1a3-d7e8-4dd6-5bc4-d15c7e2b7603`
(Alternative: `vibe --continue` — nimmt die letzte Session in diesem Ordner.)

## 3. Website (Rechnungsprüfungstool) starten

```bash
cd Rechnungsprüfungstool
pip install -r requirements.txt
RECHNUNGSTOOL_PASSWORD=vibe-test-2026 python3 -m uvicorn app:app --port 8000 --host 0.0.0.0
```

- Browser im Codespace: **http://localhost:8000**
- **Login:** Benutzername beliebig (z. B. `berater`), Passwort: `vibe-test-2026`
- Von außen: Panel unten **Ports** → Port 8000 auf **Public** (Weltkugel) → `https://<codespace-name>-8000.app.github.dev`
- Bei neuem Codespace wird Port 8000 dank `.devcontainer/devcontainer.json` automatisch public forwardet
- KI-Extraktion (Mistral) funktioniert automatisch — Key kommt aus `~/.vibe/.env`, du musst nichts weiter eingeben

## 4. Doku

- `logbuch.md` — kompletter Chatverlauf dieser Session (Markdown)
- `docs/superpowers/specs/2026-12-19-rechnungspruefungstool-design.md` — fachliche Spec (v2)
- `docs/superpowers/plans/2026-12-19-rechnungspruefungstool.md` — Implementierungsplan
- `Rechnungsprüfungstool/README.md` — App-Doku (Start, Env-Variablen, Ampel-Logik)

## 5. Weiterarbeiten

- Änderungen: `git add -A && git commit -m "..." && git push` (landet in `main`)
- Größere Änderungen: `git checkout -b feature/<name>`


- Tests: `cd Rechnungsprüfungstool && python3 -m pytest tests/ -q`
