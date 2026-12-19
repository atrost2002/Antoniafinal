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


def test_export_xlsx_gruppiert_und_farbig(tmp_path):
    out = str(tmp_path / "export.xlsx")
    export_zahllauf_xlsx(RECHNUNGEN, PROJEKT, ZAHLLAUF, out)
    wb = load_workbook(out)
    ws = wb.active
    assert ws.title.startswith("Zahllauf")

    alle = [[c.value for c in row] for row in ws.iter_rows()]
    header_idx = next(i for i, row in enumerate(alle) if row[0] == "Rechnungsnummer")
    assert alle[header_idx] == SPALTEN
    assert any("Insolvenz Müller GmbH" in str(c) for row in alle[:5] for c in row if c)

    # Reihenfolge: rot-Gruppe vor gruen-Gruppe; Summenzeilen vorhanden
    texte = [str(row[0]) for row in alle]
    assert any("ROT" in t for t in texte)
    assert any(t.startswith("Summe rot") for t in texte)
    assert any(t.startswith("Summe gruen") for t in texte)
    idx_rot = next(i for i, t in enumerate(texte) if "ROT" in t)
    idx_gruen = next(i for i, t in enumerate(texte) if "GRUEN" in t)
    assert idx_rot < idx_gruen

    # Datenzeilen mit korrekten Werten
    daten = [row for row in alle if row[0] in ("R-1001", "R-1002")]
    assert len(daten) == 2
    r1 = daten[0]
    assert r1[SPALTEN.index("Betrag Insolvenzforderung")] == 800.0
    assert r1[SPALTEN.index("Betrag zahlbar")] == 2300.0
    assert r1[SPALTEN.index("Ampel")] == "rot"
    # Betragsformat gesetzt
    betrag_col = SPALTEN.index("Gesamtbetrag") + 1
    assert ws.cell(row=alle.index(r1) + 1, column=betrag_col).number_format == "#,##0.00 €"
