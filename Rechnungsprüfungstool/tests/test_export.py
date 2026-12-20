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
        "ampel": "rot", "ki_anmerkung": "Insolvenzforderung ...", "status": "nicht_freigegeben",
        "korrektur_json": None,
    },
    {
        "id": 2, "dateiname": "r2.pdf", "upload_am": "2026-12-19 10:01:00",
        "rechnungsnummer": "R-1002", "rechnungsdatum": "2026-11-02",
        "leistungsdatum_text": "am 02.11.2026", "leistungs_start": "2026-11-02", "leistungs_ende": "2026-11-02",
        "leistungstage_gesamt": 1, "leistungstage_vor_stichtag": 0,
        "gesamtbetrag": 500.0, "betrag_insolvenzforderung": 0.0, "betrag_zahhlbar": 500.0,
        "ampel": "gruen", "ki_anmerkung": "Eindeutig zuordenbar", "status": "freigegeben",
        "korrektur_json": None,
    },
]


def test_export_zwei_bereiche(tmp_path):
    out = str(tmp_path / "export.xlsx")
    export_zahllauf_xlsx(RECHNUNGEN, PROJEKT, ZAHLLAUF, out)
    wb = load_workbook(out)
    assert wb.sheetnames == ["Übersicht", "Freigegeben", "Nicht freigegeben", "Abzugrenzen"]

    # Übersicht: genau 2 Spalten
    ws0 = wb["Übersicht"]
    header = next(row for row in ws0.iter_rows(values_only=True) if row[0] == "Freigegebene Rechnungen")
    assert header[0] == "Freigegebene Rechnungen" and header[1] == "Nicht freigegebene Rechnungen"
    daten = [row for row in ws0.iter_rows(values_only=True) if row[0] in ("R-1002",) or row[1] in ("R-1001",)]
    assert any(row[0] == "R-1002" for row in daten)   # freigegeben in Spalte A
    assert any(row[1] == "R-1001" for row in daten)   # nicht freigegeben in Spalte B

    # Detailblatt nicht freigegeben: R-1001 mit Abgrenzung
    ws = wb["Nicht freigegeben"]
    alle = [[c.value for c in row] for row in ws.iter_rows()]
    header_idx = next(i for i, row in enumerate(alle) if row[0] == "Rechnungsnummer")
    assert alle[header_idx] == SPALTEN
    r1 = next(row for row in alle if row[0] == "R-1001")
    assert r1[SPALTEN.index("Betrag Insolvenzforderung")] == 800.0
    assert r1[SPALTEN.index("Betrag zahlbar")] == 2300.0
    assert r1[SPALTEN.index("Ampel")] == "rot"
    assert any(str(row[0]).startswith("Summe rot") for row in alle)
    betrag_col = SPALTEN.index("Gesamtbetrag (brutto)") + 1
    assert ws.cell(row=alle.index(r1) + 1, column=betrag_col).number_format == "#,##0.00 €"

    # Detailblatt freigegeben: R-1002
    ws2 = wb["Freigegeben"]
    alle2 = [[c.value for c in row] for row in ws2.iter_rows()]
    assert any(row[0] == "R-1002" for row in alle2)


def test_abzugrenzen_blatt(tmp_path):
    from export import ABGRENZEN_SPALTEN
    out = str(tmp_path / "e2.xlsx")
    export_zahllauf_xlsx(RECHNUNGEN, PROJEKT, ZAHLLAUF, out)
    ws = load_workbook(out)["Abzugrenzen"]
    alle = [[c.value for c in row] for row in ws.iter_rows()]
    assert ABGRENZEN_SPALTEN in alle
    r1 = next(row for row in alle if row[0] == "R-1001")
    assert r1[ABGRENZEN_SPALTEN.index("Betrag Insolvenzforderung")] == 800.0
    warum = r1[ABGRENZEN_SPALTEN.index("Warum Insolvenzforderung")]
    assert "8 von 31" in warum and "09.10.2026" in warum
    assert any(str(row[0]) == "Summe" for row in alle)


def test_vierter_reiter_nur_wenn_abzugrenzen_vorliegt(tmp_path):
    # nur eine grün freigegebene Rechnung ohne Abgrenzung -> 3 Blätter
    nur_gruen = [dict(RECHNUNGEN[1])]
    out = str(tmp_path / "e3.xlsx")
    export_zahllauf_xlsx(nur_gruen, PROJEKT, ZAHLLAUF, out)
    assert load_workbook(out).sheetnames == ["Übersicht", "Freigegeben", "Nicht freigegeben"]
