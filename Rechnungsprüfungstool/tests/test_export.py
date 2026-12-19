import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openpyxl import load_workbook
from export import SPALTEN, export_zahllauf_xlsx

PROJEKT = {"name": "Insolvenz Müller GmbH", "datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}
ZAHLLAUF = {"name": "Zahllauf Oktober", "typ": "einzelne_pdfs"}

RECHNUNGEN = [
    {
        "id": 1, "dateiname": "r1.pdf", "upload_am": "2026-12-19 10:00:00",
        "rechnungsnummer": "R-1001", "rechnungsdatum": "2026-10-05",
        "leistungsdatum_text": "Oktober 2026", "leistungs_start": "2026-10-01", "leistungs_ende": "2026-10-31",
        "leistungstage_gesamt": 31, "leistungstage_vor_stichtag": 8,
        "gesamtbetrag": 3100.0, "betrag_insolvenzforderung": 800.0, "betrag_zahhlbar": 2300.0,
        "ampel": "rot", "ki_anmerkung": "Insolvenzforderung ...", "status": "bestaetigt",
        "korrektur_json": None,
    },
    {
        "id": 2, "dateiname": "r2.pdf", "upload_am": "2026-12-19 10:01:00",
        "rechnungsnummer": "R-1002", "rechnungsdatum": "2026-11-02",
        "leistungsdatum_text": "am 02.11.2026", "leistungs_start": "2026-11-02", "leistungs_ende": "2026-11-02",
        "leistungstage_gesamt": 1, "leistungstage_vor_stichtag": 0,
        "gesamtbetrag": 500.0, "betrag_insolvenzforderung": 0.0, "betrag_zahhlbar": 500.0,
        "ampel": "gruen", "ki_anmerkung": "Eindeutig zuordenbar", "status": "offen",
        "korrektur_json": None,
    },
]


def test_export_xlsx(tmp_path):
    out = str(tmp_path / "export.xlsx")
    result = export_zahllauf_xlsx(RECHNUNGEN, PROJEKT, ZAHLLAUF, out)
    assert result == out
    wb = load_workbook(out)
    ws = wb.active
    assert ws.title.startswith("Zahllauf")
    header = [c.value for c in ws[6]]
    assert header == SPALTEN
    # Kopfblock mit Projekt/Zahllauf-Infos
    assert any("Insolvenz Müller GmbH" in str(c.value) for row in ws.iter_rows(min_row=1, max_row=5) for c in row if c.value)
    # Datenzeilen
    rows = list(ws.iter_rows(min_row=7, values_only=True))
    assert len(rows) == 2
    r1 = rows[0]
    assert r1[SPALTEN.index("Rechnungsnummer")] == "R-1001"
    assert r1[SPALTEN.index("Betrag Insolvenzforderung")] == 800.0
    assert r1[SPALTEN.index("Betrag zahlbar")] == 2300.0
    assert r1[SPALTEN.index("Ampel")] == "rot"
    assert r1[SPALTEN.index("Review-Status")] == "bestaetigt"
    r2 = rows[1]
    assert r2[SPALTEN.index("Ampel")] == "gruen"
