import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymupdf
import extraction


def _dummy_pdf(path, seiten=2):
    doc = pymupdf.open()
    for i in range(seiten):
        page = doc.new_page()
        page.insert_text((72, 72), f"Seite {i+1} Rechnung R-100{i+1}")
    doc.save(str(path))
    doc.close()


def test_extract_einzel_pdf_eine_rechnung(tmp_path):
    pdf = tmp_path / "r.pdf"
    _dummy_pdf(pdf, seiten=3)

    def fake_vision(prompt, images):
        assert len(images) == 3  # alle Seiten in EINEM Call
        return [
            {"seite": 1, "neue_rechnung_beginnt": True, "rechnungsnummer": "R-1001",
             "rechnungsdatum": "2026-10-05", "leistungsdatum_text": "Oktober 2026",
             "leistungs_start": "2026-10-01", "leistungs_ende": "2026-10-31",
             "gesamtbetrag": 3100.0, "abgegrenzter_betrag": None,
             "widerspruch": None, "unsicher": False, "anmerkung": "OK"},
            {"seite": 2, "neue_rechnung_beginnt": False, "anmerkung": "Anhang gelesen"},
            {"seite": 3, "neue_rechnung_beginnt": False},
        ]

    erg = extraction.extract_file(str(pdf), vision_fn=fake_vision)
    assert len(erg) == 1
    r = erg[0]
    assert r["rechnungsnummer"] == "R-1001"
    assert r["leistungsdatum_text"] == "Oktober 2026"
    assert r["gesamtbetrag"] == 3100.0
    assert r["seiten"] == "1-3"
    assert r["unsicher"] is False


def test_extract_sammel_pdf_wird_gesplittet(tmp_path):
    pdf = tmp_path / "sammel.pdf"
    _dummy_pdf(pdf, seiten=4)

    def fake_vision(prompt, images):
        return [
            {"seite": 1, "neue_rechnung_beginnt": True, "rechnungsnummer": "R-1",
             "rechnungsdatum": "2026-11-01", "leistungsdatum_text": "am 01.11.2026",
             "leistungs_start": "2026-11-01", "leistungs_ende": "2026-11-01",
             "gesamtbetrag": 100.0},
            {"seite": 2, "neue_rechnung_beginnt": False},
            {"seite": 3, "neue_rechnung_beginnt": True, "rechnungsnummer": "R-3",
             "rechnungsdatum": "2026-11-02", "leistungsdatum_text": "am 02.11.2026",
             "leistungs_start": "2026-11-02", "leistungs_ende": "2026-11-02",
             "gesamtbetrag": 300.0},
            {"seite": 4, "neue_rechnung_beginnt": False, "widerspruch": "Mail im Anhang weicht ab",
             "unsicher": True},
        ]

    erg = extraction.extract_file(str(pdf), vision_fn=fake_vision)
    assert len(erg) == 2
    assert erg[0]["rechnungsnummer"] == "R-1" and erg[0]["seiten"] == "1-2"
    assert erg[1]["rechnungsnummer"] == "R-3" and erg[1]["seiten"] == "3-4"
    assert erg[1]["unsicher"] is True
    assert "weicht ab" in erg[1]["widerspruch"]


def test_extract_kaputtes_json_faellt_auf_unsicher(tmp_path):
    pdf = tmp_path / "kaputt.pdf"
    _dummy_pdf(pdf, seiten=1)

    def fake_vision(prompt, images):
        raise ValueError("kein JSON")

    erg = extraction.extract_file(str(pdf), vision_fn=fake_vision)
    assert len(erg) == 1
    assert erg[0]["unsicher"] is True
    assert "manuelle" in erg[0]["anmerkung"].lower()


def test_anhang_mit_positionen_wird_zur_rechnung_gezoegen(tmp_path):
    import pymupdf
    from extraction import extract_file
    p = tmp_path / "d.pdf"
    doc = pymupdf.open(); doc.new_page(); doc.new_page(); doc.save(str(p)); doc.close()

    def fake_vision(prompt, images):
        # Seite 1: Rechnung "Oktober 2026"; Seite 2: fälschlich "neue Rechnung", aber
        # nur Anhang mit Positionen (03.10. 500 €, 30.10. 300 €)
        return [
            {"seite": 1, "neue_rechnung_beginnt": True, "rechnungsnummer": "R-1",
             "rechnungsdatum": "2026-10-05", "leistungsdatum_text": "Oktober 2026",
             "leistungs_start": "2026-10-01", "leistungs_ende": "2026-10-31",
             "gesamtbetrag": 800.0, "nettobetrag": None, "mwst": None,
             "leistungspositionen": [], "leistungsdaten_kandidaten": [],
             "dokument_typ": "rechnung", "unsicher": False, "anmerkung": ""},
            {"seite": 2, "neue_rechnung_beginnt": True, "rechnungsnummer": None,
             "gesamtbetrag": None, "leistungspositionen": [
                 {"datum": "2026-10-03", "betrag": 500.0, "text": "Leistung A"},
                 {"datum": "2026-10-30", "betrag": 300.0, "text": "Leistung B"}],
             "leistungsdaten_kandidaten": ["03.10.2026 (Anhang)"],
             "unsicher": False, "anmerkung": "Anhang"},
        ]

    erg = extract_file(str(p), vision_fn=fake_vision)
    assert len(erg) == 1, f"Anhang muss zur Rechnung gezogen werden, got {len(erg)} Gruppen"
    pos = erg[0]["leistungspositionen"]
    assert len(pos) == 2 and pos[0]["betrag"] == 500.0

    # kompletter Pfad: positionsgenau statt Zeitraum-pro-rata
    import app as appmod
    projekt = {"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}
    erg2 = appmod.pruefe_rechnung(projekt, erg[0])
    assert erg2["betrag_insolvenzforderung"] == 500.0, erg2
    assert erg2["betrag_zahhlbar"] == 300.0, erg2
