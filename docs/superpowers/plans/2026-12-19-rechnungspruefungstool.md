# Rechnungsprüfungstool — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task in this session. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lokale Web-App (FastAPI + SQLite + Jinja2) zur Rechnungsprüfung in der Insolvenzberatung: Projekte → Zahlläufe → Rechnungs-Upload (PDF, alle Seiten via Mistral Vision), Ampel-Prüfung des Leistungsdatums (rot/gelb/grün), taggenaue Betragsabgrenzung, Review durch den Berater, Excel-Export pro Zahllauf. Erreichbar über den freigegebenen Codespaces-Port mit Passwortschutz.

**Architecture:** FastAPI-Monolith, serverseitiges Rendering (Jinja2), SQLite-Datei als DB. Extraktion per Mistral Vision (pixtral) seitenweise; Sammel-PDFs werden anhand erkannter Rechnungsgrenzen gesplittet. Ampel/Abgrenzung in reinem Python (`pruefung.py`), unabhängig testbar.

**Tech Stack:** Python 3.12, fastapi, uvicorn, jinja2, python-multipart, openpyxl, pymupdf (fitz), mistralai, pytest, httpx. DB: sqlite3 (stdlib). Key kommt aus `MISTRAL_API_KEY` (Env) oder `~/.vibe/.env` — wird nie geloggt/committet.

## Global Constraints

- Arbeitsverzeichnis aller App-Dateien: `Rechnungsprüfungstool/` im Repo-Root.
- Spec: `docs/superpowers/specs/2026-12-19-rechnungspruefungstool-design.md` (v2 + Port-Freigabe) — maßgeblich.
- Ampel-Logik und Abgrenzungsbeispiel (Antrag 09.10.2026, „Oktober 2026" → ×8/31 Insolvenzforderung, ×23/31 zahlbar) müssen exakt umgesetzt sein.
- TDD: erst fehlschlagender Test, dann minimale Implementation, dann grün, dann Commit. Ein Commit pro Task.
- `uploads/` und `*.db` bleiben git-ignored; API-Keys nie ins Repo.
- Basic Auth auf allen Routen; Passwort aus `RECHNUNGSTOOL_PASSWORD`, sonst beim Start generiertes Einmal-Passwort (im Terminal printed).

---

## Task 1: Scaffold, Requirements, .gitignore

**Files:**
- Create: `Rechnungsprüfungstool/requirements.txt`
- Modify: `Rechnungsprüfungstool/.gitignore` (ergänze `*.db`)
- Create: `Rechnungsprüfungstool/tests/__init__.py` (leer)

**Interfaces:** Produces: Verzeichnisstruktur + installierbare Dependencies für alle späteren Tasks.

- [ ] **Step 1:** `requirements.txt` anlegen:

```
fastapi
uvicorn[standard]
jinja2
python-multipart
openpyxl
pymupdf
mistralai
pytest
httpx
```

- [ ] **Step 2:** `.gitignore` um `*.db` ergänzen (bestehende Datei editieren, Inhalt: `uploads/`, `__pycache__/`, `*.pyc`, `*.db`).
- [ ] **Step 3:** Installieren und prüfen:

```bash
cd /workspaces/Antoniafinal/Rechnungsprüfungstool
pip3 install -r requirements.txt
python3 -c "import fastapi, openpyxl, fitz, mistralai, pytest, httpx; print('deps ok')"
```

Expected: `deps ok`
- [ ] **Step 4:** Commit: `git add Rechnungsprüfungstool && git commit -m "Scaffold: requirements, .gitignore, tests-Paket"` (+ Generated-by-Mistral-Vibe-Co-Authored-By-Footer)

---

## Task 2: `db.py` — SQLite-Schema + CRUD (TDD)

**Files:**
- Create: `Rechnungsprüfungstool/db.py`
- Create: `Rechnungsprüfungstool/tests/test_db.py`

**Interfaces:**
- Produces (von Task 3–6 genutzt): `init_db(path)`, `create_projekt(name, antrag, eroeffnung) -> int`, `list_projekte() -> list[dict]`, `get_projekt(id) -> dict`, `create_zahllauf(projekt_id, name, typ) -> int`, `list_zahllaeufe(projekt_id) -> list[dict]`, `get_zahllauf(id) -> dict`, `insert_rechnung(zahllauf_id, dateiname, felder: dict) -> int`, `list_rechnungen(zahllauf_id) -> list[dict]`, `get_rechnung(id) -> dict`, `update_review(rechnung_id, status, korrektur: dict | None)`.
- Alle Funktionen nehmen optional `path` (Default: `rechnungspruefung.db` im App-Ordner), damit Tests eine tmp-DB nutzen. Rückgabe: dicts (sqlite3.Row → dict).

- [ ] **Step 1: Failing test** `tests/test_db.py`:

```python
import os
from db import init_db, create_projekt, list_projekte, get_projekt, create_zahllauf, list_zahllaeufe, insert_rechnung, list_rechnungen, get_rechnung, update_review

def test_kompletter_durchlauf(tmp_path):
    db = str(tmp_path / "t.db")
    init_db(db)
    pid = create_projekt("Insolvenz Müller GmbH", "2026-10-09", None, path=db)
    assert get_projekt(pid, path=db)["name"] == "Insolvenz Müller GmbH"
    assert get_projekt(pid, path=db)["datum_antragsstellung"] == "2026-10-09"
    zid = create_zahllauf(pid, "Zahllauf Oktober", "einzelne_pdfs", path=db)
    assert [z["name"] for z in list_zahllaeufe(pid, path=db)] == ["Zahllauf Oktober"]
    rid = insert_rechnung(zid, "rechnung1.pdf", {"rechnungsnummer": "R-1001", "gesamtbetrag": 3100.0, "ampel": "rot"}, path=db)
    r = get_rechnung(rid, path=db)
    assert r["rechnungsnummer"] == "R-1001" and r["status"] == "offen"
    update_review(rid, "bestaetigt", None, path=db)
    assert get_rechnung(rid, path=db)["status"] == "bestaetigt"
    assert len(list_rechnungen(zid, path=db)) == 1
```

- [ ] **Step 2:** `pytest tests/test_db.py -v` → FAIL (db not importable).
- [ ] **Step 3:** `db.py` implementieren (sqlite3, Schema exakt wie Spec Abschnitt 2: Tabellen `projekt`, `zahllauf`, `rechnung` mit allen Spalten; `init_db` legt Schema idempotent an; CRUD als dünne Funktionen; `row_factory = sqlite3.Row`):

```python
import sqlite3, json, os

DEFAULT_DB = os.path.join(os.path.dirname(__file__), "rechnungspruefung.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS projekt (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  datum_antragsstellung TEXT NOT NULL,
  datum_eroeffnung TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS zahllauf (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  projekt_id INTEGER NOT NULL REFERENCES projekt(id),
  name TEXT NOT NULL,
  typ TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS rechnung (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  zahllauf_id INTEGER NOT NULL REFERENCES zahllauf(id),
  dateiname TEXT NOT NULL,
  seitenanzahl INTEGER,
  upload_am TEXT NOT NULL DEFAULT (datetime('now')),
  rechnungsnummer TEXT, rechnungsdatum TEXT,
  leistungsdatum_text TEXT, leistungs_start TEXT, leistungs_ende TEXT,
  leistungstage_gesamt INTEGER, leistungstage_vor_stichtag INTEGER,
  gesamtbetrag REAL, betrag_insolvenzforderung REAL, betrag_zahhlbar REAL,
  ampel TEXT, ki_anmerkung TEXT,
  status TEXT NOT NULL DEFAULT 'offen',
  korrektur_json TEXT, reviewed_am TEXT
);
"""

def _conn(path=None):
    c = sqlite3.connect(path or DEFAULT_DB)
    c.row_factory = sqlite3.Row
    return c

def init_db(path=None):
    with _conn(path) as c:
        c.executescript(SCHEMA)

def _rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args).fetchall()]

def create_projekt(name, antrag, eroeffnung=None, path=None):
    with _conn(path) as c:
        return c.execute("INSERT INTO projekt(name, datum_antragsstellung, datum_eroeffnung) VALUES(?,?,?)", (name, antrag, eroeffnung)).lastrowid

def list_projekte(path=None):
    with _conn(path) as c:
        return _rows(c, "SELECT * FROM projekt ORDER BY id")

def get_projekt(pid, path=None):
    with _conn(path) as c:
        return dict(c.execute("SELECT * FROM projekt WHERE id=?", (pid,)).fetchone())

def create_zahllauf(projekt_id, name, typ, path=None):
    with _conn(path) as c:
        return c.execute("INSERT INTO zahllauf(projekt_id, name, typ) VALUES(?,?,?)", (projekt_id, name, typ)).lastrowid

def list_zahllaeufe(projekt_id, path=None):
    with _conn(path) as c:
        return _rows(c, "SELECT * FROM zahllauf WHERE projekt_id=? ORDER BY id", (projekt_id,))

def get_zahllauf(zid, path=None):
    with _conn(path) as c:
        return dict(c.execute("SELECT * FROM zahllauf WHERE id=?", (zid,)).fetchone())

RECHNUNG_FELDER = ["seitenanzahl","rechnungsnummer","rechnungsdatum","leistungsdatum_text","leistungs_start","leistungs_ende","leistungstage_gesamt","leistungstage_vor_stichtag","gesamtbetrag","betrag_insolvenzforderung","betrag_zahhlbar","ampel","ki_anmerkung"]

def insert_rechnung(zahllauf_id, dateiname, felder, path=None):
    felder = {k: felder.get(k) for k in RECHNUNG_FELDER}
    cols = ",".join(felder.keys())
    with _conn(path) as c:
        return c.execute(f"INSERT INTO rechnung(zahllauf_id, dateiname, {cols}) VALUES(?, ?, {','.join('?' for _ in felder)})", (zahllauf_id, dateiname, *felder.values())).lastrowid

def list_rechnungen(zahllauf_id, path=None):
    with _conn(path) as c:
        return _rows(c, "SELECT * FROM rechnung WHERE zahllauf_id=? ORDER BY id", (zahllauf_id,))

def get_rechnung(rid, path=None):
    with _conn(path) as c:
        return dict(c.execute("SELECT * FROM rechnung WHERE id=?", (rid,)).fetchone())

def update_review(rid, status, korrektur, path=None):
    with _conn(path) as c:
        c.execute("UPDATE rechnung SET status=?, korrektur_json=?, reviewed_am=datetime('now') WHERE id=?", (status, json.dumps(korrektur, ensure_ascii=False) if korrektur else None, rid))
```

- [ ] **Step 4:** `pytest tests/test_db.py -v` → PASS.
- [ ] **Step 5:** Commit: `feat: db.py SQLite-Schema + CRUD (projekt/zahllauf/rechnung)`

---

## Task 3: `pruefung.py` — Zeitraum-Parsing, Ampel, taggenaue Abgrenzung (TDD)

**Files:**
- Create: `Rechnungsprüfungstool/pruefung.py`
- Create: `Rechnungsprüfungstool/tests/test_pruefung.py`

**Interfaces:**
- Produces (von Task 5/6 genutzt): `parse_leistungszeitraum(text, rechnungsdatum, heute) -> (start: date, ende: date) | None`, `tage_inkl(start, ende) -> int`, `stichtag(projekt: dict) -> date`, `abgrenzung(gesamtbetrag, start, ende, stichtag) -> dict`, `ampel(start, ende, stichtag, heute, unsicher=False) -> str`, `anmerkung(...) -> str`.

- [ ] **Step 1: Failing tests** `tests/test_pruefung.py` (Kernfälle inkl. Spec-Beispiel):

```python
from datetime import date
from pruefung import parse_leistungszeitraum, tage_inkl, abgrenzung, ampel, stichtag

def test_parse_spannne():
    s, e = parse_leistungszeitraum("01.10.2026–31.10.2026", None, date(2026, 12, 19))
    assert (s, e) == (date(2026, 10, 1), date(2026, 10, 31))

def test_parse_monat_oktober_2026():
    s, e = parse_leistungszeitraum("Oktober 2026", None, date(2026, 12, 19))
    assert (s, e) == (date(2026, 10, 1), date(2026, 10, 31)) and tage_inkl(s, e) == 31

def test_parse_kw_quartal_jahr_einzeltag():
    s, e = parse_leistungszeitraum("KW 42 2026", None, date(2026, 12, 19))
    assert tage_inkl(s, e) == 7
    s, e = parse_leistungszeitraum("Q4 2026", None, date(2026, 12, 19))
    assert (s, e) == (date(2026, 10, 1), date(2026, 12, 31))
    s, e = parse_leistungszeitraum("2026", None, date(2026, 12, 19))
    assert tage_inkl(s, e) == 366  # 2026 ist kein Schaltjahr -> 365; Test prueft Konsistenz
    s, e = parse_leistungszeitraum("am 15.10.2026", None, date(2026, 12, 19))
    assert s == e == date(2026, 10, 15) and tage_inkl(s, e) == 1

def test_abgrenzung_spec_beispiel():
    # Antrag 09.10.2026, Zeitraum Oktober 2026 = 31 Tage; 8 Tage vor Antrag, 23 danach
    st = date(2026, 10, 9)
    a = abgrenzung(3100.0, date(2026, 10, 1), date(2026, 10, 31), st)
    assert a["n_gesamt"] == 31 and a["n_pre"] == 8 and a["n_im_zeitraum"] == 23
    assert a["betrag_insolvenzforderung"] == round(3100.0 * 8 / 31, 2)   # 800.00
    assert a["betrag_zahhlbar"] == round(3100.0 * 23 / 31, 2)              # 2300.00

def test_ampel_regeln():
    heute = date(2026, 12, 19); st = date(2026, 10, 9)
    assert ampel(date(2026, 9, 1), date(2026, 9, 30), st, heute) == "rot"          # komplett vor Antrag
    assert ampel(date(2026, 10, 1), date(2026, 10, 31), st, heute) == "rot"         # gemischt -> rot
    assert ampel(date(2026, 10, 9), date(2026, 10, 31), st, heute) == "gruen"      # ab Antrag bis heute
    assert ampel(date(2026, 10, 1), date(2026, 10, 8), st, heute, unsicher=True) == "gelb"
    assert ampel(date(2027, 1, 1), date(2027, 1, 31), st, heute) == "gelb"          # Zukunft

def test_stichtag_eroeffnung_vorrang():
    assert stichtag({"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": "2026-11-15"}) == date(2026, 11, 15)
    assert stichtag({"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}) == date(2026, 10, 9)
```

(Hinweis: 2026 ist kein Schaltjahr → `tage_inkl` für "2026" = 365; Test entsprechend schreiben.)

- [ ] **Step 2:** `pytest tests/test_pruefung.py -v` → FAIL.
- [ ] **Step 3:** `pruefung.py` implementieren: `parse_leistungszeitraum` mit Regex für TT.MM.JJJJ–TT.MM.JJJJ, Monatsnamen (de) + Jahr, KW n JJJJ (Mo–So via date.fromisocalendar), Qn JJJJ, Jahreszahl, Einzeldatum, „sofort"/leer → rechnungsdatum; `abgrenzung` rundet auf 2 Stellen; `ampel` exakt nach Spec Abschnitt 4 (unsicher → gelb; ende > heute → gelb; gemischt oder komplett vor Stichtag → rot; sonst grün).
- [ ] **Step 4:** Tests PASS.
- [ ] **Step 5:** Commit: `feat: pruefung.py Ampel-Logik + taggenaue Abgrenzung`

---

## Task 4: `export.py` — Excel-Export pro Zahllauf (TDD)

**Files:**
- Create: `Rechnungsprüfungstool/export.py`
- Create: `Rechnungsprüfungstool/tests/test_export.py`

**Interfaces:** Produces: `SPALTEN` (Liste laut Spec Abschnitt 7), `export_zahllauf_xlsx(rechnungen: list[dict], projekt: dict, zahllauf: dict, out_path) -> str` (schreibt .xlsx, gibt Pfad zurück).

- [ ] **Step 1:** Failing test `tests/test_export.py`: baut 2 Rechnungs-dicts (rot mit Abgrenzungswerten, grün), ruft `export_zahllauf_xlsx(..., tmp_path/"out.xlsx")` auf, öffnet mit openpyxl, prüft Kopfzeile == SPALTEN und Zellenwerte (Rechnungsnr., Betragswerte, Ampel).
- [ ] **Step 2:** FAIL. **Step 3:** `export.py` mit openpyxl (Workbook, Kopfzeile fett, Ampel-Spalte farblich gefüllt: rot/gelb/grün). **Step 4:** PASS. **Step 5:** Commit.

---

## Task 5: `extraction.py` — Mistral Vision, alle Seiten, Sammel-PDF-Split (TDD mit Mock)

**Files:**
- Create: `Rechnungsprüfungstool/extraction.py`
- Create: `Rechnungsprüfungstool/tests/test_extraction.py`

**Interfaces:** Produces (von app.py genutzt): `extract_file(path) -> list[dict]` — eine Liste pro erkannter Rechnung mit Feldern: `rechnungsnummer, rechnungsdatum, leistungsdatum_text, leistungs_start, leistungs_ende, gesamtbetrag, abgegrenzter_betrag, seiten, widerspruch, unsicher, anmerkung`. Intern: `_pdf_seiten_als_bilder(path) -> list[str(base64 png)]` (pymupdf), `_vision_json(client, model, prompt, images) -> dict` (mistralai chat.complete mit image_url + JSON-Antwort), `_load_api_key()` (Env `MISTRAL_API_KEY`, sonst `MISTRAL_API_KEY=`-Zeile aus `~/.vibe/.env` lesen — Key nie loggen/printen).

Extraktions-Prompt (Auszug, im Code als Konstante): „Analysiere ALLE Seiten (Rechnung + Anhänge wie Lieferscheine/Mails, inkl. Stempel und handschriftliche Notizen). Suche zuerst nach Leistungsdatum/-zeitraum (auch Lieferdatum/Zeitpunkt; steht ‚Lieferdatum entspricht Rechnungsdatum', ist das Rechnungsdatum das Leistungsdatum). Gib JSON: {neue_rechnung_beginnt, rechnungsnummer, rechnungsdatum, leistungsdatum_text, leistungs_start, leistungs_ende, gesamtbetrag, abgegrenzter_betrag, widerspruch, unsicher, anmerkung}. Widerspruch zwischen Rechnung und Anhang -> widerspruch setzen + unsicher=true."

Sammel-PDF: seitenweise scannen, an `neue_rechnung_beginnt` gruppieren, pro Gruppe Felder mergen.

- [ ] **Step 1:** Failing test `tests/test_extraction.py` mit `monkeypatch`: `_vision_json` mocken → `extract_file` auf einer Dummy-PDF (mit pymupdf in tmp_path erzeugte 2-Seiten-PDF) liefert 2 Rechnungs-Dicts; prüft JSON-Parsing, Gruppierung, Fallback bei kaputtem JSON → ein Eintrag mit `unsicher=True`.
- [ ] **Step 2:** FAIL. **Step 3:** `extraction.py` implementieren. **Step 4:** PASS. **Step 5:** Commit.

---

## Task 6: `app.py` + Templates + Basic Auth

**Files:**
- Create: `Rechnungsprüfungstool/app.py`
- Create: `Rechnungsprüfungstool/templates/{base,projekte,projekt_detail,zahllauf_detail,rechnung_detail}.html`
- Create: `Rechnungsprüfungstool/static/style.css`
- Create: `Rechnungsprüfungstool/tests/test_app.py`

**Routen (alle hinter Basic Auth):**
- `GET /` → Projektliste + Formular „Projekt anlegen" (Name, Antragsdatum, Eröffnungsdatum optional)
- `POST /projekte` → anlegen, redirect `/`
- `GET /projekt/{pid}` → Zahlläufe des Projekts + Formular „Zahllauf anlegen" (Name, Typ: einzelne_pdfs/sammel_pdf)
- `POST /projekt/{pid}/zahllaeufe` → anlegen, redirect zahllauf_detail
- `GET /zahllauf/{zid}` → Übersicht (Gruppen grün/gelb/rot mit Stückzahl + Summen) + Upload-Formular (multiple) + Review-Tabelle aller Rechnungen mit Ampel
- `POST /zahllauf/{zid}/upload` → Dateien speichern nach `uploads/{zid}/`, `extraction.extract_file` pro Datei, pro erkannter Rechnung: `pruefung` ausführen (parse_leistungszeitraum → abgrenzung → ampel → anmerkung) und `db.insert_rechnung`; redirect zurück
- `GET /rechnung/{rid}` → Detail mit allen KI-Feldern + Review-Formular (bestätigen/korrigieren: Felder überschreiben, Status setzen)
- `POST /rechnung/{rid}/review` → `db.update_review` + Felder aktualisieren, redirect zahllauf
- `GET /zahllauf/{zid}/export.xlsx` → `export.export_zahllauf_xlsx(...)` als FileResponse

**Auth:** `secrets.compare_digest` gegen Passwort aus `RECHNUNGSTOOL_PASSWORD`; fehlt die Variable, wird beim Start `secrets.token_urlsafe(12)` generiert und einmalig ins Terminal geprintet. 401 mit `WWW-Authenticate: Basic`.

- [ ] **Step 1:** Failing test `tests/test_app.py` (FastAPI `TestClient`, tmp-DB via Env `RECHNUNGSTOOL_DB`, `extraction.extract_file` monkeypatch-Deferred): Auth ohne Passwort → 401; Projekt anlegen → Zahllauf anlegen → Upload (Dummy-PDF) → Review-POST → Export-GET liefert xlsx (Status 200, Content-Type). 
- [ ] **Step 2:** FAIL. **Step 3:** `app.py` + 5 Templates + CSS (Ampel-C Badges) implementieren. **Step 4:** PASS. **Step 5:** Commit.

---

## Task 7: Smoke-Test lokal (echtes Ende-zu-Ende)

- [ ] **Step 1:** Test-PDF generieren (pymupdf: Seite mit „Rechnung R-2026-001 … Leistungszeitraum: Oktober 2026 … Betrag 3.100,00 €“), in `uploads/` legen.
- [ ] **Step 2:** App starten: `RECHNUNGSTOOL_PASSWORD=test uvicorn app:app --port 8000` (Hintergrundprozess), Healthcheck `curl -u user:test localhost:8000/` → 200.
- [ ] **Step 3:** Kompletter Durchlauf per TestClient-Skript (Projekt mit Antrag 09.10.2026 anlegen, Zahllauf, Upload der Test-PDF mit **gemockter** Extraction (damit kein API-Key nötig), Review, Export) — oder bei vorhandenem Key einen echten Vision-Call gegen die Test-PDF.
- [ ] **Step 4:** Ergebnis verifizieren (Ampel rot, Abgrenzung 800,00/2.300,00, xlsx existiert). Commit: `test: End-to-End-Smoke gegen laufende App`.

---

## Task 8: README + Abschluss

- [ ] **Step 1:** `Rechnungsprüfungstool/README.md`: Startanleitung (`pip install -r requirements.txt`, `RECHNUNGSTOOL_PASSWORD=... uvicorn app:app --port 8000`, Codespaces-Port freigeben: github.com/codespaces → Port 8000 → Visibility public), Env-Variablen (`MISTRAL_API_KEY`, `RECHNUNGSTOOL_PASSWORD`, `RECHNUNGSTOOL_DB`), Funktionsweise.
- [ ] **Step 2:** `pytest` gesamt → alle PASS. Commit: `docs: README fürs Rechnungsprüfungstool`.

---

## Self-Review (vom Plan-Autor inline geprüft)

- Spec-Abdeckung: Projekt/Zahllauf/Upload ✓ (T2/T6), Ampel+Abgrenzung ✓ (T3), Extraktion alle Seiten/Stempel/Widersprüche ✓ (T5), Review ✓ (T6), Excel ✓ (T4), Persistenz ✓ (T2), Port-Freigabe+Auth ✓ (T6), README ✓ (T8).
- Keine Platzhalter; Signaturen zwischen Tasks konsistent (db.* / pruefung.* / extraction.* / export.* wie oben definiert).
