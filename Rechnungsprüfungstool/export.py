"""Excel-Export pro Zahllauf: Übersicht (2 Spalten: freigegeben / nicht freigegeben)
plus Detailblätter pro Gruppe, nach Ampel gruppiert und farbig."""
import json
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from pruefung import netto_eff, eff_betrag, eff_netto, de_date, de_eur

SPALTEN = [
    "Typ", "Rechnungsnummer", "Rechnungsdatum", "Leistungsdatum (Originaltext)",
    "Leistungsstart", "Leistungsende", "Leistungstage gesamt", "Tage vor Stichtag",
    "Gesamtbetrag (brutto)", "Nettobetrag", "MwSt",
    "Betrag Insolvenzforderung", "Betrag zahlbar",
    "Ampel", "Anmerkung", "Begründung", "Review-Status", "Berater-Korrektur",
    "Dateiname", "Upload-Zeitpunkt",
]

ABGRENZEN_SPALTEN = [
    "Typ", "Rechnungsnummer", "Dateiname", "Leistungsdatum/-zeitraum", "Leistungsstart", "Leistungsende",
    "Leistungstage gesamt", "Tage vor Stichtag", "Gesamtbetrag (brutto)", "Nettobetrag", "MwSt",
    "Betrag Insolvenzforderung", "Betrag zahlbar", "Warum Insolvenzforderung", "Anmerkung", "Status",
]

AMPEL_REIHENFOLGE = ["rot", "gelb", "gruen", "in_verarbeitung"]

AMPEL_FARBEN = {"rot": "FFC7CE", "gelb": "FFEB9C", "gruen": "C6EFCE", "in_verarbeitung": "E5E7EB"}
AMPEL_FARBEN_HELL = {"rot": "FDE8EA", "gelb": "FFF7DC", "gruen": "E8F6E9", "in_verarbeitung": "F3F4F6"}
AMPEL_LABEL = {
    "rot": "ROT - Insolvenzforderung (nicht zahlen)",
    "gelb": "GELB - Prueffall / nicht eindeutig zuordenbar",
    "gruen": "GRUEN - laufendes Verfahren (ab Stichtag)",
    "in_verarbeitung": "IN VERARBEITUNG",
}
BETRAG_SPALTEN = {"Gesamtbetrag (brutto)", "Nettobetrag", "MwSt",
                   "Betrag Insolvenzforderung", "Betrag zahlbar"}


def _ampel_key(r):
    if r.get("status") == "in_verarbeitung" and not r.get("ampel"):
        return "in_verarbeitung"
    return r.get("ampel") or "gelb"


def _korrektur_text(r):
    if r.get("korrektur_json"):
        try:
            return json.dumps(json.loads(r["korrektur_json"]), ensure_ascii=False)
        except Exception:
            return str(r["korrektur_json"])
    return ""


def _begruendung(r, projekt):
    """Warum (nicht) freigegeben / warum Insolvenzforderung."""
    stichtag = de_date(projekt.get("datum_eroeffnung") or projekt.get("datum_antragsstellung"))
    if r.get("positionen_json"):
        try:
            pos = json.loads(r["positionen_json"])
        except Exception:
            pos = []
        if pos:
            pre = [p for p in pos if p.get("datum") and str(p["datum"]) < str(projekt.get("datum_eroeffnung") or projekt.get("datum_antragsstellung"))]
            return (f"positionsgenau abgegrenzt: {len(pre)} von {len(pos)} Positionen mit Datum vor Stichtag {stichtag} "
                    f"-> {de_eur(r.get('betrag_insolvenzforderung'))} Insolvenzforderung, "
                    f"{de_eur(r.get('betrag_zahhlbar'))} zahlbar")
    if r.get("ampel") == "rot":
        n_pre, n_ges = r.get("leistungstage_vor_stichtag"), r.get("leistungstage_gesamt")
        if n_pre and n_ges:
            return (f"{n_pre} von {n_ges} Leistungstagen ({r.get('leistungs_start')} bis {r.get('leistungs_ende')}) "
                    f"liegen vor Stichtag {stichtag} -> {de_eur(r.get('betrag_insolvenzforderung'))} Insolvenzforderung, nicht zahlen")
        return f"Leistungsdatum vor Stichtag {stichtag} -> Insolvenzforderung, nicht zahlen"
    if r.get("ampel") == "gelb":
        return f"Prüffall / nicht eindeutig zuordenbar. {r.get('ki_anmerkung') or ''}".strip()
    return r.get("ki_anmerkung") or ""


def _detailblatt(wb, titel, rechnungen, projekt, zahllauf):
    ws = wb.create_sheet(titel[:31])
    ws.append(["Projekt", projekt.get("name", "")])
    ws.append(["Zahllauf", zahllauf.get("name", "")])
    ws.append(["Antragsstellung", de_date(projekt.get("datum_antragsstellung"))])
    ws.append(["Eröffnung", de_date(projekt.get("datum_eroeffnung")) if projekt.get("datum_eroeffnung") else "-"])
    ws.append(["Export erstellt am", de_date(date.today().isoformat())])
    ws.append([])
    ws.append(SPALTEN)
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)

    gruppiert = sorted(rechnungen, key=lambda r: AMPEL_REIHENFOLGE.index(_ampel_key(r)))
    for farbe in AMPEL_REIHENFOLGE:
        gruppe = [r for r in gruppiert if _ampel_key(r) == farbe]
        if not gruppe:
            continue
        ws.append([f"{AMPEL_LABEL[farbe]}  ({len(gruppe)} Rechnungen)"])
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
            c.fill = PatternFill(start_color=AMPEL_FARBEN[farbe], end_color=AMPEL_FARBEN[farbe], fill_type="solid")
        for r in gruppe:
            ws.append([
                "Gutschrift" if r.get("ist_gutschrift") else "Rechnung",
                r.get("rechnungsnummer"), de_date(r.get("rechnungsdatum")),
                r.get("leistungsdatum_text"), de_date(r.get("leistungs_start")), de_date(r.get("leistungs_ende")),
                r.get("leistungstage_gesamt"), r.get("leistungstage_vor_stichtag"),
                eff_betrag(r), eff_netto(r), r.get("mwst"),
                r.get("betrag_insolvenzforderung"), r.get("betrag_zahhlbar"),
                r.get("ampel") or farbe, r.get("ki_anmerkung"), _begruendung(r, projekt),
                r.get("status"), _korrektur_text(r), r.get("dateiname"), de_date(r.get("upload_am")),
            ])
            row = ws[ws.max_row]
            hell = PatternFill(start_color=AMPEL_FARBEN_HELL[farbe], end_color=AMPEL_FARBEN_HELL[farbe], fill_type="solid")
            for c in row:
                c.fill = hell
            ampel_col = SPALTEN.index("Ampel") + 1
            ws.cell(row=row[0].row, column=ampel_col).fill = PatternFill(
                start_color=AMPEL_FARBEN[farbe], end_color=AMPEL_FARBEN[farbe], fill_type="solid")
            ws.cell(row=row[0].row, column=ampel_col).font = Font(bold=True)
            for name in BETRAG_SPALTEN:
                ws.cell(row=row[0].row, column=SPALTEN.index(name) + 1).number_format = "#,##0.00 €"
        ws.append([f"Summe {farbe}", "", "", "", "",
                   sum(g.get("leistungstage_gesamt") or 0 for g in gruppe),
                   sum(g.get("leistungstage_vor_stichtag") or 0 for g in gruppe),
                   round(sum(eff_betrag(g) for g in gruppe), 2),
                   round(sum(eff_netto(g) for g in gruppe), 2),
                   round(sum(g.get("mwst") or 0 for g in gruppe), 2),
                   round(sum(g.get("betrag_insolvenzforderung") or 0 for g in gruppe), 2),
                   round(sum(g.get("betrag_zahhlbar") or 0 for g in gruppe), 2)])
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
            c.fill = PatternFill(start_color=AMPEL_FARBEN[farbe], end_color=AMPEL_FARBEN[farbe], fill_type="solid")
        for name in BETRAG_SPALTEN:
            ws.cell(row=ws.max_row, column=SPALTEN.index(name) + 1).number_format = "#,##0.00 €"

    for i, _ in enumerate(SPALTEN, start=1):
        ws.column_dimensions[get_column_letter(i)].width = 22
    return ws


def export_zahllauf_xlsx(rechnungen, projekt, zahllauf, out_path):
    wb = Workbook()
    # Blatt 1: Übersicht mit genau 2 Spalten
    ws0 = wb.active
    ws0.title = "Übersicht"
    ws0.append(["Projekt", projekt.get("name", "")])
    ws0.append(["Zahllauf", zahllauf.get("name", "")])
    ws0.append(["Export erstellt am", date.today().isoformat()])
    ws0.append([])
    ws0.append(["Freigegebene Rechnungen", "Nicht freigegebene Rechnungen"])
    for c in ws0[ws0.max_row]:
        c.font = Font(bold=True)
    frei = [r.get("rechnungsnummer") or r.get("dateiname") for r in rechnungen if r.get("status") == "freigegeben"]
    nicht = [r.get("rechnungsnummer") or r.get("dateiname") for r in rechnungen if r.get("status") != "freigegeben"]
    for i in range(max(len(frei), len(nicht), 1)):
        ws0.append([frei[i] if i < len(frei) else "", nicht[i] if i < len(nicht) else ""])
    ws0.column_dimensions["A"].width = 40
    ws0.column_dimensions["B"].width = 40

    _detailblatt(wb, "Freigegeben", [r for r in rechnungen if r.get("status") == "freigegeben"], projekt, zahllauf)
    nicht = [r for r in rechnungen if r.get("status") != "freigegeben"]
    _detailblatt(wb, "Nicht freigegeben", nicht, projekt, zahllauf)

    # Blatt 4: Abzugrenzen (nicht freigegeben UND Insolvenzforderungsbetrag > 0) - nur wenn es welche gibt
    abzugrenzen = [r for r in nicht if 0 < (r.get("betrag_insolvenzforderung") or 0) < (r.get("gesamtbetrag") or 0)]
    if not abzugrenzen:
        wb.save(out_path)
        return out_path
    ws4 = wb.create_sheet("Abzugrenzen")
    ws4.append(["Projekt", projekt.get("name", "")])
    ws4.append(["Zahllauf", zahllauf.get("name", "")])
    ws4.append(["Stichtag", de_date(projekt.get("datum_eroeffnung") or projekt.get("datum_antragsstellung"))])
    ws4.append(["Export erstellt am", de_date(date.today().isoformat())])
    ws4.append([])
    ws4.append(ABGRENZEN_SPALTEN)
    for c in ws4[ws4.max_row]:
        c.font = Font(bold=True)
    for r in abzugrenzen:
        ws4.append([
            "Gutschrift" if r.get("ist_gutschrift") else "Rechnung",
            r.get("rechnungsnummer"), r.get("dateiname"), r.get("leistungsdatum_text"),
            de_date(r.get("leistungs_start")), de_date(r.get("leistungs_ende")),
            r.get("leistungstage_gesamt"), r.get("leistungstage_vor_stichtag"),
            eff_betrag(r), eff_netto(r), r.get("mwst"),
            r.get("betrag_insolvenzforderung"), r.get("betrag_zahhlbar"),
            _begruendung(r, projekt), r.get("ki_anmerkung"), r.get("status"),
        ])
        row = ws4[ws4.max_row]
        for c in row:
            c.fill = PatternFill(start_color=AMPEL_FARBEN_HELL["rot"], end_color=AMPEL_FARBEN_HELL["rot"], fill_type="solid")
        for name in {"Gesamtbetrag (brutto)", "Nettobetrag", "MwSt",
                     "Betrag Insolvenzforderung", "Betrag zahlbar"}:
            ws4.cell(row=row[0].row, column=ABGRENZEN_SPALTEN.index(name) + 1).number_format = "#,##0.00 €"
    if abzugrenzen:
        ws4.append(["Summe", "", "", "", "",
                    sum(r.get("leistungstage_gesamt") or 0 for r in abzugrenzen),
                    sum(r.get("leistungstage_vor_stichtag") or 0 for r in abzugrenzen),
                    round(sum(eff_betrag(r) for r in abzugrenzen), 2),
                    round(sum(eff_netto(r) for r in abzugrenzen), 2),
                    round(sum(r.get("mwst") or 0 for r in abzugrenzen), 2),
                    round(sum(r.get("betrag_insolvenzforderung") or 0 for r in abzugrenzen), 2),
                    round(sum(r.get("betrag_zahhlbar") or 0 for r in abzugrenzen), 2)])
        for c in ws4[ws4.max_row]:
            c.font = Font(bold=True)
    for i, _ in enumerate(ABGRENZEN_SPALTEN, start=1):
        ws4.column_dimensions[get_column_letter(i)].width = 24

    wb.save(out_path)
    return out_path
