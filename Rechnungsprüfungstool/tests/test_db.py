import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import (init_db, create_projekt, list_projekte, get_projekt,
                create_zahllauf, list_zahllaeufe, get_zahllauf,
                insert_rechnung, list_rechnungen, get_rechnung, update_review)


def test_kompletter_durchlauf(tmp_path):
    db = str(tmp_path / "t.db")
    init_db(db)
    pid = create_projekt("Insolvenz Müller GmbH", "2026-10-09", None, path=db)
    p = get_projekt(pid, path=db)
    assert p["name"] == "Insolvenz Müller GmbH"
    assert p["datum_antragsstellung"] == "2026-10-09"
    assert p["datum_eroeffnung"] is None
    assert len(list_projekte(path=db)) == 1

    zid = create_zahllauf(pid, "Zahllauf Oktober", "einzelne_pdfs", path=db)
    z = get_zahllauf(zid, path=db)
    assert z["projekt_id"] == pid and z["typ"] == "einzelne_pdfs"
    assert [z["name"] for z in list_zahllaeufe(pid, path=db)] == ["Zahllauf Oktober"]

    rid = insert_rechnung(zid, "rechnung1.pdf",
                        {"rechnungsnummer": "R-1001", "gesamtbetrag": 3100.0, "ampel": "rot"},
                        path=db)
    r = get_rechnung(rid, path=db)
    assert r["rechnungsnummer"] == "R-1001"
    assert r["gesamtbetrag"] == 3100.0
    assert r["ampel"] == "rot"
    assert r["status"] == "offen"
    assert r["zahllauf_id"] == zid

    update_review(rid, "bestaetigt", {"rechnungsnummer": "R-1001-korr"}, path=db)
    r2 = get_rechnung(rid, path=db)
    assert r2["status"] == "bestaetigt"
    assert "R-1001-korr" in r2["korrektur_json"]
    assert r2["reviewed_am"] is not None

    assert len(list_rechnungen(zid, path=db)) == 1
    assert list_rechnungen(zid + 999, path=db) == []




def test_find_duplikat_ueber_zahllaeufe(tmp_path):
    from db import find_duplikat
    db = str(tmp_path / "t.db")
    init_db(db)
    pid = create_projekt("P", "2026-10-09", None, path=db)
    z1 = create_zahllauf(pid, "Z1", "einzelne_pdfs", path=db)
    z2 = create_zahllauf(pid, "Z2", "einzelne_pdfs", path=db)
    r1 = insert_rechnung(z1, "a.pdf", {"rechnungsnummer": "R-1", "datei_hash": "abc123"}, path=db)
    # gleiches Hash in anderem Zahllauf -> Duplikat
    dup = find_duplikat(pid, datei_hash="abc123", exclude_zahllauf_id=z2, path=db)
    assert dup and dup["zahllauf_id"] == z1 and dup["dateiname"] == "a.pdf"
    # gleiche Rechnungsnummer, anderer Hash
    r2 = insert_rechnung(z2, "b.pdf", {"rechnungsnummer": "R-1", "datei_hash": "def456"}, path=db)
    dup2 = find_duplikat(pid, rechnungsnummer="R-1", exclude_zahllauf_id=z2, path=db)
    assert dup2 and dup2["id"] == r1
    # eigener Zahllauf ausgeschlossen -> kein Duplikat
    assert find_duplikat(pid, datei_hash="abc123", exclude_zahllauf_id=z1, path=db) is None
