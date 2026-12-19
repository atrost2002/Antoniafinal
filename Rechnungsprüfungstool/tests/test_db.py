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
