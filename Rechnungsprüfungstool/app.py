"""Rechnungsprüfungstool — FastAPI-App (lokal + Codespaces-Port, Basic Auth)."""
import json
import os
import secrets
import shutil
from datetime import date

from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import db
import export as export_mod
import pruefung
from extraction import extract_file

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

_password = os.environ.get("RECHNUNGSTOOL_PASSWORD")
if not _password:
    _password = secrets.token_urlsafe(12)
    print(f"[Rechnungspruefungstool] RECHNUNGSTOOL_PASSWORD nicht gesetzt - "
          f"Einmal-Passwort: {_password}")
PASSWORD = _password

security = HTTPBasic()
app = FastAPI(title="Rechnungsprüfungstool")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")


templates.env.filters["de_date"] = pruefung.de_date
templates.env.filters["de_eur"] = pruefung.de_eur

db.init_db()


def check_auth(creds: HTTPBasicCredentials = Depends(security)):
    if not secrets.compare_digest(creds.password, PASSWORD):
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail="Unauthorized",
                            headers={"WWW-Authenticate": "Basic"})


def _iso(d):
    return d.isoformat() if d else None


def pruefe_rechnung(projekt, f):
    """KI-Felder + Projektstichtag -> ampel, abgrenzung, anmerkung, datumswerte."""
    heute = date.today()
    st = pruefung.stichtag(projekt)
    start = ende = None
    # Leistungszeitraum aus Text — reine Bestell-/Auftrags-Segmente ignorieren
    # ("Bestellung 02.10.2026; Lieferung 18.10.2026" -> nur Lieferung zaehlt)
    leis = []
    for seg in pruefung.segmente(f.get("leistungsdatum_text")):
        if pruefung.ist_bestellkontext(seg) or pruefung.ist_kein_leistungskontext(seg):
            continue
        p = pruefung.parse_leistungszeitraum(seg, f.get("rechnungsdatum"), heute)
        if p:
            leis.append(p)
    if f.get("leistungs_start") and f.get("leistungs_ende"):
        try:
            leis.append((date.fromisoformat(f["leistungs_start"]),
                         date.fromisoformat(f["leistungs_ende"])))
        except ValueError:
            pass
    if leis:
        start = min(x[0] for x in leis)
        ende = max(x[1] for x in leis)
    # Positionen vorab parsen: Haben Positionen ein eigenes Datum, werden sie EINZELN
    # abgegrenzt — Kandidaten duerfen dann start/ende NICHT mehr auf min/max aufblasen.
    positionen = pruefung.parse_positionen(f.get("leistungspositionen"))
    pos_mit_datum = [p for p in positionen if p.get("start") or p.get("datum")]
    # ALLE gefundenen Datumsangaben auswerten: aus Kandidaten-Liste UND aus
    # Anmerkung/Widerspruch (Folgeseiten, Lieferscheine, Stempel) — kontextbewusst,
    # Bestelldaten ohne Lieferbezug zaehlen nicht. min/max ueber alle.
    # Kandidaten segmentweise; Segmente MIT Betrag sind Positionen -> nicht ins
    # Gesamtintervall mergen (positionsgenaue Abgrenzung übernimmt die)
    betrag_seg = _re.compile(r"\d[\d.]*,\d{2}\s*(€|EUR|eur)", _re.I)

    def _kandidaten_aus(text):
        out = []
        for seg in pruefung.segmente(text):
            if pruefung.ist_bestellkontext(seg) or pruefung.ist_kein_leistungskontext(seg):
                continue
            if betrag_seg.search(seg):
                continue
            out.extend(pruefung.alle_daten_in_text(seg))
        return out

    kandidaten = []
    for k in (f.get("leistungsdaten_kandidaten") or []):
        kandidaten.extend(_kandidaten_aus(str(k)))
    for t in (f.get("anmerkung") or "", f.get("widerspruch") or "", f.get("leistungsdatum_text") or ""):
        kandidaten.extend(_kandidaten_aus(t))
    # Rechnungsdatum ist nur Leistungsdatum bei explizitem Hinweis im Text
    # ("Lieferdatum entspricht Rechnungsdatum" o.ä.) — sonst verwerfen.
    rd = None
    try:
        rd = date.fromisoformat(f["rechnungsdatum"]) if f.get("rechnungsdatum") else None
    except ValueError:
        rd = None
    text_all = " ".join(str(f.get(k) or "") for k in
                        ("leistungsdatum_text", "anmerkung", "widerspruch")).lower()
    rechn_als_leistung = any(w in text_all for w in
                             ("entspricht", "gleich", "gilt als", "ist das leistungsdatum"))
    if rd and not rechn_als_leistung:
        kandidaten = [k for k in kandidaten if not (k[0] == rd and k[1] == rd)]
    if kandidaten and not pos_mit_datum:
        k_start = min(k[0] for k in kandidaten)
        k_ende = max(k[1] for k in kandidaten)
        start = min(start or k_start, k_start)
        ende = max(ende or k_ende, k_ende)
    if rd and not rechn_als_leistung and not f.get("leistungsdatum_text") and start == rd and ende == rd:
        start = ende = None
    # Unsicher nur wenn gar kein Leistungsdatum gefunden; Widerspruch landet in der Anmerkung.
    unsicher = start is None or ende is None
    betrag, netto, mwst = pruefung.betraege_plausibel(
        pruefung.parse_betrag(f.get("gesamtbetrag")),
        pruefung.parse_betrag(f.get("nettobetrag")),
        pruefung.parse_betrag(f.get("mwst")))
    betrag = betrag or 0.0
    # Positionen mit Datum+Betrag -> positionsgenaue Abgrenzung (nicht pro-rata!)
    _typ = str(f.get("dokument_typ") or "").lower()
    ist_gutschrift = 1 if _typ in ("gutschrift", "anzahlung", "vorauszahlung") else 0
    if positionen:
        ab = pruefung.abgrenzung_positionen(positionen, betrag, st, start, ende)
        pos_datum = [p for p in positionen if p.get("datum")]
        if pos_datum:
            pre = any(p["datum"] < st for p in pos_datum)
            if (start and ende and start < st) or pre:
                farbe = "rot"
            else:
                farbe = "gruen"
        else:
            farbe = pruefung.ampel(start, ende, st, heute, unsicher)
    elif start and ende:
        ab = pruefung.abgrenzung(betrag, start, ende, st)
        farbe = pruefung.ampel(start, ende, st, heute, unsicher)
    else:
        ab = {"n_gesamt": None, "n_pre": None, "n_im_zeitraum": None,
              "betrag_insolvenzforderung": None, "betrag_zahhlbar": None}
        farbe = pruefung.ampel(start, ende, st, heute, unsicher)
    if ist_gutschrift and ab.get("betrag_insolvenzforderung") is not None:
        # Gutschrift: negativ buchen — vor Stichtag mindert nur Insolvenzforderungen,
        # ab Stichtag nur zahlbare Beträge (Verrechnung nur im selben Zeitraum)
        ab = pruefung.gutschrift_abgrenzung(ab)
    hinweis = f.get("anmerkung") or ""
    if start is None:
        hinweis = "Kein Leistungsdatum im Dokument gefunden — Prüffall. " + hinweis
    text = (f.get("leistungsdatum_text") or "").lower()
    aus_anhang = start is not None and (
        not f.get("leistungsdatum_text")
        or any(w in text for w in ("lieferschein", "stempel", "handschrift", "wareneingang", "anhang")))
    if aus_anhang:
        hinweis = ("Kein Leistungsdatum auf der Rechnung selbst; Leistungsdatum aus "
                   "Lieferschein/Stempel/Anhang uebernommen. " + hinweis).strip()
    if f.get("widerspruch"):
        hinweis = (hinweis + " " if hinweis else "") + f"Widerspruch: {f['widerspruch']}"
    hinweis = hinweis[:200]
    if ist_gutschrift:
        art = "Anzahlung" if _typ in ("anzahlung", "vorauszahlung") else "Gutschrift"
        hinweis = (f"{art} — Verrechnung nur mit Belegen desselben Zeitraums: Anteil vor Stichtag "
                   "mindert nur Insolvenzforderungen, Anteil ab Stichtag nur zahlbare Beträge. " + hinweis).strip()
    anm = pruefung.anmerkung(farbe, hinweis, st, start=start, ende=ende,
                             ab=ab if (start and ende) or positionen else None)
    return {
        "positionen_json": json.dumps(positionen, ensure_ascii=False, default=str) if positionen else None,
        "ist_gutschrift": ist_gutschrift,
        "seitenanzahl": f.get("seitenanzahl"),
        "rechnungsnummer": f.get("rechnungsnummer"),
        "rechnungsdatum": f.get("rechnungsdatum"),
        "leistungsdatum_text": f.get("leistungsdatum_text"),
        "leistungs_start": _iso(start), "leistungs_ende": _iso(ende),
        "leistungstage_gesamt": ab["n_gesamt"],
        "leistungstage_vor_stichtag": ab["n_pre"],
        "gesamtbetrag": betrag,
        "nettobetrag": netto,
        "mwst": mwst,
        "betrag_insolvenzforderung": ab["betrag_insolvenzforderung"],
        "betrag_zahhlbar": ab["betrag_zahhlbar"],
        "ampel": farbe,
        "ki_anmerkung": anm,
    }


@app.get("/", response_class=HTMLResponse)
def projektliste(request: Request, q: str = "", datum: str = "", partner: str = "", berater: str = "",
                archiviert: str = "", auth=Depends(check_auth)):
    projekte = db.list_projekte()
    if not archiviert:
        projekte = [p for p in projekte if not p.get("archiviert")]
    if q:
        projekte = [p for p in projekte if q.lower() in (p["name"] or "").lower()]
    if datum:
        projekte = [p for p in projekte if datum in (p.get("datum_antragsstellung") or "", p.get("datum_eroeffnung") or "")]
    if partner:
        projekte = [p for p in projekte if partner.lower() in (p.get("partner") or "").lower()]
    if berater:
        projekte = [p for p in projekte if berater.lower() in (p.get("berater") or "").lower()]
    for p in projekte:
        p["zahllaeufe"] = []
        for z in db.list_zahllaeufe(p["id"]):
            p["zahllaeufe"].append({**z, "s": _zahllauf_summen(db.list_rechnungen(z["id"]))})
    return templates.TemplateResponse(request, "projekte.html", {
        "request": request, "projekte": projekte, "q": q, "datum": datum,
        "partner": partner, "berater": berater, "archiviert": archiviert})


@app.post("/projekt/{pid}/archivieren")
def projekt_archivieren(pid: int, auth=Depends(check_auth)):
    db.update_projekt(pid, {"archiviert": 1})
    return RedirectResponse("/", status_code=303)


@app.post("/projekt/{pid}/aktivieren")
def projekt_aktivieren(pid: int, auth=Depends(check_auth)):
    db.update_projekt(pid, {"archiviert": 0})
    return RedirectResponse("/", status_code=303)


@app.post("/projekte")
def projekt_anlegen(name: str = Form(...), antrag: str = Form(...),
                     eroeffnung: str = Form(""), partner: str = Form(""), berater: str = Form(""),
                     auth=Depends(check_auth)):
    pid = db.create_projekt(name, antrag, eroeffnung or None, partner=partner, berater=berater)
    return RedirectResponse(f"/projekt/{pid}", status_code=303)


@app.get("/projekt/{pid}/edit", response_class=HTMLResponse)
def projekt_edit_form(request: Request, pid: int, auth=Depends(check_auth)):
    return templates.TemplateResponse(request, "projekt_edit.html", {
        "request": request, "projekt": db.get_projekt(pid)})


@app.post("/projekt/{pid}/edit")
def projekt_edit(pid: int, name: str = Form(...), antrag: str = Form(...),
                 eroeffnung: str = Form(""), partner: str = Form(""), berater: str = Form(""),
                 auth=Depends(check_auth)):
    db.update_projekt(pid, {"name": name, "datum_antragsstellung": antrag,
                            "datum_eroeffnung": eroeffnung or None, "partner": partner, "berater": berater})
    return RedirectResponse(f"/projekt/{pid}", status_code=303)


@app.get("/zahllauf/{zid}/edit", response_class=HTMLResponse)
def zahllauf_edit_form(request: Request, zid: int, auth=Depends(check_auth)):
    z = db.get_zahllauf(zid)
    return templates.TemplateResponse(request, "zahllauf_edit.html", {
        "request": request, "zahllauf": z, "projekt": db.get_projekt(z["projekt_id"])})


@app.post("/zahllauf/{zid}/edit")
def zahllauf_edit(zid: int, name: str = Form(...), typ: str = Form(...), auth=Depends(check_auth)):
    db.update_zahllauf(zid, name=name, typ=typ)
    return RedirectResponse(f"/zahllauf/{zid}", status_code=303)


@app.get("/projekt/{pid}", response_class=HTMLResponse)
def projekt_detail(request: Request, pid: int, auth=Depends(check_auth)):
    projekt = db.get_projekt(pid)
    zahllaeufe = db.list_zahllaeufe(pid)
    for z in zahllaeufe:
        rechnungen = db.list_rechnungen(z["id"])
        z["anzahl_rechnungen"] = len(rechnungen)
        z["ampeln"] = {
            f: sum(1 for r in rechnungen if (r.get("ampel") or "in_verarbeitung") == f)
            for f in ("rot", "gelb", "gruen", "in_verarbeitung")
        }
        z["s"] = _zahllauf_summen(rechnungen)
    return templates.TemplateResponse(request, "projekt_detail.html", {
        "request": request, "projekt": projekt, "zahllaeufe": zahllaeufe})


@app.post("/projekt/{pid}/zahllaeufe")
def zahllauf_anlegen(pid: int, name: str = Form(...), typ: str = Form(...),
                     auth=Depends(check_auth)):
    zid = db.create_zahllauf(pid, name, typ)
    return RedirectResponse(f"/zahllauf/{zid}", status_code=303)


@app.get("/zahllauf/{zid}", response_class=HTMLResponse)
def zahllauf_detail(request: Request, zid: int, auth=Depends(check_auth)):
    z = db.get_zahllauf(zid)
    projekt = db.get_projekt(z["projekt_id"])
    rechnungen = db.list_rechnungen(zid)
    for r in rechnungen:
        r["netto_eff"] = pruefung.eff_netto(r)
        r["brutto_eff"] = pruefung.eff_betrag(r)
    uebersicht = {"rot": [], "gelb": [], "gruen": [], "in_verarbeitung": []}
    for r in rechnungen:
        key = r.get("ampel") or ("in_verarbeitung" if r.get("status") == "in_verarbeitung" else "gelb")
        uebersicht.setdefault(key, []).append(r)

    def _sum(liste, attr):
        return round(sum((r.get(attr) or 0) for r in liste), 2)

    def _sum_netto(liste):
        return round(sum(pruefung.eff_netto(r) for r in liste), 2)

    summen = {f: {"anzahl": len(l), "gesamt": round(sum(pruefung.eff_betrag(r) for r in l), 2),
                  "insolvenz": _sum(l, "betrag_insolvenzforderung"),
                  "netto": _sum_netto(l)}
              for f, l in uebersicht.items()}
    ungeprueft = sum(1 for r in rechnungen if r.get("status") in UNGEPRUEFTE_STATUS)
    return templates.TemplateResponse(request, "zahllauf_detail.html", {
        "request": request, "projekt": projekt, "zahllauf": z,
        "rechnungen": rechnungen, "uebersicht": uebersicht, "summen": summen,
        "ungeprueft": ungeprueft, "fortschritt": fortschritt(rechnungen)})


def _verarbeite_eine_datei(zid, projekt, dateiname, rid):
    import hashlib
    path = os.path.join(UPLOAD_DIR, str(zid), dateiname)
    try:
        with open(path, "rb") as fh:
            datei_hash = hashlib.md5(fh.read()).hexdigest()
        try:
            extrahiert = extract_file(path)
        except Exception as e:
            extrahiert = [{"unsicher": True, "anmerkung":
                           f"Manuelle Pruefung noetig: Datei nicht lesbar ({type(e).__name__})."}]
        for i, f in enumerate(extrahiert):
            felder = pruefe_rechnung(projekt, f)
            felder["status"] = "manuelle_pruefung" if f.get("unsicher") else "offen"
            felder["datei_hash"] = datei_hash
            dup = db.find_duplikat(projekt["id"], datei_hash=datei_hash, exclude_zahllauf_id=zid)
            if not dup and f.get("rechnungsnummer"):
                dup = db.find_duplikat(projekt["id"], rechnungsnummer=f["rechnungsnummer"], exclude_zahllauf_id=zid)
            if not dup and f.get("gesamtbetrag") is not None and felder.get("leistungs_start"):
                dup = db.find_duplikat(projekt["id"], gesamtbetrag=felder["gesamtbetrag"],
                                       leistungs_start=felder["leistungs_start"], exclude_zahllauf_id=zid)
            if dup:
                felder["ampel"] = "gelb"
                felder["status"] = "manuelle_pruefung"
                status_txt = {"freigegeben": "damals FREIGEGEBEN", "nicht_freigegeben": "damals NICHT FREIGEGEBEN",
                              "abzugrenzen": "damals ABZUGRENZEN"}.get(dup.get("status"), f"damals Status '{dup.get('status')}'")
                felder["ki_anmerkung"] = (
                    f"DUPLIKAT: Beleg war bereits am {dup['upload_am']} in Zahllauf "
                    f"'{dup['zahllauf_name']}' ({dup['dateiname']}) — {status_txt}. " + (felder["ki_anmerkung"] or "")).strip()
            if i == 0:
                db.update_rechnung_felder(rid, felder)
            else:
                db.insert_rechnung(zid, dateiname, felder)
    except Exception as e:
        # nie ewig "in_verarbeitung" hängen bleiben
        try:
            db.update_rechnung_felder(rid, {
                "status": "manuelle_pruefung", "ampel": "gelb",
                "ki_anmerkung": f"Fehler bei der Verarbeitung: {type(e).__name__}: {e}"})
        except Exception:
            pass


def verarbeite_upload(zid, dateinamen, projekt_id):
    """Läuft in eigenem Thread im Hintergrund: KI-Extraktion + Prüfung, Dateien parallel."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    def _run():
        projekt = db.get_projekt(projekt_id)
        with ThreadPoolExecutor(max_workers=4) as ex:
            list(ex.map(lambda t: _verarbeite_eine_datei(zid, projekt, t[0], t[1]), dateinamen))

    threading.Thread(target=_run, daemon=True).start()


@app.post("/zahllauf/{zid}/abschliessen")
def zahllauf_abschliessen(zid: int, auth=Depends(check_auth)):
    """Zahllauf abschließen — nur wenn alle Rechnungen bearbeitet (freigegeben/nicht freigegeben/abzugrenzen)."""
    z = db.get_zahllauf(zid)
    rechnungen = db.list_rechnungen(zid)
    ungeprueft = [r for r in rechnungen if r.get("status") in UNGEPRUEFTE_STATUS]
    if ungeprueft:
        return RedirectResponse(f"/zahllauf/{zid}", status_code=303)
    from datetime import datetime
    db.update_zahllauf(zid, abgeschlossen=1, abgeschlossen_am=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    # zur Projektübersicht (Landingpage) — dort aktualisiert sich der Status sofort
    return RedirectResponse("/", status_code=303)


@app.post("/zahllauf/{zid}/wieder_oeffnen")
def zahllauf_wieder_oeffnen(zid: int, auth=Depends(check_auth)):
    z = db.get_zahllauf(zid)
    db.update_zahllauf(zid, abgeschlossen=0, abgeschlossen_am=None)
    return RedirectResponse("/", status_code=303)


@app.post("/zahllauf/{zid}/upload")
async def upload(zid: int, files: list[UploadFile] = File(...), auth=Depends(check_auth)):
    ziel_dir = os.path.join(UPLOAD_DIR, str(zid))
    os.makedirs(ziel_dir, exist_ok=True)
    z = db.get_zahllauf(zid)
    dateinamen = []
    for uf in files:
        path = os.path.join(ziel_dir, uf.filename)
        with open(path, "wb") as f:
            shutil.copyfileobj(uf.file, f)
        if path.lower().endswith(".pdf"):
            try:
                bereinige_pdf(path, path)  # alte Markierungen aus der Datei entfernen
            except Exception:
                pass
        rid = db.insert_rechnung(zid, uf.filename, {"status": "in_verarbeitung"})
        dateinamen.append((uf.filename, rid))
    verarbeite_upload(zid, dateinamen, z["projekt_id"])
    return RedirectResponse(f"/zahllauf/{zid}", status_code=303)


@app.get("/zahllauf/{zid}/dateien", response_class=HTMLResponse)
def dateien(request: Request, zid: int, ampel: str = "alle", rid: int | None = None, auth=Depends(check_auth)):
    z = db.get_zahllauf(zid)
    projekt = db.get_projekt(z["projekt_id"])
    rechnungen = db.list_rechnungen(zid)
    counts = {"alle": len(rechnungen), "rot": 0, "gelb": 0, "gruen": 0, "in_verarbeitung": 0}
    for r in rechnungen:
        key = r.get("ampel") or ("in_verarbeitung" if r.get("status") == "in_verarbeitung" else "gelb")
        counts[key if key in counts else "gelb"] = counts.get(key if key in counts else "gelb", 0) + 1
    if ampel in ("rot", "gelb", "gruen", "in_verarbeitung"):
        gefiltert = [r for r in rechnungen
                     if (r.get("ampel") or ("in_verarbeitung" if r.get("status") == "in_verarbeitung" else "gelb")) == ampel]
    else:
        gefiltert = rechnungen
        ampel = "alle"
    selected = db.get_rechnung(rid) if rid else (gefiltert[0] if gefiltert else None)
    if selected is not None:
        selected["netto_eff"] = pruefung.eff_netto(selected)
        selected["brutto_eff"] = pruefung.eff_betrag(selected)
        try:
            import pymupdf
            _p = os.path.join(UPLOAD_DIR, str(selected["zahllauf_id"]), selected["dateiname"])
            _d = pymupdf.open(_p)
            selected["scan"] = 1 if not any(pg.get_text().strip() for pg in _d) else 0
            _d.close()
        except Exception:
            selected["scan"] = 0
    in_arbeit = counts.get("in_verarbeitung", 0) > 0
    return templates.TemplateResponse(request, "dateien.html", {
        "request": request, "projekt": projekt, "zahllauf": z,
        "rechnungen": gefiltert, "ampel": ampel, "counts": counts,
        "selected": selected, "in_arbeit": in_arbeit,
        "fortschritt": fortschritt(rechnungen)})


AMPEL_FARBE = {"rot": (0.85, 0.1, 0.1), "gelb": (0.95, 0.75, 0.0), "gruen": (0.0, 0.6, 0.0)}


import re as _re

DATUM_RE = _re.compile(r"\b\d{1,2}\.\d{1,2}\.\d{2,4}\b")
MONAT_RE = _re.compile(r"\b(Januar|Februar|März|Maerz|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)\s+\d{4}\b", _re.I)
BETRAG_RE = _re.compile(r"\b\d[\d.,]*\s*(?:EUR|€)\b", _re.I)


def bereinige_pdf(src, dst):
    """Entfernt ALLE Annotationen/ Markierungen aus einem PDF (Original bleibt sauber)."""
    import pymupdf
    doc = pymupdf.open(src)
    for page in doc:
        for annot in list(page.annots() or []):
            page.delete_annot(annot)
    doc.save(dst, garbage=4, deflate=True)
    doc.close()


def _merge_rects(rects):
    """Überlappende/doppelte Rects zu einer sauberen Liste mergen (keine Doppel-Markierung)."""
    import pymupdf
    out = []
    for r in sorted(rects, key=lambda x: (x.y0, x.x0)):
        r = pymupdf.Rect(r)
        merged = False
        for i, o in enumerate(out):
            if r.intersects(o):
                out[i] = o | r  # Union
                merged = True
                break
        if not merged:
            out.append(r)
    # nach dem Mergen evtl. entstandene neue Überlappungen nochmal glätten
    changed = True
    while changed:
        changed = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                if out[i].intersects(out[j]):
                    out[i] = out[i] | out[j]
                    del out[j]
                    changed = True
                    break
            if changed:
                break
    return out


def markiere_pdf(src, r):
    """Markiert im PDF NUR das Leistungsdatum/-zeitraum (inkl. Label) in Ampel-Farbe.
    Rechnungsdatum nur, wenn es als Leistungsdatum verwendet wurde. Andere Daten
    (z. B. 'zahlbar bis', Bestelldatum) werden NICHT markiert.
    Ergebnis nur im Speicher (Bytes) — wird NIE in der Datei gespeichert."""
    import pymupdf
    farbe = AMPEL_FARBE.get(r.get("ampel") or "gelb", AMPEL_FARBE["gelb"])
    suchbegriffe = set()
    for key in ("leistungsdatum_text", "leistungs_start", "leistungs_ende"):
        v = r.get(key)
        if v:
            suchbegriffe.add(str(v))
            if "-" in str(v) and len(str(v)) == 10:
                y, m, d = str(v).split("-")
                suchbegriffe.add(f"{d}.{m}.{y}")
    # Rechnungsdatum nur markieren, wenn es als Leistungsdatum genutzt wurde
    if r.get("rechnungsdatum") and r.get("leistungs_start") == r.get("rechnungsdatum"):
        v = str(r["rechnungsdatum"])
        suchbegriffe.add(v)
        y, m, d = v.split("-")
        suchbegriffe.add(f"{d}.{m}.{y}")
    for begriff in ("Leistungszeitraum", "Leistungsdatum", "Lieferdatum",
                    "Wareneingang", "gem. Lieferschein", "lt. Lieferschein", "Lieferschein"):
        suchbegriffe.add(begriff)
    doc = pymupdf.open(src)
    gesamt_annot = 0
    for page in doc:
        text = page.get_text()
        # Monats-/Jahresangaben (z. B. "Oktober 2026") als Zeitraum markieren
        treffer = [m.group(0) for m in MONAT_RE.finditer(text)]
        treffer += sorted(suchbegriffe, key=len, reverse=True)
        rects = []
        for begriff in treffer:
            for rect in page.search_for(begriff):
                rects.append(rect)
        rects = _merge_rects(rects)
        for rect in rects:
            annot = page.add_highlight_annot(rect)
            annot.set_colors(stroke=farbe)
            annot.update()
            gesamt_annot += 1
    # Fallback: kein Text im PDF matchbar (z. B. Scan) -> farbige Notiz oben auf
    # Seite 1, damit IMMER eine Markierung sichtbar ist (auch ohne Leistungsdatum)
    if gesamt_annot == 0:
        page = doc[0]
        if r.get("leistungs_start") or r.get("leistungsdatum_text"):
            label = f"Ampel {r.get('ampel')}: Leistungsdatum {r.get('leistungs_start') or r.get('leistungsdatum_text')}"
        else:
            label = f"Ampel {r.get('ampel')}: kein Leistungsdatum im Text gefunden (Scan?) — Prüffall"
        annot = page.add_freetext_annot(pymupdf.Rect(40, 30, 620, 55), label,
                                        fontsize=11, text_color=farbe)
        annot.update()
    return doc.tobytes()


@app.get("/rechnung/{rid}/bild")
def rechnung_bild(rid: int, page: int = 1, auth=Depends(check_auth)):
    """Rendert eine PDF-Seite als PNG (mit Markierungen, nur in-memory) — für Scans,
    die im Browser nicht als PDF angezeigt werden."""
    from fastapi.responses import Response
    import pymupdf
    r = db.get_rechnung(rid)
    path = os.path.join(UPLOAD_DIR, str(r["zahllauf_id"]), r["dateiname"])
    ext = os.path.splitext(r["dateiname"])[1].lower()
    if ext != ".pdf":
        return FileResponse(path, media_type="image/*")
    tmp = markiere_pdf(path, r)
    doc = pymupdf.open(stream=tmp, filetype="pdf")
    p = doc[min(max(page, 1), doc.page_count) - 1]
    pix = p.get_pixmap(matrix=pymupdf.Matrix(2, 2))
    doc.close()
    return Response(pix.tobytes("png"), media_type="image/png")


@app.get("/rechnung/{rid}/datei")
def rechnung_datei(rid: int, auth=Depends(check_auth)):
    import io
    from fastapi.responses import StreamingResponse
    r = db.get_rechnung(rid)
    path = os.path.join(UPLOAD_DIR, str(r["zahllauf_id"]), r["dateiname"])
    ext = os.path.splitext(r["dateiname"])[1].lower()
    if ext == ".pdf":
        try:
            pdf_bytes = markiere_pdf(path, r)  # nur im Speicher, nie gespeichert
            return StreamingResponse(io.BytesIO(pdf_bytes), media_type="application/pdf",
                                     headers={"Content-Disposition": f'inline; filename="{r["dateiname"]}"'})
        except Exception:
            pass  # Original ausliefern
    media = "application/pdf" if ext == ".pdf" else "image/*"
    return FileResponse(path, media_type=media, filename=r["dateiname"],
                        content_disposition_type="inline")


@app.post("/rechnung/{rid}/freigeben")
def freigeben(rid: int, auth=Depends(check_auth)):
    r = db.get_rechnung(rid)
    # freigegeben -> immer gruen (egal ob vorher rot/gelb/gruen)
    db.update_review(rid, "freigegeben", felder={"ampel": "gruen"})
    return _redirect_naechste_rechnung(r)


@app.post("/rechnung/{rid}/nicht_freigeben")
def nicht_freigeben(rid: int, auth=Depends(check_auth)):
    r = db.get_rechnung(rid)
    felder = {}
    if r.get("ampel") != "rot":
        felder["ampel"] = "rot"  # nicht freigegeben = Insolvenzforderung (ggf. mit Abgrenzungsvorschlag)
    db.update_review(rid, "nicht_freigegeben", felder=felder or None)
    return _redirect_naechste_rechnung(r)


@app.post("/rechnung/{rid}/abzugrenzen")
def abzugrenzen(rid: int, betrag_insolvenzforderung: str = Form(""),
                 betrag_zahhlbar: str = Form(""), auth=Depends(check_auth)):
    """Abgrenzung (Vorschlag) speichern - Beträge opcional manuell geändert."""
    r = db.get_rechnung(rid)
    felder = {}
    for key, val in (("betrag_insolvenzforderung", betrag_insolvenzforderung),
                     ("betrag_zahhlbar", betrag_zahhlbar)):
        if val:
            parsed = pruefung.parse_betrag(val)
            if parsed is not None:
                felder[key] = parsed
    db.update_review(rid, "abzugrenzen", korrektur=felder or None, felder=felder or None)
    return _redirect_naechste_rechnung(r)


@app.get("/rechnung/{rid}", response_class=HTMLResponse)
def rechnung_detail(request: Request, rid: int, auth=Depends(check_auth)):
    r = db.get_rechnung(rid)
    z = db.get_zahllauf(r["zahllauf_id"])
    return templates.TemplateResponse(request, "rechnung_detail.html", { "r": r, "zahllauf": z})


@app.post("/rechnung/{rid}/review")
def review(rid: int, status: str = Form(...),
           rechnungsnummer: str = Form(""), rechnungsdatum: str = Form(""),
           leistungsdatum_text: str = Form(""), gesamtbetrag: str = Form(""),
           nettobetrag: str = Form(""), mwst: str = Form(""),
           ampel: str = Form(""), ki_anmerkung: str = Form(""),
           auth=Depends(check_auth)):
    r = db.get_rechnung(rid)
    felder = {}
    if rechnungsnummer:
        felder["rechnungsnummer"] = rechnungsnummer
    if rechnungsdatum:
        felder["rechnungsdatum"] = rechnungsdatum
    if leistungsdatum_text:
        felder["leistungsdatum_text"] = leistungsdatum_text
    g = pruefung.parse_betrag(gesamtbetrag) if gesamtbetrag else None
    n = pruefung.parse_betrag(nettobetrag) if nettobetrag else None
    m = pruefung.parse_betrag(mwst) if mwst else None
    g, n, m = pruefung.betraege_plausibel(
        g if g is not None else r.get("gesamtbetrag"),
        n if n is not None else r.get("nettobetrag"),
        m if m is not None else r.get("mwst"))
    if gesamtbetrag:
        felder["gesamtbetrag"] = g
    if nettobetrag:
        felder["nettobetrag"] = n
    if mwst:
        felder["mwst"] = m
    if ampel:
        felder["ampel"] = ampel
    if ki_anmerkung:
        felder["ki_anmerkung"] = ki_anmerkung
    db.update_review(rid, status, korrektur=felder or None, felder=felder or None)
    return _redirect_naechste_rechnung(r)


UNGEPRUEFTE_STATUS = ("offen", "in_verarbeitung", "manuelle_pruefung")


def _redirect_naechste_rechnung(r):
    """Nach dem Bearbeiten automatisch zur nächsten Rechnung springen:
    zuerst die nächste UNGEPRÜFTE, sonst die nächste in der Liste."""
    zid = r["zahllauf_id"]
    recs = db.list_rechnungen(zid)  # ORDER BY id DESC
    naechste = next((x["id"] for x in recs
                     if x["id"] != r["id"] and x.get("status") in UNGEPRUEFTE_STATUS), None)
    if naechste is None:
        ids = [x["id"] for x in recs]
        if r["id"] in ids:
            i = ids.index(r["id"])
            naechste = ids[i + 1] if i + 1 < len(ids) else None
    url = f"/zahllauf/{zid}/dateien"
    if naechste is not None:
        url += f"?rid={naechste}"
    return RedirectResponse(url, status_code=303)


def _netto_eff(r):
    """Netto pro Rechnung: Nettobetrag, sonst Brutto minus MwSt, sonst Brutto."""
    return pruefung.netto_eff(r)


def _zahllauf_summen(recs):
    """Summen pro Zahllauf: brutto/netto gesamt und pro Ampel (brutto+netto)."""
    def s(key, pred=lambda r: True):
        return round(sum(r.get(key) or 0 for r in recs if pred(r)), 2)
    def netto(pred=lambda r: True):
        return round(sum(_netto_eff(r) for r in recs if pred(r)), 2)
    out = {"anzahl": len(recs), "brutto": s("gesamtbetrag"), "netto": netto()}
    for f in ("rot", "gelb", "gruen"):
        pred = (lambda f: lambda r: r.get("ampel") == f)(f)
        out[f] = round(sum(pruefung.eff_betrag(r) for r in recs if pred(r)), 2)
        out[f + "_netto"] = netto(pred)
    frei = (lambda r: r.get("status") == "freigegeben")
    out["frei_brutto"] = round(sum(pruefung.eff_betrag(r) for r in recs if frei(r)), 2)
    out["frei_netto"] = netto(frei)
    out["offen"] = sum(1 for r in recs if r.get("status") in UNGEPRUEFTE_STATUS)
    return out


def fortschritt(rechnungen):
    """x von y freigegeben + Beträge."""
    gesamt = len(rechnungen)
    frei = [r for r in rechnungen if r.get("status") == "freigegeben"]
    return {
        "gesamt": gesamt, "freigegeben": len(frei),
        "summe_gesamt": round(sum(pruefung.eff_betrag(r) for r in rechnungen), 2),
        "summe_freigegeben": round(sum(pruefung.eff_betrag(r) for r in frei), 2),
        "summe_nicht_freigegeben": round(sum(pruefung.eff_betrag(r) for r in rechnungen if r.get("status") != "freigegeben"), 2),
    }


@app.get("/zahllauf/{zid}/export.xlsx")
def export_xlsx(request: Request, zid: int, auth=Depends(check_auth)):
    z = db.get_zahllauf(zid)
    projekt = db.get_projekt(z["projekt_id"])
    rechnungen = db.list_rechnungen(zid)
    ungeprueft = [r for r in rechnungen if r.get("status") in UNGEPRUEFTE_STATUS]
    if ungeprueft:
        return templates.TemplateResponse(request, "export_blockiert.html", {
            "request": request, "zahllauf": z, "anzahl": len(ungeprueft),
            "gesamt": len(rechnungen)}, status_code=409)
    out = os.path.join(UPLOAD_DIR, f"export_zahllauf_{zid}.xlsx")
    export_mod.export_zahllauf_xlsx(rechnungen, projekt, z, out)
    from datetime import datetime
    db.update_zahllauf(zid, export_am=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    return FileResponse(out, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        filename=f"{z['name'] or 'zahllauf'}.xlsx")
