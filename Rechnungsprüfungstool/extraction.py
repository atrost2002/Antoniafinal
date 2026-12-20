"""KI-Extraktion: alle Seiten eines PDFs/Bilds per Mistral Vision auslesen.

Alle Seiten gehen in EINEM Vision-Call an das Modell (JSON-Array, ein Objekt pro
Seite). Sammel-PDFs werden anhand erkannter Rechnungsgrenzen in Einzelrechnungen
gesplittet. Der API-Key kommt aus MISTRAL_API_KEY (Env) oder ~/.vibe/.env und wird
nie geloggt.
"""
import base64
import json
import os
import re

import pymupdf

EXTRAKTION_PROMPT = """Du bist Experte fuer Rechnungspruefung im Insolvenzrecht.
Analysiere ALLE {n} angehängten Seiten (Rechnung inkl. Anhänge wie Lieferscheine,
Mails, Stempel und handschriftliche Notizen). Seite 1 bis {n}.

Suche pro Seite zuerst nach dem Leistungsdatum/-zeitraum (Lieferdatum, Lieferscheindatum,
Wareneingang-Stempel, handschriftliche Daten, Zeitpunkt etc.).
WICHTIG: Das RECHNUNGSDATUM ist NUR dann ein Leistungsdatum, wenn auf der Rechnung
ausdruecklich ein Zusatz steht wie "Lieferdatum entspricht Rechnungsdatum", "Leistungsdatum
= Rechnungsdatum", "Rechnungsdatum gilt als Leistungsdatum" o.ä. Ohne diesen expliziten
Zusatz: rechnungsdatum nur als rechnungsdatum melden, leistungs_start/leistungs_ende auf null
lassen, wenn kein echtes Leistungsdatum gefunden wurde.
WICHTIG: Bestelldatum / Auftragsdatum / Datum der Bestellung ist KEIN Leistungsdatum und
KEIN Lieferdatum — niemals als leistungs_start/leistungs_ende verwenden. Nur ein echtes
Lieferdatum / Lieferscheindatum / Wareneingang zählt.
WICHTIG: "Verladen" / "Anlieferung" / "Bereitstellung" / "Transport" ist KEINE erbrachte
Leistung (nur Anlieferung) — niemals als Leistungsdatum verwenden. Erst Wareneingang /
Verbrauch / Montage / "Leistung erbracht" zählt als Leistung.
WICHTIG ANZAHLUNG: dokument_typ "anzahlung" bei Anzahlungen/Vorauszahlungen. Anzahlungen gelten
wie Gutschriften: Verrechnung nur innerhalb desselben Zeitraums.
WICHTIG POSITIONEN: Hat eine Position KEIN eigenes Datum/Zeitraum, erbt sie logisch den Zeitraum
der Rechnung bzw. der Bezugsposition (datum/start/ende null lassen — Zuordnung erfolgt serverseitig).
Beispiel: "Bestellung 02.10.2026; Lieferung 18.10.2026" -> leistungs_start/leistungs_ende
= 18.10.2026 (die Lieferung), NIEMALS 02.10.2026. In "leistungsdaten_kandidaten" jedes Datum
mit Quelle labeln, z. B. "02.10.2026 (Bestelldatum - kein Leistungsdatum)" und
"18.10.2026 (Lieferung)".
WICHTIG: Handschriftliche Vermerke oder Stempel (z. B. Wareneingang) auf
Lieferscheinen/Anhängen sind Leistungsdaten fuer die betreffende Ware. Steht auf
der Rechnung "gem. Lieferschein" / "lt. Lieferschein", ist das Datum bzw. der Stempel
des angehängten Lieferscheins massgeblich. Werte auch Daten in
Leistungsnachweisen aus, die auf das Leistungsdatum rückschliessen lassen.
Markiere Seiten, auf denen eine NEUE Rechnung beginnt (neue Rechnungsnummer/Kopf).
WICHTIG: Gehe ALLE Seiten logisch durch und suche nach JEDEM Datum, das eine Leistung
sein koennte: "Leistungszeitraum", "Zeitraum", einzelne Leistungen/Punkte mit Datum
(z. B. in Anhaengen), Lieferscheine, Stempel, handschriftliche Daten. Jedes Datum bei
einer Leistung ist ein Leistungsdatum-Kandidat. Liste alle Kandidaten in
"leistungsdaten_kandidaten" (jeweils Datum + wo gefunden). Falls nur ein Kandidat ->
leistungs_start/leistungs_ende setzen. Falls Zeitraum -> Start/Ende des Zeitraums.
"anmerkung": maximal 1-2 kurze Saetze, worauf sich deine Einschaetzung stuetzt.

Gib NUR ein JSON-Array zurueck, ein Objekt pro Seite, in Seitenreihenfolge:
[
  {
    "seite": 1,
    "dokument_typ": "rechnung" | "gutschrift" | "anzahlung" | "mahnung" | "sonstiges",
    "gutschrift_bezug": "Rechnungsnummer/Zeitraum, auf den sich die Gutschrift bezieht" oder null,
    "neue_rechnung_beginnt": true/false,
    "rechnungsnummer": "..." oder null,
    "rechnungsdatum": "JJJJ-MM-TT" oder null,
    "leistungsdatum_text": "Originaltext z.B. 'Oktober 2026'" oder null,
    "leistungs_start": "JJJJ-MM-TT" oder null,
    "leistungs_ende": "JJJJ-MM-TT" oder null,
    "gesamtbetrag": Brutto-Rechnungsendbetrag INKL. MwSt (Feld 'Gesamtbetrag'/'Rechnungsbetrag'/'Brutto'/'zu zahlen') als reine Zahl, Dezimalpunkt (z. B. 1234.56),
    "nettobetrag": Nettobetrag EXKL. MwSt (Feld 'Nettobetrag'/'Zwischensumme'/'Warenwert'/'Summe netto') als reine Zahl (z. B. 1037.87),
    "mwst": ausgewiesene Umsatzsteuer/MwSt als reine Zahl (z. B. 196.69). Es gilt IMMER: nettobetrag + mwst = gesamtbetrag.
    WICHTIG BETRAege: Lies NUR Beträge aus dem Summen-/Totalbereich der Rechnung. NIE Rechnungsnummern, Kundennummern, Postleitzahlen, Telefonnummern, Faxnummern, Jahreszahlen, Datumsangaben oder Seitenzahlen als Betrag verwenden. Wenn nettobetrag oder mwst nicht ausgewiesen sind: null. Wenn du dir bei einem Betrag nicht sicher bist: null (nie raten).
    Zahlenformat: reine Zahl mit Punkt als Dezimaltrennzeichen, KEINE Tausenderpunkte, KEIN Euro-Zeichen (z. B. 894.39, nicht '894,39 EUR').
    "abgegrenzter_betrag": Zahl oder null,
    "leistungspositionen": [ {"datum": "JJJJ-MM-TT" oder null, "start": "JJJJ-MM-TT" oder null, "ende": "JJJJ-MM-TT" oder null, "betrag": Zahl oder null, "text": "kurze Beschreibung"} ] — start/ende nur wenn die Position einen eigenen Zeitraum hat (z. B. "Leistungen 01.10.-15.10. 310,00 EUR" -> start 2026-10-01, ende 2026-10-15); bei Einzeldatum nur "datum" setzen — ALLE einzelnen Leistungs-/Rechnungspositionen, die ein eigenes Datum UND einen eigenen Betrag haben, z. B. "08.10. Leistung A 1.000,00 EUR" -> {"datum": "2026-10-08", "betrag": 1000.0, "text": "Leistung A"}. Nur Positionen mit Betrag aufnehmen. Leere Liste [], wenn keine einzelnen Positionen mit Datum+Betrag ausgewiesen sind. Positionen OHNE Datum nur aufnehmen, wenn sie einen Betrag haben (datum: null).
    WICHTIG ZUSAMMENSCHLUSS: Steht auf Seite 1 nur ein Zeitraum (z. B. "Oktober 2026" / "Leistungszeitraum 01.10.-31.10.2026"), aber auf Folgeseiten, Lieferscheinen oder Anhängen werden einzelne Leistungen mit konkretem Datum UND Betrag genannt (z. B. "03.10. Leistung X 500,00 EUR", "30.10. Leistung Y 300,00 EUR") — dann erfasse ALLE diese Positionen in "leistungspositionen" (datum + betrag). Die Abgrenzung erfolgt dann positionsgenau pro Datum. Ordne Leistungen aus Anhängen/Lieferscheinen logisch dem Zeitraum der Rechnung zu.
    ERKENNUNG VON POSITIONEN: Rechnungspositionen beginnen meist LINKS mit einer fortlaufenden Nummer (1., 2., 3., ... oder 1 / 2 / 3) und haben rechts einen Betrag (z. B. "1  03.10.2026  Leistung A  500,00 EUR"). Solche nummerierten Zeilen mit Datum UND Betrag sind leistungspositionen. Auch nicht nummerierte Leistungszeilen mit Datum+Betrag erfassen.
    "leistungsdaten_kandidaten": ["JJJJ-MM-TT (wo gefunden)", "..."],
    "widerspruch": "konkrete Beschreibung, wenn Anhang von der Rechnung abweicht" oder null,
    "unsicher": true/false,
    "anmerkung": "deine Anmerkung/Einschaetzung, worauf sie sich bezieht"
  }
]
"""

BILD_EXT = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}

VISION_MODEL = os.environ.get("MISTRAL_VISION_MODEL", "mistral-large-latest")


def _load_api_key():
    key = os.environ.get("MISTRAL_API_KEY")
    if key:
        return key
    env_path = os.path.expanduser("~/.vibe/.env")
    try:
        with open(env_path) as f:
            for line in f:
                if line.startswith("MISTRAL_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return None


def _seiten_als_b64_bilder(path):
    """Jede Seite eines PDFs (bzw. das Bild selbst) als base64-PNG."""
    ext = os.path.splitext(path)[1].lower()
    bilder = []
    if ext == ".pdf":
        doc = pymupdf.open(path)
        for page in doc:
            pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2))
            bilder.append(base64.b64encode(pix.tobytes("png")).decode())
        doc.close()
    elif ext in BILD_EXT:
        with open(path, "rb") as f:
            bilder.append(base64.b64encode(f.read()).decode())
    else:
        raise ValueError(f"Nicht unterstützter Dateityp: {ext}")
    return bilder


def _parse_json_antwort(raw):
    if isinstance(raw, list) and all(isinstance(x, dict) for x in raw):
        return raw  # vision_fn (Tests) liefert direkt die Seitenliste
    if isinstance(raw, dict) and isinstance(raw.get("seiten"), list):
        return raw["seiten"]
    text = raw if isinstance(raw, str) else str(raw or "")
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    m = re.search(r"\[.*\]", text, re.S)
    if m:
        return json.loads(m.group(0))
    m = re.search(r"\{.*\}", text, re.S)
    return [json.loads(m.group(0))] if m else []


def _vision_call(prompt, images, vision_fn, client):
    """Ein Vision-Call; Rohantwort der API bzw. vision_fn (Tests)."""
    if vision_fn is not None:
        return vision_fn(prompt, images)
    from mistralai.client import Mistral
    if client is None:
        client = Mistral(api_key=_load_api_key())
    content = [{"type": "text", "text": prompt}]
    for img in images:
        content.append({"type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{img}"}})
    resp = client.chat.complete(
        model=VISION_MODEL,
        messages=[{"role": "user", "content": content}],
        response_format={"type": "json_object"},
    )
    raw = resp.choices[0].message.content
    if isinstance(raw, list):  # SDK v3: Liste von Chunks (ThinkChunk/TextChunk)
        return "".join(c.get("text", "") if isinstance(c, dict) else getattr(c, "text", "") for c in raw)
    return raw or ""


def extract_file(path, vision_fn=None, client=None):
    """Extrahiert aus einer Datei eine Liste von Rechnungs-Dicts (Sammel-PDF -> mehrere)."""
    bilder = _seiten_als_b64_bilder(path)
    gesamt = len(bilder)
    # grosse PDFs in Seiten-Chargen splitten (max. 10 Seiten pro KI-Call)
    seiten_daten = []
    for start in range(0, gesamt, 10):
        charge = bilder[start:start + 10]
        prompt = EXTRAKTION_PROMPT.replace("{n}", str(len(charge))) + (
            f"\n(Seiten {start + 1} bis {start + len(charge)} von {gesamt} des Dokuments)")
        try:
            daten = _parse_json_antwort(_vision_call(prompt, charge, vision_fn, client))
            if not isinstance(daten, list):
                daten = [daten]
            for i, d in enumerate(daten):
                if isinstance(d, dict):
                    d.setdefault("seite", start + i + 1)
            seiten_daten.extend(daten)
        except Exception as e:
            seiten_daten.extend({
                "seite": start + i + 1, "neue_rechnung_beginnt": True, "unsicher": True,
                "anmerkung": f"Manuelle Pruefung noetig: KI-Extraktion fehlgeschlagen ({type(e).__name__}).",
            } for i in range(len(charge)))

    gruppen = []
    akt = None
    for i, daten in enumerate(seiten_daten):
        if not isinstance(daten, dict):
            daten = {}
        daten.setdefault("seite", i + 1)
        if akt is None or daten.get("neue_rechnung_beginnt"):
            akt = {"seiten_start": i + 1, "seiten_ende": i + 1, "felder": {},
                   "widerspruch": None, "unsicher": False, "anmerkung": []}
            gruppen.append(akt)
        else:
            akt["seiten_ende"] = i + 1
        f = akt["felder"]
        for k in ("rechnungsnummer", "rechnungsdatum", "leistungsdatum_text",
                  "leistungs_start", "leistungs_ende", "gesamtbetrag", "nettobetrag", "mwst", "abgegrenzter_betrag",
                  "leistungsdaten_kandidaten", "dokument_typ", "gutschrift_bezug"):
            if daten.get(k) is not None and f.get(k) is None:
                f[k] = daten[k]
        if isinstance(daten.get("leistungspositionen"), list):
            f.setdefault("leistungspositionen", [])
            f["leistungspositionen"].extend(daten["leistungspositionen"])
        if daten.get("widerspruch"):
            akt["widerspruch"] = daten["widerspruch"]
            akt["unsicher"] = True
        if daten.get("unsicher"):
            akt["unsicher"] = True
        if daten.get("anmerkung"):
            akt["anmerkung"].append(daten["anmerkung"])

    # Anhang-Gruppen (als "neue Rechnung" markiert, aber OHNE eigene Rechnungsnummer
    # und OHNE Gesamtbetrag) logisch zur vorherigen Rechnung ziehen — sonst gehen
    # deren Leistungspositionen verloren und es wuerde nur ueber den Zeitraum gerechnet.
    gemerged = []
    for g in gruppen:
        if (gemerged and not g["felder"].get("rechnungsnummer")
                and g["felder"].get("gesamtbetrag") is None
                and (g["felder"].get("leistungspositionen") or g["felder"].get("leistungsdaten_kandidaten"))):
            prev = gemerged[-1]
            prev["seiten_ende"] = g["seiten_ende"]
            prev["felder"].setdefault("leistungspositionen", [])
            prev["felder"]["leistungspositionen"].extend(g["felder"].get("leistungspositionen") or [])
            if g["felder"].get("leistungsdaten_kandidaten"):
                prev["felder"].setdefault("leistungsdaten_kandidaten", [])
                prev["felder"]["leistungsdaten_kandidaten"].extend(g["felder"]["leistungsdaten_kandidaten"])
            if g["widerspruch"]:
                prev["widerspruch"] = g["widerspruch"]
                prev["unsicher"] = True
            prev["anmerkung"].extend(g["anmerkung"])
        else:
            gemerged.append(g)
    gruppen = gemerged

    ergebnis = []
    for g in gruppen:
        f = g["felder"]
        anm = "; ".join(g["anmerkung"]) or ""
        if g["widerspruch"]:
            anm = (anm + " " if anm else "") + f"Widerspruch: {g['widerspruch']}"
        if g["unsicher"] and not anm:
            anm = "Manuelle Pruefung noetig: KI unsicher oder Extraktion unvollstaendig."
        ergebnis.append({
            "seiten": f"{g['seiten_start']}-{g['seiten_ende']}" if g['seiten_start'] != g['seiten_ende'] else str(g['seiten_start']),
            "seitenanzahl": gesamt,
            **{k: f.get(k) for k in ("rechnungsnummer", "rechnungsdatum", "leistungsdatum_text",
                                    "leistungs_start", "leistungs_ende", "gesamtbetrag", "nettobetrag", "mwst",
                                    "abgegrenzter_betrag", "leistungspositionen", "dokument_typ", "gutschrift_bezug")},
            "widerspruch": g["widerspruch"],
            "unsicher": g["unsicher"],
            "anmerkung": anm,
        })
    return ergebnis
