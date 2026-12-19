"""Excel-Export pro Zahllauf (openpyxl)."""
import json

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

SPALTEN = [
    "Rechnungsnummer", "Rechnungsdatum", "Leistungsdatum (Originaltext)",
    "Leistungsstart", "Leistungsende", "Leistungstage gesamt", "Tage vor Stichtag",
    "Gesamtbetrag", "Betrag Insolvenzforderung", "Betrag zahlbar",
    "Ampel", "KI-Anmerkung", "Review-Status", "Berater-Korrektur",
    "Dateiname", "Upload-Zeitpunkt",
]

AMPEL_FARBEN = {
    "rot": "FFC7CE",
    "gelb": "FFEB9C",
    "gruen": "C6EFCE",
}


def _korrektur_text(r):
    if r.get("korrektur_json"):
        try:
            return json.dumps(json.loads(r["korrektur_json"]), ensure_ascii=False)
        except Exception:
            return str(r["korrektur_json"])
    return ""


def export_zahllauf_xlsx(rechnungen, projekt, zahllauf, out_path):
    wb = Workbook()
    ws = wb.active
    ws.title = (zahllauf.get("name") or "Zahllauf")[:31]

    ws.append(["Projekt", projekt.get("name", "")])
    ws.append(["Antragsstellung", projekt.get("datum_antragsstellung", "")])
    ws.append(["Eröffnung", projekt.get("datum_eroeffnung") or "-"])
    ws.append(["Zahllauf", zahllauf.get("name", "")])
    ws.append([])  # Leerzeile -> Daten beginnen in Zeile 6
    ws.append(SPALTEN)
    for c in ws[6]:
        c.font = Font(bold=True)

    for r in rechnungen:
        ws.append([
            r.get("rechnungsnummer"), r.get("rechnungsdatum"),
            r.get("leistungsdatum_text"), r.get("leistungs_start"), r.get("leistungs_ende"),
            r.get("leistungstage_gesamt"), r.get("leistungstage_vor_stichtag"),
            r.get("gesamtbetrag"), r.get("betrag_insolvenzforderung"), r.get("betrag_zahhlbar"),
            r.get("ampel"), r.get("ki_anmerkung"), r.get("status"),
            _korrektur_text(r), r.get("dateiname"), r.get("upload_am"),
        ])

    ampel_col = SPALTEN.index("Ampel") + 1
    for row in ws.iter_rows(min_row=7, min_col=ampel_col, max_col=ampel_col):
        for c in row:
            farbe = AMPEL_FARBEN.get(str(c.value))
            if farbe:
                c.fill = PatternFill(start_color=farbe, end_color=farbe, fill_type="solid")

    for i, _ in enumerate(SPALTEN, start=1):
        ws.column_dimensions[get_column_letter(i)].width = 22

    wb.save(out_path)
    return out_path
