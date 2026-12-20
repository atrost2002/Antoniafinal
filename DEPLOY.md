# Deployment: Website dauerhaft online (kostenlos)

Der Codespace stoppt nach 30 Min. Inaktivität und wird nach 30 Tagen gelöscht.
Für „jederzeit aufrufbar" deployen wir auf einen kostenlosen Hoster (z. B. **Render.com**).

## Variante A: Render.com (gratis, dauerhaft)

1. Auf **render.com** mit GitHub anmelden → **New +** → **Web Service** → Repo `atrost2002/Antoniafinal` wählen
2. Einstellungen:
   - **Root Directory:** `Rechnungsprüfungstool`
   - **Runtime:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python3 -m uvicorn app:app --host 0.0.0.0 --port $PORT`
3. **Environment Variables** (als Secret):
   - `RECHNUNGSTOOL_PASSWORD` = dein Passwort
   - `MISTRAL_API_KEY` = dein Mistral-Key (aus `~/.vibe/.env` im Codespace kopieren — niemals committen!)
4. Deploy → du bekommst eine feste URL `https://<name>.onrender.com` — jederzeit erreichbar, auch ohne Codespace

Hinweis: Render-Gratisinstanz schläft nach Inaktivität ein (erster Aufruf dauert dann ~30 s). SQLite-DB liegt im Container (bei Render ephemeral — für produktiv: Volume anlegen oder externe DB).

## Variante B: Codespace (nur solange aktiv)

- Codespace laufen lassen (stoppt nach 30 Min idle selbst)
- Port 8000 ist dank `.devcontainer/devcontainer.json` automatisch **public** → URL `https://<codespace>-8000.app.github.dev`
- Login: beliebiger Name + `RECHNUNGSTOOL_PASSWORD`

## Lokal

```bash
cd Rechnungsprüfungstool
pip install -r requirements.txt
RECHNUNGSTOOL_PASSWORD=... python3 -m uvicorn app:app --port 8000 --host 0.0.0.0
```
