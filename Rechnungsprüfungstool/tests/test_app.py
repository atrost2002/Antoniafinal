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


def test_rechnungsdatum_nur_mit_entspricht_hinweis():
    import app as appmod
    projekt = {"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}
    # ohne Hinweis: rechnungsdatum == leistungs_start -> NICHT übernommen (gelb)
    f = {"rechnungsdatum": "2026-10-05", "leistungs_start": "2026-10-05",
         "leistungs_ende": "2026-10-05", "gesamtbetrag": 100.0, "anmerkung": ""}
    erg = appmod.pruefe_rechnung(projekt, f)
    assert erg["leistungs_start"] is None and erg["ampel"] == "gelb"
    # mit explizitem Hinweis: rechnungsdatum zählt als leistungsdatum
    f2 = dict(f, anmerkung="Lieferdatum entspricht Rechnungsdatum")
    erg2 = appmod.pruefe_rechnung(projekt, f2)
    assert erg2["leistungs_start"] == "2026-10-05"


def test_merge_rects_ueberlappung():
    import pymupdf
    import app as appmod
    r1 = pymupdf.Rect(10, 10, 100, 20)
    r2 = pymupdf.Rect(90, 10, 200, 20)   # überlappt r1
    r3 = pymupdf.Rect(300, 10, 400, 20)  # separat
    r4 = pymupdf.Rect(10, 10, 100, 20)   # identisch mit r1 (Duplikat)
    out = appmod._merge_rects([r1, r2, r3, r4])
    assert len(out) == 2
    assert any(abs(r.x1 - 200) < 0.1 for r in out)  # union r1|r2


def test_markiere_pdf_markiert_nur_leistungsdaten(tmp_path):
    import pymupdf
    import app as appmod
    p = tmp_path / "t.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 50), "Leistungszeitraum: 01.10.2026-31.10.2026 (zahlbar bis 30.11.2026)")
    page.insert_text((50, 80), "Rechnungsdatum: 05.11.2026")
    doc.save(str(p)); doc.close()
    r = {"ampel": "rot", "leistungs_start": "2026-10-01", "leistungs_ende": "2026-10-31",
         "leistungsdatum_text": "01.10.2026-31.10.2026", "rechnungsdatum": "2026-11-05"}
    out = bytes(appmod.markiere_pdf(str(p), r))
    doc2 = pymupdf.open(stream=out, filetype="pdf")
    n = sum(1 for pg in doc2 for _ in (pg.annots() or []))
    doc2.close()
    assert n >= 1
    # Originaldatei bleibt unberührt (keine Markierung gespeichert)
    doc3 = pymupdf.open(str(p))
    n_orig = sum(1 for pg in doc3 for _ in (pg.annots() or []))
    doc3.close()
    assert n_orig == 0


def test_freigeben_springt_zur_naechsten_ungeprueften(monkeypatch):
    monkeypatch.setattr("app.extract_file", fake_extract)
    pid = db.create_projekt("Auto-Weiter", "2026-10-09")
    zid = db.create_zahllauf(pid, "ZL Auto", "einzelne_pdfs")
    r1 = db.insert_rechnung(zid, "a.pdf", {"status": "offen", "ampel": "gruen", "gesamtbetrag": 10.0})
    r2 = db.insert_rechnung(zid, "b.pdf", {"status": "offen", "ampel": "gelb", "gesamtbetrag": 20.0})
    r3 = db.insert_rechnung(zid, "c.pdf", {"status": "offen", "ampel": "rot", "gesamtbetrag": 30.0})
    resp = client.post(f"/rechnung/{r3}/freigeben", auth=AUTH, follow_redirects=False)
    assert resp.status_code == 303
    loc = resp.headers["location"]
    # r3 ist freigegeben -> naechste ungepruefte ist r2 (id DESC: r3,r2,r1 -> r2)
    assert f"rid={r2}" in loc and f"/zahllauf/{zid}/dateien" in loc
    # r2 freigeben -> naechste ungepruefte r1
    resp2 = client.post(f"/rechnung/{r2}/freigeben", auth=AUTH, follow_redirects=False)
    assert f"rid={r1}" in resp2.headers["location"]
    # alle geprueft -> keine rid mehr (oder letzte bleibt)
    resp3 = client.post(f"/rechnung/{r1}/freigeben", auth=AUTH, follow_redirects=False)
    assert f"/zahllauf/{zid}/dateien" in resp3.headers["location"]


def test_bestellung_ignoriert_lieferung_zaehlt():
    import app as appmod
    from pruefung import leistungsdaten_aus_text, ist_bestellkontext
    from datetime import date as _d
    # Unit: kontextbewusstes Parsen
    assert ist_bestellkontext("Bestellung 02.10.2026")
    assert not ist_bestellkontext("Lieferung 18.10.2026")
    res = leistungsdaten_aus_text("Bestellung 02.10.2026; Lieferung 18.10.2026")
    assert res == [(_d(2026, 10, 18), _d(2026, 10, 18))]
    # Ampel: Stichtag 09.10.2026, Lieferung 18.10. -> gruen (nicht rot wegen Bestellung 02.10.)
    projekt = {"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}
    f = {"leistungsdatum_text": "Bestellung 02.10.2026; Lieferung 18.10.2026",
         "leistungs_start": "2026-10-18", "leistungs_ende": "2026-10-18",
         "rechnungsdatum": "2026-10-20", "gesamtbetrag": 500.0, "anmerkung": ""}
    erg = appmod.pruefe_rechnung(projekt, f)
    assert erg["leistungs_start"] == "2026-10-18"
    assert erg["ampel"] == "gruen", f"erwartet gruen, got {erg['ampel']} ({erg['leistungs_start']})"
    # Kandidat mit Bestelldatum darf nicht einfliessen
    f2 = {"leistungsdatum_text": "Lieferung 18.10.2026",
          "leistungsdaten_kandidaten": ["02.10.2026 (Bestelldatum - kein Leistungsdatum)", "18.10.2026 (Lieferung)"],
          "gesamtbetrag": 500.0, "anmerkung": ""}
    erg2 = appmod.pruefe_rechnung(projekt, f2)
    assert erg2["leistungs_start"] == "2026-10-18" and erg2["ampel"] == "gruen"


def test_freigeben_rot_wird_gruen():
    pid = db.create_projekt("Rot-zu-gruen", "2026-10-09")
    zid = db.create_zahllauf(pid, "ZL", "einzelne_pdfs")
    rid = db.insert_rechnung(zid, "rot.pdf", {"status": "offen", "ampel": "rot", "gesamtbetrag": 99.0})
    resp = client.post(f"/rechnung/{rid}/freigeben", auth=AUTH, follow_redirects=False)
    assert resp.status_code == 303
    r = db.get_rechnung(rid)
    assert r["status"] == "freigegeben" and r["ampel"] == "gruen"
    # nicht_freigeben macht wieder rot
    client.post(f"/rechnung/{rid}/nicht_freigeben", auth=AUTH, follow_redirects=False)
    r2 = db.get_rechnung(rid)
    assert r2["status"] == "nicht_freigegeben" and r2["ampel"] == "rot"


def test_zahllauf_abschliessen_und_export_am():
    pid = db.create_projekt("Abschluss-Test", "2026-10-09")
    zid = db.create_zahllauf(pid, "ZL Abschluss", "einzelne_pdfs")
    r1 = db.insert_rechnung(zid, "a.pdf", {"status": "offen", "ampel": "gruen", "gesamtbetrag": 100.0})
    r2 = db.insert_rechnung(zid, "b.pdf", {"status": "offen", "ampel": "rot", "gesamtbetrag": 50.0, "nettobetrag": 42.0})
    # noch ungeprueft -> abschliessen wirkungslos
    client.post(f"/zahllauf/{zid}/abschliessen", auth=AUTH, follow_redirects=False)
    assert db.get_zahllauf(zid)["abgeschlossen"] == 0
    # alle bearbeiten
    client.post(f"/rechnung/{r1}/freigeben", auth=AUTH, follow_redirects=False)
    client.post(f"/rechnung/{r2}/nicht_freigeben", auth=AUTH, follow_redirects=False)
    resp = client.post(f"/zahllauf/{zid}/abschliessen", auth=AUTH, follow_redirects=False)
    z = db.get_zahllauf(zid)
    assert z["abgeschlossen"] == 1 and z["abgeschlossen_am"]
    # Summen: freigegeben brutto/netto nur r1
    s = app_mod._zahllauf_summen(db.list_rechnungen(zid))
    assert s["frei_brutto"] == 100.0 and s["frei_netto"] == 100.0 and s["offen"] == 0
    # Excel-Export setzt export_am
    resp = client.get(f"/zahllauf/{zid}/export.xlsx", auth=AUTH)
    assert resp.status_code == 200
    assert db.get_zahllauf(zid)["export_am"]


def test_positionen_abgrenzung_in_pruefe_rechnung():
    import app as appmod
    projekt = {"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}
    f = {"leistungsdatum_text": None, "gesamtbetrag": 1500.0,
         "leistungspositionen": [
             {"datum": "2026-10-08", "betrag": 1000.0, "text": "Leistung A"},
             {"datum": "2026-10-10", "betrag": 500.0, "text": "Leistung B"},
         ],
         "anmerkung": ""}
    erg = appmod.pruefe_rechnung(projekt, f)
    assert erg["betrag_insolvenzforderung"] == 1000.0
    assert erg["betrag_zahhlbar"] == 500.0
    assert erg["ampel"] == "rot"  # gemischt -> rot mit positionsgenauer Abgrenzung
    assert erg["positionen_json"]
    # nur Positionen nach Stichtag -> gruen
    f2 = {"gesamtbetrag": 500.0, "leistungspositionen": [{"datum": "2026-10-10", "betrag": 500.0, "text": "B"}], "anmerkung": ""}
    erg2 = appmod.pruefe_rechnung(projekt, f2)
    assert erg2["ampel"] == "gruen" and erg2["betrag_insolvenzforderung"] == 0.0


def test_gutschrift_nur_im_gleichen_zeitraum_verrechnet():
    import app as appmod
    projekt = {"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}
    # Gutschrift auf Leistung VOR Stichtag -> rot, mindert nur Insolvenzforderungen (negativ)
    f = {"dokument_typ": "gutschrift", "leistungsdatum_text": "05.10.2026", "gesamtbetrag": 200.0, "anmerkung": ""}
    erg = appmod.pruefe_rechnung(projekt, f)
    assert erg["ist_gutschrift"] == 1 and erg["ampel"] == "rot"
    assert erg["betrag_insolvenzforderung"] == -200.0 and erg["betrag_zahhlbar"] == 0.0
    # Gutschrift auf Leistung AB Stichtag -> gruen, mindert nur zahlbare Betraege
    f2 = {"dokument_typ": "gutschrift", "leistungsdatum_text": "15.10.2026", "gesamtbetrag": 200.0, "anmerkung": ""}
    erg2 = appmod.pruefe_rechnung(projekt, f2)
    assert erg2["ampel"] == "gruen" and erg2["betrag_zahhlbar"] == -200.0 and erg2["betrag_insolvenzforderung"] == 0.0
    # gemischter Zeitraum: pro-rata, beide Anteile negativ
    f3 = {"dokument_typ": "gutschrift", "leistungsdatum_text": "Oktober 2026", "gesamtbetrag": 3100.0, "anmerkung": ""}
    erg3 = appmod.pruefe_rechnung(projekt, f3)
    assert erg3["ampel"] == "rot"
    assert erg3["betrag_insolvenzforderung"] == -800.0 and erg3["betrag_zahhlbar"] == -2300.0
    # Summen: Rechnung 1000 zahlbar + Gutschrift -200 -> frei brutto 800
    recs = [{"gesamtbetrag": 1000.0, "ist_gutschrift": 0, "ampel": "gruen", "status": "freigegeben", "nettobetrag": None, "mwst": None},
            {"gesamtbetrag": 200.0, "ist_gutschrift": 1, "ampel": "gruen", "status": "freigegeben", "nettobetrag": None, "mwst": None}]
    s = appmod._zahllauf_summen(recs)
    assert s["frei_brutto"] == 800.0


def test_zeitraum_auf_seite1_plus_positionen_später_positionsgenau():
    import app as appmod
    projekt = {"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}
    # Seite 1: nur "Oktober 2026"; später im Dokument (Anhang) explizite Daten+Beträge
    f = {"leistungsdatum_text": "Oktober 2026",
         "leistungs_start": "2026-10-01", "leistungs_ende": "2026-10-31",
         "gesamtbetrag": 800.0,
         "leistungspositionen": [
             {"datum": "2026-10-03", "betrag": 500.0, "text": "Leistung 03.10."},
             {"datum": "2026-10-30", "betrag": 300.0, "text": "Leistung 30.10."},
         ],
         # Kandidat aus dem Anhang mit Betrag darf das Intervall NICHT verkürzen:
         "leistungsdaten_kandidaten": ["03.10.2026 (Leistung X, 500,00 EUR)", "30.10.2026 (Leistung Y, 300,00 EUR)"],
         "anmerkung": "Positionen aus Anhang"}
    erg = appmod.pruefe_rechnung(projekt, f)
    assert erg["leistungs_start"] == "2026-10-01" and erg["leistungs_ende"] == "2026-10-31"
    assert erg["betrag_insolvenzforderung"] == 500.0   # 03.10. vor Stichtag
    assert erg["betrag_zahhlbar"] == 300.0             # 30.10. ab Stichtag
    assert erg["ampel"] == "rot"


def test_mehrere_positionen_einzeln_kandidaten_bleiben_aussen():
    import app as appmod
    projekt = {"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}
    # mehrere Positionen mit Datum+Betrag; Kandidaten (ohne Betrag) duerfen start/ende nicht auf 03.10.-30.10. aufblasen
    f = {"leistungsdatum_text": None, "gesamtbetrag": 1000.0,
         "leistungspositionen": [
             {"datum": "2026-10-03", "betrag": 500.0, "text": "A"},
             {"datum": "2026-10-30", "betrag": 300.0, "text": "B"},
         ],
         "leistungsdaten_kandidaten": ["03.10.2026 (Lieferschein)", "30.10.2026 (Lieferschein)"],
         "anmerkung": ""}
    erg = appmod.pruefe_rechnung(projekt, f)
    assert erg["betrag_insolvenzforderung"] == 500.0
    assert erg["betrag_zahhlbar"] == 500.0   # 300 (30.10.) + 200 Rest zahlbar — Rest NICHT pro-rata ueber 03.10.-30.10.
    assert erg["ampel"] == "rot"


def test_abschliessen_redirect_auf_projektuebersicht():
    pid = db.create_projekt("Redirect-Test", "2026-10-09")
    zid = db.create_zahllauf(pid, "ZL Redirect", "einzelne_pdfs")
    rid = db.insert_rechnung(zid, "x.pdf", {"status": "offen", "ampel": "gruen", "gesamtbetrag": 1.0})
    client.post(f"/rechnung/{rid}/freigeben", auth=AUTH, follow_redirects=False)
    resp = client.post(f"/zahllauf/{zid}/abschliessen", auth=AUTH, follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"] == "/"
    # Landingpage zeigt Badge abgeschlossen
    html = client.get("/", auth=AUTH).text
    assert "abgeschlossen" in html


def test_anzahlung_wie_gutschrift_nur_im_zeitraum():
    import app as appmod
    projekt = {"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}
    f = {"dokument_typ": "anzahlung", "leistungsdatum_text": "05.10.2026", "gesamtbetrag": 200.0, "anmerkung": ""}
    erg = appmod.pruefe_rechnung(projekt, f)
    assert erg["ist_gutschrift"] == 1 and erg["ampel"] == "rot"
    assert erg["betrag_insolvenzforderung"] == -200.0
    assert "Anzahlung" in erg["ki_anmerkung"]


def test_scan_bild_route_und_fallback_markierung(tmp_path):
    import pymupdf
    import app as appmod
    # Scan-PDF: Seite nur mit Bild, kein Text
    p = tmp_path / "scan.pdf"
    doc = pymupdf.open()
    pg = doc.new_page()
    pg.insert_image(pymupdf.Rect(0, 0, 200, 200), filename=None, pixmap=pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 10, 10)))
    doc.save(str(p)); doc.close()
    # markiere_pdf: Fallback-Notiz auch ohne Leistungsdatum
    out = bytes(appmod.markiere_pdf(str(p), {"ampel": "gelb", "leistungs_start": None, "leistungsdatum_text": None}))
    d = pymupdf.open(stream=out, filetype="pdf")
    n = sum(1 for x in d for _ in (x.annots() or []))
    d.close()
    assert n >= 1
    # Route: bild liefert PNG
    pid = db.create_projekt("Scan-Test", "2026-10-09")
    zid = db.create_zahllauf(pid, "ZL Scan", "einzelne_pdfs")
    rid = db.insert_rechnung(zid, "scan.pdf", {"status": "manuelle_pruefung", "ampel": "gelb", "seitenanzahl": 1})
    import shutil, os
    os.makedirs(os.path.join(appmod.UPLOAD_DIR, str(zid)), exist_ok=True)
    shutil.copy(str(p), os.path.join(appmod.UPLOAD_DIR, str(zid), "scan.pdf"))
    resp = client.get(f"/rechnung/{rid}/bild", auth=AUTH)
    assert resp.status_code == 200 and resp.headers["content-type"] == "image/png" and len(resp.content) > 1000


def test_entladung_nach_stichtag_ganze_rechnung_zahlbar():
    import app as appmod
    projekt = {"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}
    # wie Testrechnung_09: Verladung 08.10. (vor Stichtag, irrelevant), Entladung 20.10. (nach Stichtag)
    f = {"leistungsdatum_text": "Frachtbrief: Verladung 08.10.2026, Entladung 20.10.2026",
         "gesamtbetrag": 1225.70, "rechnungsdatum": "2026-10-12", "anmerkung": ""}
    erg = appmod.pruefe_rechnung(projekt, f)
    assert erg["leistungs_start"] == "2026-10-20", erg
    assert erg["ampel"] == "gruen" and erg["betrag_insolvenzforderung"] in (0.0, None)
    assert erg["betrag_zahhlbar"] == 1225.70


def test_anmerkung_zeigt_tage_nicht_0_0():
    import app as appmod
    projekt = {"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}
    # Testrechnung_10-Szenario: Zeitraum 20.09.-15.11., Positionen ohne Datum
    f = {"leistungsdatum_text": "20.09.2026 - 15.11.2026", "gesamtbetrag": 11900.0,
         "leistungspositionen": [{"betrag": 8500.0, "text": "Montage"}, {"betrag": 1500.0, "text": "Material"}],
         "rechnungsdatum": "2026-11-16", "anmerkung": ""}
    erg = appmod.pruefe_rechnung(projekt, f)
    assert erg["leistungstage_gesamt"] == 57 and erg["leistungstage_vor_stichtag"] == 19, erg
    assert "19 von 57" in erg["ki_anmerkung"], erg["ki_anmerkung"]
    assert "0 von 0" not in erg["ki_anmerkung"]


def test_pruefe_rechnung_gesamt_vor_stichtag_voll_insolvenz():
    import app as appmod
    projekt = {"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}
    f = {"leistungsdatum_text": "01.10.2026 - 08.10.2026", "gesamtbetrag": 1000.0, "anmerkung": ""}
    erg = appmod.pruefe_rechnung(projekt, f)
    assert erg["ampel"] == "rot"
    assert erg["betrag_insolvenzforderung"] == 1000.0 and erg["betrag_zahhlbar"] == 0.0
