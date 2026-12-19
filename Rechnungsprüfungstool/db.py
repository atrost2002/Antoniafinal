import json
import os
import sqlite3

DEFAULT_DB = os.environ.get(
    "RECHNUNGSTOOL_DB",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "rechnungspruefung.db"),
)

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
  rechnungsnummer TEXT,
  rechnungsdatum TEXT,
  leistungsdatum_text TEXT,
  leistungs_start TEXT,
  leistungs_ende TEXT,
  leistungstage_gesamt INTEGER,
  leistungstage_vor_stichtag INTEGER,
  gesamtbetrag REAL,
  betrag_insolvenzforderung REAL,
  betrag_zahhlbar REAL,
  ampel TEXT,
  ki_anmerkung TEXT,
  status TEXT NOT NULL DEFAULT 'offen',
  korrektur_json TEXT,
  reviewed_am TEXT
);
"""

RECHNUNG_FELDER = [
    "seitenanzahl", "rechnungsnummer", "rechnungsdatum", "leistungsdatum_text",
    "leistungs_start", "leistungs_ende", "leistungstage_gesamt",
    "leistungstage_vor_stichtag", "gesamtbetrag", "betrag_insolvenzforderung",
    "betrag_zahhlbar", "ampel", "ki_anmerkung",
]


def _conn(path=None):
    c = sqlite3.connect(path or DEFAULT_DB, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA busy_timeout=30000")
    return c


def init_db(path=None):
    with _conn(path) as c:
        c.executescript(SCHEMA)


def _rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args).fetchall()]


def _one(c, sql, args=()):
    row = c.execute(sql, args).fetchone()
    return dict(row) if row else None


def create_projekt(name, antrag, eroeffnung=None, path=None):
    with _conn(path) as c:
        return c.execute(
            "INSERT INTO projekt(name, datum_antragsstellung, datum_eroeffnung) VALUES(?,?,?)",
            (name, antrag, eroeffnung),
        ).lastrowid


def list_projekte(path=None):
    with _conn(path) as c:
        return _rows(c, "SELECT * FROM projekt ORDER BY id")


def get_projekt(pid, path=None):
    with _conn(path) as c:
        return _one(c, "SELECT * FROM projekt WHERE id=?", (pid,))


def create_zahllauf(projekt_id, name, typ, path=None):
    with _conn(path) as c:
        return c.execute(
            "INSERT INTO zahllauf(projekt_id, name, typ) VALUES(?,?,?)",
            (projekt_id, name, typ),
        ).lastrowid


def list_zahllaeufe(projekt_id, path=None):
    with _conn(path) as c:
        return _rows(c, "SELECT * FROM zahllauf WHERE projekt_id=? ORDER BY id", (projekt_id,))


def get_zahllauf(zid, path=None):
    with _conn(path) as c:
        return _one(c, "SELECT * FROM zahllauf WHERE id=?", (zid,))


def insert_rechnung(zahllauf_id, dateiname, felder, path=None):
    werte = {k: felder.get(k) for k in RECHNUNG_FELDER}
    cols = ",".join(werte.keys())
    status = felder.get("status", "offen")
    with _conn(path) as c:
        return c.execute(
            f"INSERT INTO rechnung(zahllauf_id, dateiname, status, {cols}) VALUES(?, ?, ?, {','.join('?' for _ in werte)})",
            (zahllauf_id, dateiname, status, *werte.values()),
        ).lastrowid


def list_rechnungen(zahllauf_id, path=None):
    with _conn(path) as c:
        return _rows(c, "SELECT * FROM rechnung WHERE zahllauf_id=? ORDER BY id", (zahllauf_id,))


def get_rechnung(rid, path=None):
    with _conn(path) as c:
        return _one(c, "SELECT * FROM rechnung WHERE id=?", (rid,))


def update_rechnung_felder(rid, felder, path=None):
    sets, args = [], []
    for k in RECHNUNG_FELDER + ["status"]:
        if k in felder:
            sets.append(f"{k}=?")
            args.append(felder[k])
    if not sets:
        return
    args.append(rid)
    with _conn(path) as c:
        c.execute(f"UPDATE rechnung SET {','.join(sets)} WHERE id=?", args)


def update_review(rid, status, korrektur=None, felder=None, path=None):
    felder = felder or {}
    sets = ["status=?", "korrektur_json=?", "reviewed_am=datetime('now')"]
    args = [status, json.dumps(korrektur, ensure_ascii=False) if korrektur else None]
    for k in RECHNUNG_FELDER:
        if k in felder:
            sets.append(f"{k}=?")
            args.append(felder[k])
    args.append(rid)
    with _conn(path) as c:
        c.execute(f"UPDATE rechnung SET {','.join(sets)} WHERE id=?", args)
