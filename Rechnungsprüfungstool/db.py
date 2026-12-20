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
  reviewed_am TEXT,
  datei_hash TEXT
);
"""


def _migriere(path=None):
    """Bestands-DBs um neue Spalten ergänzen."""
    with _conn(path) as c:
        spalten = {r[1] for r in c.execute("PRAGMA table_info(rechnung)").fetchall()}
        if "datei_hash" not in spalten:
            c.execute("ALTER TABLE rechnung ADD COLUMN datei_hash TEXT")
        p_spalten = {r[1] for r in c.execute("PRAGMA table_info(projekt)").fetchall()}
        if "partner" not in p_spalten:
            c.execute("ALTER TABLE projekt ADD COLUMN partner TEXT")
        if "berater" not in p_spalten:
            c.execute("ALTER TABLE projekt ADD COLUMN berater TEXT")
        if "archiviert" not in p_spalten:
            c.execute("ALTER TABLE projekt ADD COLUMN archiviert INTEGER NOT NULL DEFAULT 0")
        if "nettobetrag" not in spalten:
            c.execute("ALTER TABLE rechnung ADD COLUMN nettobetrag REAL")
        if "mwst" not in spalten:
            c.execute("ALTER TABLE rechnung ADD COLUMN mwst REAL")
        if "positionen_json" not in spalten:
            c.execute("ALTER TABLE rechnung ADD COLUMN positionen_json TEXT")
        if "ist_gutschrift" not in spalten:
            c.execute("ALTER TABLE rechnung ADD COLUMN ist_gutschrift INTEGER NOT NULL DEFAULT 0")
        z_spalten = {r[1] for r in c.execute("PRAGMA table_info(zahllauf)").fetchall()}
        if "abgeschlossen" not in z_spalten:
            c.execute("ALTER TABLE zahllauf ADD COLUMN abgeschlossen INTEGER NOT NULL DEFAULT 0")
        if "abgeschlossen_am" not in z_spalten:
            c.execute("ALTER TABLE zahllauf ADD COLUMN abgeschlossen_am TEXT")
        if "export_am" not in z_spalten:
            c.execute("ALTER TABLE zahllauf ADD COLUMN export_am TEXT")

RECHNUNG_FELDER = [
    "seitenanzahl", "rechnungsnummer", "rechnungsdatum", "leistungsdatum_text",
    "leistungs_start", "leistungs_ende", "leistungstage_gesamt",
    "leistungstage_vor_stichtag", "gesamtbetrag", "nettobetrag", "mwst", "betrag_insolvenzforderung",
    "betrag_zahhlbar", "ampel", "ki_anmerkung", "positionen_json", "ist_gutschrift",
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
    _migriere(path)


def _rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args).fetchall()]


def _one(c, sql, args=()):
    row = c.execute(sql, args).fetchone()
    return dict(row) if row else None


def create_projekt(name, antrag, eroeffnung=None, partner=None, berater=None, path=None):
    with _conn(path) as c:
        return c.execute(
            "INSERT INTO projekt(name, datum_antragsstellung, datum_eroeffnung, partner, berater) VALUES(?,?,?,?,?)",
            (name, antrag, eroeffnung, partner, berater),
        ).lastrowid


def list_projekte(path=None):
    with _conn(path) as c:
        return _rows(c, "SELECT * FROM projekt ORDER BY id")


def get_projekt(pid, path=None):
    with _conn(path) as c:
        return _one(c, "SELECT * FROM projekt WHERE id=?", (pid,))


def update_projekt(pid, felder, path=None):
    sets, args = [], []
    for k in ("name", "datum_antragsstellung", "datum_eroeffnung", "partner", "berater", "archiviert"):
        if k in felder:
            sets.append(f"{k}=?")
            args.append(felder[k])
    if not sets:
        return
    args.append(pid)
    with _conn(path) as c:
        c.execute(f"UPDATE projekt SET {','.join(sets)} WHERE id=?", args)


def update_zahllauf(zid, name=None, typ=None, abgeschlossen=None, abgeschlossen_am=None,
                    export_am=None, path=None):
    sets, args = [], []
    if name is not None:
        sets.append("name=?"); args.append(name)
    if typ is not None:
        sets.append("typ=?"); args.append(typ)
    if abgeschlossen is not None:
        sets.append("abgeschlossen=?"); args.append(abgeschlossen)
    if abgeschlossen_am is not None:
        sets.append("abgeschlossen_am=?"); args.append(abgeschlossen_am)
    if export_am is not None:
        sets.append("export_am=?"); args.append(export_am)
    if not sets:
        return
    args.append(zid)
    with _conn(path) as c:
        c.execute(f"UPDATE zahllauf SET {','.join(sets)} WHERE id=?", args)


def create_zahllauf(projekt_id, name, typ, path=None):
    with _conn(path) as c:
        return c.execute(
            "INSERT INTO zahllauf(projekt_id, name, typ) VALUES(?,?,?)",
            (projekt_id, name, typ),
        ).lastrowid


def list_zahllaeufe(projekt_id, path=None):
    with _conn(path) as c:
        return _rows(c, "SELECT * FROM zahllauf WHERE projekt_id=? ORDER BY id DESC", (projekt_id,))


def get_zahllauf(zid, path=None):
    with _conn(path) as c:
        return _one(c, "SELECT * FROM zahllauf WHERE id=?", (zid,))


def insert_rechnung(zahllauf_id, dateiname, felder, path=None):
    werte = {k: felder.get(k) for k in RECHNUNG_FELDER}
    if werte.get("ist_gutschrift") is None:
        werte["ist_gutschrift"] = 0
    cols = ",".join(werte.keys())
    status = felder.get("status", "offen")
    datei_hash = felder.get("datei_hash")
    with _conn(path) as c:
        return c.execute(
            f"INSERT INTO rechnung(zahllauf_id, dateiname, status, datei_hash, {cols}) VALUES(?, ?, ?, ?, {','.join('?' for _ in werte)})",
            (zahllauf_id, dateiname, status, datei_hash, *werte.values()),
        ).lastrowid


def list_rechnungen(zahllauf_id, path=None):
    with _conn(path) as c:
        return _rows(c, "SELECT * FROM rechnung WHERE zahllauf_id=? ORDER BY id DESC", (zahllauf_id,))


def get_rechnung(rid, path=None):
    with _conn(path) as c:
        return _one(c, "SELECT * FROM rechnung WHERE id=?", (rid,))


def update_rechnung_felder(rid, felder, path=None):
    sets, args = [], []
    for k in RECHNUNG_FELDER + ["status", "datei_hash"]:
        if k in felder:
            sets.append(f"{k}=?")
            args.append(felder[k])
    if not sets:
        return
    args.append(rid)
    with _conn(path) as c:
        c.execute(f"UPDATE rechnung SET {','.join(sets)} WHERE id=?", args)


def find_duplikat(projekt_id, datei_hash=None, rechnungsnummer=None, gesamtbetrag=None,
                  leistungs_start=None, exclude_zahllauf_id=None, path=None):
    """Duplikat in anderem Zahllauf: gleicher Datei-Hash ODER gleiche Rechnungsnummer
    ODER (gleicher Betrag UND gleiches Leistungsstart) — fängt auch andere Scans."""
    with _conn(path) as c:
        q = ("SELECT r.*, z.name AS zahllauf_name, z.id AS zahllauf_id FROM rechnung r "
             "JOIN zahllauf z ON z.id = r.zahllauf_id WHERE z.projekt_id=?")
        args = [projekt_id]
        if exclude_zahllauf_id is not None:
            q += " AND r.zahllauf_id<>?"
            args.append(exclude_zahllauf_id)
        conds = []
        if datei_hash:
            conds.append("r.datei_hash=?"); args.append(datei_hash)
        if rechnungsnummer:
            conds.append("r.rechnungsnummer=?"); args.append(rechnungsnummer)
        if gesamtbetrag is not None and leistungs_start:
            conds.append("ROUND(r.gesamtbetrag,2)=ROUND(?,2) AND r.leistungs_start=?")
            args += [gesamtbetrag, leistungs_start]
        if not conds:
            return None
        return _one(c, q + " AND (" + " OR ".join(conds) + ") ORDER BY r.id LIMIT 1", args)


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
