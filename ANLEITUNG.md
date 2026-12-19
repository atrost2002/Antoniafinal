# Anleitung: Wieder in diesen Chat / dieses Projekt einsteigen

## 1. Codespace starten (Browser-Entwicklungsumgebung)

1. Browser öffnen: **https://github.com/atrost2002/Antoniafinal**
2. Oben rechts auf **Code** → Reiter **Codespaces** → **Create codespace on main**
   (alternativ: https://github.com/codespaces → dort das Repo wählen)
3. Warten, bis VS Code im Browser offen ist (1–2 Minuten)

## 2. Diesen Chat wieder aufnehmen

Im Terminal des Codespace:

```bash
vibe --resume cd94c1a3-d7e8-4dd6-5bc4-d15c7e2b7603
```

Dann **Trust folder** bestätigen. Damit ist dieser Chatverlauf (unsere Session) wieder da.

> Alternative: `vibe --continue` (nimmt die letzte Session in diesem Ordner — denselben Chat, solange du im selben Codespace/Ordner arbeitest).

Die Session-ID lautet: `cd94c1a3-d7e8-4dd6-5bc4-d15c7e2b7603`

## 3. App (Rechnungsprüfungstool) starten

```bash
cd Rechnungsprüfungstool
pip install -r requirements.txt
RECHNUNGSTOOL_PASSWORD=dein-passwort python3 -m uvicorn app:app --port 8000 --host 0.0.0.0
```

- Browser im Codespace: **http://localhost:8000** (Login: beliebiger Nutzername + das Passwort)
- Von außen: im Panel unten **Ports** → Port 8000 auf **Public** (Weltkugel) klicken → URL `https://<codespace-name>-8000.app.github.dev`
- Bei neuem Codespace wird Port 8000 dank `.devcontainer/devcontainer.json` automatisch public forwardet

## 4. Doku

- `logbuch.md` — kompletter Chatverlauf dieser Session (Markdown)
- `docs/superpowers/specs/2026-12-19-rechnungspruefungstool-design.md` — fachliche Spec (v2)
- `docs/superpowers/plans/2026-12-19-rechnungspruefungstool.md` — Implementierungsplan
- `Rechnungsprüfungstool/README.md` — App-Doku (Start, Env-Variablen, Ampel-Logik)

## 5. Weiterarbeiten

- Änderungen an Dateien → `git add -A && git commit -m "..." && git push` (landet in `main`)
- Größere Änderungen sauber über neuen Branch: `git checkout -b feature/<name>`
- Tests: `cd Rechnungsprüfungstool && python3 -m pytest tests/ -q`
