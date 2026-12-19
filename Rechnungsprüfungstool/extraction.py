"""KI-Extraktion: alle Seiten eines PDFs/Bilds per Mistral Vision auslesen.

Sammel-PDFs werden anhand erkannter Rechnungsgrenzen in Einzelrechnungen gesplittet.
Der API-Key kommt aus MISTRAL_API_KEY (Env) oder ~/.vibe/.env und wird nie geloggt.
"""
import base64
import json
import os
import re

import pymupdf

EXTRAKTION_PROMPT = """Du bist Experte fuer Rechnungspruefung im Insolvenzrecht.
Analysiere ALLE angehängten Seiten (Rechnung inkl. Anhänge wie Lieferscheine,
Mails, Stempel und handschriftliche Notizen). Seite {seitenindex} von {gesamtseiten}.

Suche zuerst nach dem Leistungsdatum/-zeitraum (auch Lieferdatum, Zeitpunkt etc. -
meist dasselbe). Steht "Lieferdatum entspricht Rechnungsdatum", ist das Rechnungsdatum
das Leistungsdatum. Werte auch Daten in Leistungsnachweisen aus, die auf das
Leistungsdatum rückschliessen lassen.

Gib NUR ein JSON-Objekt zurueck:
{
  "neue_rechnung_beginnt": true/false,   // startet auf dieser Seite eine NEUE Rechnung?
  "rechnungsnummer": "..." oder null,
  "rechnungsdatum": "JJJJ-MM-TT" oder null,
  "leistungsdatum_text": "Originaltext z.B. 'Oktober 2026'" oder null,
  "leistungs_start": "JJJJ-MM-TT" oder null,
  "leistungs_ende": "JJJJ-MM-TT" oder null,
  "gesamtbetrag": Zahl oder null,
  "abgegrenzter_betrag": Zahl oder null,
  "widerspruch": "konkrete Beschreibung, wenn Anhang von der Rechnung abweicht" oder null,
  "unsicher": true/false,
  "anmerkung": "deine Anmerkung/Einschaetzung, worauf sie sich bezieht"
}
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


def _vision_json(prompt, images, seitenindex, vision_fn=None, client=None):
    """Ein Vision-Call; gibt geparstes JSON-dict zurück. vision_fn für Tests."""
    if vision_fn is not None:
        return vision_fn(prompt, images, seitenindex)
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
    if isinstance(raw, list):  # SDK v3: content ist eine Liste von Chunks
        text = "".join(c.get("text", "") if isinstance(c, dict) else getattr(c, "text", "") for c in raw)
    else:
        text = raw or ""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0) if m else text)


def extract_file(path, vision_fn=None, client=None):
    """Extrahiert aus einer Datei eine Liste von Rechnungs-Dicts (Sammel-PDF -> mehrere)."""
    bilder = _seiten_als_b64_bilder(path)
    gesamt = len(bilder)
    gruppen = []  # Liste von dicts
    akt = None
    for i, img in enumerate(bilder):
        prompt = (EXTRAKTION_PROMPT
                  .replace("{seitenindex}", str(i + 1))
                  .replace("{gesamtseiten}", str(gesamt)))
        try:
            daten = _vision_json(prompt, [img], i, vision_fn=vision_fn, client=client)
        except Exception as e:
            daten = {"neue_rechnung_beginnt": True, "unsicher": True,
                     "anmerkung": f"Manuelle Pruefung noetig: KI-Extraktion auf Seite {i+1} fehlgeschlagen ({type(e).__name__})."}
        if akt is None or daten.get("neue_rechnung_beginnt"):
            akt = {"seiten_start": i + 1, "seiten_ende": i + 1, "felder": {},
                   "widerspruch": None, "unsicher": False, "anmerkung": []}
            gruppen.append(akt)
        else:
            akt["seiten_ende"] = i + 1
        f = akt["felder"]
        for k in ("rechnungsnummer", "rechnungsdatum", "leistungsdatum_text",
                  "leistungs_start", "leistungs_ende", "gesamtbetrag", "abgegrenzter_betrag"):
            if daten.get(k) is not None and f.get(k) is None:
                f[k] = daten[k]
        if daten.get("widerspruch"):
            akt["widerspruch"] = daten["widerspruch"]
            akt["unsicher"] = True
        if daten.get("unsicher"):
            akt["unsicher"] = True
        if daten.get("anmerkung"):
            akt["anmerkung"].append(daten["anmerkung"])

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
                                    "leistungs_start", "leistungs_ende", "gesamtbetrag",
                                    "abgegrenzter_betrag")},
            "widerspruch": g["widerspruch"],
            "unsicher": g["unsicher"],
            "anmerkung": anm,
        })
    return ergebnis
