import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ["RECHNUNGSTOOL_DB"] = tempfile.mktemp(suffix=".db")
os.environ["RECHNUNGSTOOL_PASSWORD"] = "testpw"

import db
import app as app_mod
from fastapi.testclient import TestClient

client = TestClient(app_mod.app)
AUTH = ("berater", "testpw")


def fake_extract(path, **kwargs):
    return [{
        "seiten": "1", "seitenanzahl": 1,
        "rechnungsnummer": "R-1001", "rechnungsdatum": "2026-10-05",
        "leistungsdatum_text": "Oktober 2026",
        "leistungs_start": "2026-10-01", "leistungs_ende": "2026-10-31",
        "gesamtbetrag": 3100.0, "abgegrenzter_betrag": None,
        "widerspruch": None, "unsicher": False, "anmerkung": "OK",
    }]


def test_auth_erforderlich():
    assert client.get("/").status_code == 401
    assert client.get("/", auth=("berater", "falsch")).status_code == 401


def test_kompletter_durchlauf(monkeypatch):
    monkeypatch.setattr("app.extract_file", fake_extract)

    r = client.get("/", auth=AUTH)
    assert r.status_code == 200 and "Projekt" in r.text

    r = client.post("/projekte", data={"name": "Insolvenz Müller GmbH", "antrag": "2026-10-09", "eroeffnung": "", "partner": "P1", "berater": "B1"},
                    auth=AUTH, follow_redirects=False)
    assert r.status_code in (302, 303)
    pid = db.list_projekte()[0]["id"]

    r = client.post(f"/projekt/{pid}/zahllaeufe",
                    data={"name": "Zahllauf Oktober", "typ": "einzelne_pdfs"},
                    auth=AUTH, follow_redirects=False)
    assert r.status_code in (302, 303)
    zid = db.list_zahllaeufe(pid)[0]["id"]

    r = client.post(f"/zahllauf/{zid}/upload",
                    files=[("files", ("r1.pdf", b"%PDF-1.4 dummy", "application/pdf"))],
                    auth=AUTH, follow_redirects=False)
    assert r.status_code in (302, 303)

    import time
    for _ in range(50):
        rechnungen = db.list_rechnungen(zid)
        if rechnungen and rechnungen[0]["status"] != "in_verarbeitung":
            break
        time.sleep(0.1)
    assert len(rechnungen) == 1
    rec = rechnungen[0]
    assert rec["rechnungsnummer"] == "R-1001"
    assert rec["ampel"] == "rot"                      # Oktober 2026, Antrag 09.10. -> gemischt = rot
    assert rec["betrag_insolvenzforderung"] == 800.0   # 3100 * 8/31
    assert rec["betrag_zahhlbar"] == 2300.0          # 3100 * 23/31
    assert rec["leistungstage_gesamt"] == 31
    assert rec["leistungstage_vor_stichtag"] == 8

    r = client.get(f"/zahllauf/{zid}", auth=AUTH)
    assert r.status_code == 200 and "R-1001" in r.text

    rid = rec["id"]
    r = client.get(f"/rechnung/{rid}", auth=AUTH)
    assert r.status_code == 200 and "R-1001" in r.text

    # Export vor Prüfung blockiert
    r = client.get(f"/zahllauf/{zid}/export.xlsx", auth=AUTH)
    assert r.status_code == 409

    # Datei-Ansicht + Filter + PDF + Direkt-Bestaetigen
    r = client.get(f"/zahllauf/{zid}/dateien", auth=AUTH)
    assert r.status_code == 200 and "r1.pdf" in r.text
    r = client.get(f"/zahllauf/{zid}/dateien?ampel=rot", auth=AUTH)
    assert r.status_code == 200 and "r1.pdf" in r.text
    r = client.get(f"/zahllauf/{zid}/dateien?ampel=gruen", auth=AUTH)
    assert r.status_code == 200 and "r1.pdf" not in r.text
    r = client.get(f"/rechnung/{rid}/datei", auth=AUTH)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    r = client.post(f"/rechnung/{rid}/freigeben", auth=AUTH, follow_redirects=False)
    assert r.status_code in (302, 303)
    assert db.get_rechnung(rid)["status"] == "freigegeben"

    # Review mit Korrektur
    r = client.post(f"/rechnung/{rid}/review",
                    data={"status": "nicht_freigegeben", "rechnungsnummer": "R-1001-korr",
                          "rechnungsdatum": "", "leistungsdatum_text": "",
                          "gesamtbetrag": "", "ampel": "", "ki_anmerkung": ""},
                    auth=AUTH, follow_redirects=False)
    assert r.status_code in (302, 303)
    assert db.get_rechnung(rid)["status"] == "nicht_freigegeben"
    assert db.get_rechnung(rid)["rechnungsnummer"] == "R-1001-korr"

    # Abzugrenzen mit manuellem Vorschlag
    r = client.post(f"/rechnung/{rid}/abzugrenzen",
                    data={"betrag_insolvenzforderung": "700.00", "betrag_zahhlbar": "2400.00"},
                    auth=AUTH, follow_redirects=False)
    assert r.status_code in (302, 303)
    rr = db.get_rechnung(rid)
    assert rr["status"] == "abzugrenzen"
    assert rr["betrag_insolvenzforderung"] == 700.0

    # Export nach kompletter Prüfung freigegeben
    r = client.get(f"/zahllauf/{zid}/export.xlsx", auth=AUTH)
    assert r.status_code == 200
    assert "spreadsheetml" in r.headers["content-type"]
    assert len(r.content) > 1000


def test_projekt_filter():
    r = client.get("/?q=Müller", auth=AUTH)
    assert r.status_code == 200 and "Insolvenz Müller GmbH" in r.text
    r = client.get("/?q=NichtVorhanden", auth=AUTH)
    assert r.status_code == 200 and "Keine Projekte" in r.text
    r = client.get("/?berater=B1", auth=AUTH)
    assert "Insolvenz Müller GmbH" in r.text
    r = client.get("/?datum=2026-10-09", auth=AUTH)
    assert "Insolvenz Müller GmbH" in r.text
