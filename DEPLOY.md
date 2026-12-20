# Deployment: Website dauerhaft online (kostenlos)

Der Codespace stoppt nach 30 Min. Inaktivität und wird nach 30 Tagen gelöscht.
Für „jederzeit aufrufbar" deployen wir auf einen kostenlosen Hoster (z. B. **Render.com**).

## Variante A: Render.com (gratis, dauerhaft) — Blueprint (1 Klick)

Im Repo liegt bereits `render.yaml` (Blueprint). So geht's:

1. Auf **render.com** mit GitHub anmelden → **New +** → **Blueprint** → Repo `atrost2002/Antoniafinal` wählen → **Apply**
2. Render legt automatisch den Web Service `rechnungspruefungstool` an (Root `Rechnungsprüfungstool`, Build `pip install -r requirements.txt`, Start `uvicorn app:app --port $PORT`, 1 GB Disk unter `/data` für die SQLite-DB)
3. **Einmalig Secret nachtragen:** Dashboard → Service → **Environment** → `MISTRAL_API_KEY` = dein Mistral-Key (aus `~/.vibe/.env` im Codespace kopieren — niemals committen! `RECHNUNGSTOOL_PASSWORD` ist schon gesetzt)
4. Deploy läuft → feste URL `https://rechnungspruefungstool.onrender.com` — jederzeit erreichbar, auch ohne Codespace

Manuelle Alternative (ohne Blueprint): **New +** → **Web Service** → Repo wählen, dann Root Directory `Rechnungsprüfungstool`, Build/Start wie oben, Env-Variablen `RECHNUNGSTOOL_PASSWORD`, `RECHNUNGSTOOL_DB=/data/rechnungspruefung.db`, Secret `MISTRAL_API_KEY`, Disk mounten unter `/data`.

Hinweis: Render-Gratisinstanz schläft nach Inaktivität ein (erster Aufruf dauert dann ~30 s). Die SQLite-DB liegt dank Disk auf `/data/rechnungspruefung.db` persistent; hochgeladene PDFs liegen im Container (ephemeral — Backup: `daten-sicherung.zip` im Repo).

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
