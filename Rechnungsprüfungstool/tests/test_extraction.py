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
