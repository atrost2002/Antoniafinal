import sys, os, json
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


def test_extract_einzel_pdf_eine_rechnung(tmp_path, monkeypatch):
    pdf = tmp_path / "r.pdf"
    _dummy_pdf(pdf, seiten=3)

    def fake_vision(prompt, images, seitenindex):
        if seitenindex == 0:
            return {"neue_rechnung_beginnt": True, "rechnungsnummer": "R-1001",
                    "rechnungsdatum": "2026-10-05", "leistungsdatum_text": "Oktober 2026",
                    "leistungs_start": "2026-10-01", "leistungs_ende": "2026-10-31",
                    "gesamtbetrag": 3100.0, "abgegrenzter_betrag": None,
                    "widerspruch": None, "unsicher": False, "anmerkung": "OK"}
        return {"neue_rechnung_beginnt": False, "anmerkung": "Anhang gelesen"}

    erg = extraction.extract_file(str(pdf), vision_fn=fake_vision)
    assert len(erg) == 1
    r = erg[0]
    assert r["rechnungsnummer"] == "R-1001"
    assert r["leistungsdatum_text"] == "Oktober 2026"
    assert r["gesamtbetrag"] == 3100.0
    assert r["seiten"] == "1-3"
    assert r["unsicher"] is False


def test_extract_sammel_pdf_wird_gesplittet(tmp_path, monkeypatch):
    pdf = tmp_path / "sammel.pdf"
    _dummy_pdf(pdf, seiten=4)

    def fake_vision(prompt, images, seitenindex):
        neu = seitenindex in (0, 2)
        return {"neue_rechnung_beginnt": neu,
                "rechnungsnummer": f"R-{seitenindex+1}" if neu else None,
                "rechnungsdatum": "2026-11-01" if neu else None,
                "leistungsdatum_text": "am 01.11.2026" if neu else None,
                "leistungs_start": "2026-11-01" if neu else None,
                "leistungs_ende": "2026-11-01" if neu else None,
                "gesamtbetrag": 100.0 * (seitenindex + 1) if neu else None,
                "widerspruch": "Mail im Anhang weicht ab" if seitenindex == 3 else None,
                "unsicher": seitenindex == 3, "anmerkung": ""}

    erg = extraction.extract_file(str(pdf), vision_fn=fake_vision)
    assert len(erg) == 2
    assert erg[0]["rechnungsnummer"] == "R-1" and erg[0]["seiten"] == "1-2"
    assert erg[1]["rechnungsnummer"] == "R-3" and erg[1]["seiten"] == "3-4"
    assert erg[1]["unsicher"] is True
    assert "weicht ab" in erg[1]["widerspruch"]


def test_extract_kaputtes_json_faellt_auf_unsicher(tmp_path, monkeypatch):
    pdf = tmp_path / "kaputt.pdf"
    _dummy_pdf(pdf, seiten=1)

    def fake_vision(prompt, images, seitenindex):
        raise ValueError("kein JSON")

    erg = extraction.extract_file(str(pdf), vision_fn=fake_vision)
    assert len(erg) == 1
    assert erg[0]["unsicher"] is True
    assert "manuelle" in erg[0]["anmerkung"].lower()
