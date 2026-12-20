"""Prüflogik: Leistungszeitraum parsen, Ampel bestimmen, Betrag taggenau abgrenzen."""
import re
from datetime import date, timedelta

MONATE = {
    "januar": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5,
    "juni": 6, "juli": 7, "august": 8, "september": 9, "oktober": 10,
    "november": 11, "dezember": 12,
}

DATUM = r"(\d{1,2})\.(\d{1,2})\.(\d{4})"


def _d(m, t, j):
    return date(int(j), int(t), int(m))


def tage_inkl(start, ende):
    """Anzahl Kalendertage inkl. beider Grenzen."""
    return (ende - start).days + 1


def parse_leistungszeitraum(text, rechnungsdatum=None, heute=None):
    """Parst eine Leistungszeitraum-Angabe zu (start, ende) als date.

    Unterstützt: 'TT.MM.JJJJ-TT.MM.JJJJ' (auch mit –), 'Oktober 2026',
    'KW 42 2026', 'Q4 2026', '2026', einzelnes Datum 'am TT.MM.JJJJ',
    'sofort' (-> Rechnungsdatum). Unbekannt -> None.
    """
    if not text:
        return None
    t = text.strip().lower()

    m = re.search(rf"{DATUM}\s*(?:bis|[-–—])\s*{DATUM}", t)
    if m:
        return _d(m.group(1), m.group(2), m.group(3)), _d(m.group(4), m.group(5), m.group(6))

    # "01.10.-31.10.2026" / "01.10. bis 31.10.2026" (Jahr nur am Ende)
    m = re.search(rf"(\d{{1,2}})\.(\d{{1,2}})\.?\s*(?:bis|[-–—])\s*(\d{{1,2}})\.(\d{{1,2}})\.(\d{{4}})", t)
    if m:
        return _d(m.group(1), m.group(2), m.group(5)), _d(m.group(3), m.group(4), m.group(5))

    m = re.search(rf"({MONATE_KEYS})\s+(\d{{4}})", t)
    if m:
        monat = MONATE[m.group(1)]
        jahr = int(m.group(2))
        start = date(jahr, monat, 1)
        ende = date(jahr + (monat == 12), 1 if monat == 12 else monat + 1, 1) - timedelta(days=1)
        return start, ende

    m = re.search(r"kw\s*(\d{1,2})\s*(\d{4})", t)
    if m:
        start = date.fromisocalendar(int(m.group(2)), int(m.group(1)), 1)
        return start, start + timedelta(days=6)

    m = re.search(r"q([1-4])\s*(\d{4})", t)
    if m:
        q, jahr = int(m.group(1)), int(m.group(2))
        start = date(jahr, 3 * q - 2, 1)
        ende = date(jahr + (q == 4), 1 if q == 4 else 3 * q + 1, 1) - timedelta(days=1)
        return start, ende

    if re.fullmatch(r"\d{4}", t.strip()):
        jahr = int(t.strip())
        return date(jahr, 1, 1), date(jahr, 12, 31)

    m = re.search(rf"{DATUM}", t)
    if m:
        d = _d(m.group(1), m.group(2), m.group(3))
        return d, d

    if t in ("sofort", "ab sofort") and rechnungsdatum:
        y, mo, d = map(int, rechnungsdatum.split("-"))
        dd = date(y, mo, d)
        return dd, dd

    return None


MONATE_KEYS = "|".join(MONATE.keys())


def alle_daten_in_text(text):
    """Alle Datumsangaben/Zeiträume in einem Text als Liste von (start, ende)."""
    if not text:
        return []
    out = []
    p = parse_leistungszeitraum(text)
    if p:
        out.append(p)
    for m in re.finditer(DATUM, text):
        d = _d(m.group(1), m.group(2), m.group(3))
        if (d, d) not in out:
            out.append((d, d))
    return out


BESTELL_RE = re.compile(r"bestell|auftragsdatum|datum der bestellung|bestellt am", re.I)
LIEFER_RE = re.compile(r"liefer|leistung|wareneingang|lieferschein|stichtag|rechnungsdatum.*(entspricht|gleich)", re.I)
# Verlade/Anlieferung/Bereitstellung ist KEINE erbrachte Leistung — nur Wareneingang/Verbrauch/Montage zählt
NICHT_LEISTUNG_RE = re.compile(r"anliefer|verlad|bereitstellung|abholung|transport", re.I)
Echte_LEISTUNG_RE = re.compile(r"wareneingang|eingang|verbrauch|montage|installation|entladung|leistung erbracht|erbracht", re.I)


def ist_kein_leistungskontext(seg):
    """Segment beschreibt nur Anlieferung/Verladen/Transport (keine Leistung)."""
    return bool(NICHT_LEISTUNG_RE.search(seg)) and not Echte_LEISTUNG_RE.search(seg)


def segmente(text):
    """Text in Segmente (Sätze/Zeilen/Aufzählungspunkte) splitten."""
    if not text:
        return []
    return [s.strip() for s in re.split(r"[;\n\r]+|(?<=[.!?])\s+|\s+-\s+", str(text)) if s.strip()]


def ist_bestellkontext(seg):
    """Segment enthält nur Bestell-/Auftragsbezug (keinen Liefer-/Leistungsbezug)."""
    return bool(BESTELL_RE.search(seg)) and not LIEFER_RE.search(seg)


def _datum_kontext_ok(seg, m):
    """Zerlegt das Segment an Trennern (, ; :) und prueft den Teil, in dem das Datum
    steht: Bestellkontext oder reine Anlieferung/Verladung (ohne Entladung/Wareneingang)
    -> Datum ignorieren. 'Verladung 08.10.2026, Entladung 20.10.2026' -> nur 20.10.;
    '02.10.2026 (Bestelldatum ...)' -> ignoriert."""
    start = 0
    for t in re.finditer(r"[,;:]", seg[:m.start()]):
        start = t.end()
    end = len(seg)
    mt = re.search(r"[,;:]", seg[m.end():])
    if mt:
        end = m.end() + mt.start()
    teil = seg[start:end]
    if ist_bestellkontext(teil) or ist_kein_leistungskontext(teil):
        return False
    return True


def leistungsdaten_aus_text(text):
    """Datumsangaben als (start, ende) — pro Datum kontextsensitiv:
    'Bestellung 02.10.2026; Lieferung 18.10.2026' -> nur 18.10.;
    'Verladung 08.10.2026, Entladung 20.10.2026' -> nur 20.10. (Entladung ist Leistung,
    Verladung nur Anlieferung)."""
    if not text:
        return []
    out = []
    for seg in segmente(str(text)):
        if not ist_bestellkontext(seg) and not ist_kein_leistungskontext(seg):
            p = parse_leistungszeitraum(seg)
            # nur echte Zeitraeume (start != ende); Einzeldaten laufen unten ueber
            # den kontextsensitiven DATUM-Loop (Fenster ums Datum)
            if p and p[0] != p[1]:
                out.append(p)
        for m in re.finditer(DATUM, seg):
            if not _datum_kontext_ok(seg, m):
                continue
            d = _d(m.group(1), m.group(2), m.group(3))
            if (d, d) not in out:
                out.append((d, d))
    seen, res = set(), []
    for d in out:
        if d not in seen:
            seen.add(d)
            res.append(d)
    return res


def stichtag(projekt):
    """Maßgeblicher Stichtag: Eröffnungsdatum falls gesetzt, sonst Antragsstellung."""
    raw = projekt.get("datum_eroeffnung") or projekt.get("datum_antragsstellung")
    y, m, d = map(int, raw.split("-"))
    return date(y, m, d)


def abgrenzung(gesamtbetrag, start, ende, stichtag_):
    """Taggenaue Abgrenzung: Anteil vor dem Stichtag = Insolvenzforderung."""
    n_gesamt = tage_inkl(start, ende)
    n_pre = max(0, (min(ende, stichtag_ - timedelta(days=1)) - start).days + 1) if start < stichtag_ else 0
    n_pre = min(n_pre, n_gesamt)
    betrag_insolvenz = round(gesamtbetrag * n_pre / n_gesamt, 2)
    return {
        "n_gesamt": n_gesamt,
        "n_pre": n_pre,
        "n_im_zeitraum": n_gesamt - n_pre,
        "betrag_insolvenzforderung": betrag_insolvenz,
        "betrag_zahhlbar": round(gesamtbetrag - betrag_insolvenz, 2),
    }


def _iso_d(v):
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def parse_positionen(raw):
    """KI-leistungspositionen -> Liste [{datum, start, ende, betrag, text}].

    Position mit einzelnem datum -> datum=start=ende (wird als Ganzes zugeordnet).
    Position mit Zeitraum -> start/ende (wird pro-rata aufgeteilt).
    """
    import json as _json
    if not raw:
        return []
    if isinstance(raw, str):
        try:
            raw = _json.loads(raw)
        except Exception:
            return []
    out = []
    for p in raw:
        if not isinstance(p, dict):
            continue
        betrag = parse_betrag(p.get("betrag"))
        datum = _iso_d(p.get("datum"))
        start = _iso_d(p.get("start") or p.get("zeitraum_start")) or datum
        ende = _iso_d(p.get("ende") or p.get("zeitraum_ende") or p.get("bis")) or datum
        if betrag is not None or start is not None:
            out.append({"datum": datum, "start": start, "ende": ende, "betrag": betrag,
                        "text": p.get("text") or p.get("beschreibung") or ""})
    return out


def abgrenzung_positionen(positionen, gesamtbetrag, stichtag_, start=None, ende=None):
    """Positionsgenaue Abgrenzung: Position mit EINZELDATUM wird als Ganzes zugeordnet
    (vor Stichtag = Insolvenzforderung, ab Stichtag = zahlbar); Position mit EIGENEM
    ZEITRAUM (start != ende) wird pro-rata aufgeteilt. Restbetrag ohne Position wird nur
    bei echtem Gesamtzeitraum (start != ende) taggenau abgegrenzt, sonst zahlbar."""
    pos_sum = sum(p["betrag"] or 0.0 for p in positionen)
    ins = zahl = 0.0
    n_pre = 0
    n_gesamt = 0
    for p in positionen:
        b = p["betrag"] or 0.0
        s = p.get("start") or p.get("datum")
        e = p.get("ende") or p.get("datum")
        if s and e and s != e:
            # Position MIT EIGENEM ZEITRAUM -> pro-rata innerhalb der Position (Tage),
            # zaehlt aber als EINE Position (nicht als x Tage)
            ab = abgrenzung(b, s, e, stichtag_)
            ins += ab["betrag_insolvenzforderung"]
            zahl += ab["betrag_zahhlbar"]
            n_pre += 1 if ab["n_pre"] > 0 else 0
            n_gesamt += 1
        elif s and s < stichtag_:
            # Position mit Einzeldatum vor Stichtag -> als Ganzes Insolvenzforderung
            ins += b
            n_pre += 1
            n_gesamt += 1
        elif s:
            # Einzeldatum ab Stichtag -> als Ganzes zahlbar
            zahl += b
            n_gesamt += 1
        elif start and ende and start != ende:
            # Position OHNE eigenes Datum/Zeitraum erbt den Gesamtzeitraum -> pro-rata (Tage)
            ab = abgrenzung(b, start, ende, stichtag_)
            ins += ab["betrag_insolvenzforderung"]
            zahl += ab["betrag_zahhlbar"]
            n_pre += ab["n_pre"]
            n_gesamt += ab["n_gesamt"]
        elif start and ende:
            # erbt Einzeldatum des Dokuments -> als Ganzes zugeordnet
            if start < stichtag_:
                ins += b
                n_pre += 1
            else:
                zahl += b
            n_gesamt += 1
        else:
            # gar kein Datum bekannt -> zahlbar
            zahl += b
            n_gesamt += 1
    rest = round((gesamtbetrag or 0.0) - pos_sum, 2)
    rest_pre = 0
    # Pro-rata auf Tage NUR bei echtem Zeitraum (start != ende: von-bis, Monat, Jahr).
    # Bei nur expliziten Einzeldaten (start == ende) wird NICHT auf Tage runtergerechnet.
    # Rest-Tage werden NICHT zu n_gesamt/n_pre (Positionen) addiert — getrennt ausweisen.
    if rest > 0.005 and start and ende and start != ende:
        ab = abgrenzung(rest, start, ende, stichtag_)
        ins += ab["betrag_insolvenzforderung"]
        zahl += ab["betrag_zahhlbar"]
        rest_pre = ab["n_pre"]
    else:
        zahl += rest
    return {"n_gesamt": n_gesamt, "n_pre": n_pre, "n_im_zeitraum": n_gesamt - n_pre,
            "betrag_insolvenzforderung": round(ins, 2), "betrag_zahhlbar": round(zahl, 2),
            "positionen": True,
            "rest_tage_pre": rest_pre, "rest_tage_gesamt": (tage_inkl(start, ende) if (start and ende and start != ende and rest > 0.005) else 0)}


def ampel(start, ende, stichtag_, heute, unsicher=False):
    """rot: nicht im Insolvenz-Zeitraum (vor Stichtag / gemischt). gelb: unsicher.
    gruen: eindeutig im aktuellen Verfahrenszeitraum [Stichtag, heute]."""
    if unsicher or start is None or ende is None:
        return "gelb"
    if ende > heute:
        return "gelb"
    if ende < stichtag_:
        return "rot"
    if start < stichtag_:
        return "rot"  # gemischter Zeitraum -> trotzdem Insolvenzforderung
    return "gruen"


def parse_betrag(v):
    """Robustes Parsen eines Betrags: Zahl oder deutscher/englischer String.

    '1.234,56 €' -> 1234.56, '1,234.56' -> 1234.56, '894,39' -> 894.39,
    '1234.56' -> 1234.56, '1.234' (3 Stellen nach Trenner, nur ein Trenner) -> 1234.0.
    None/kaputt -> None.
    """
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    s = re.sub(r"[^0-9,.\-]", "", str(v))
    if not s or s in ("-", ",", "."):
        return None
    last = max(s.rfind(","), s.rfind("."))
    if last >= 0:
        dec = s[last + 1:]
        # genau ein Trennzeichen mit 3 Ziffern dahinter -> Tausender (z. B. '1.234')
        if len(dec) == 3 and s.count(s[last]) == 1:
            s = (s[:last] + s[last + 1:]).replace(",", "").replace(".", "")
        elif "," in s and "." in s:
            if s.rfind(",") > s.rfind("."):      # deutsch: 1.234,56
                s = s.replace(".", "").replace(",", ".")
            else:                                  # englisch: 1,234.56
                s = s.replace(",", "")
        elif "," in s:                             # nur Komma -> Dezimal
            s = s.replace(".", "").replace(",", ".")
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def betraege_plausibel(gesamtbetrag, nettobetrag, mwst):
    """Korrigiert offensichtliche KI-Lesefehler. Liefert (gesamtbetrag, nettobetrag, mwst).

    Regeln: negativ -> None; netto > brutto -> netto verwerfen; mwst > brutto -> mwst
    verwerfen; fehlendes netto aus brutto-mwst bzw. fehlende mwst aus brutto-netto
    ergänzen; netto+mwst muss zu brutto passen.
    """
    g, n, m = gesamtbetrag, nettobetrag, mwst
    if g is not None and g <= 0:
        g = None
    if n is not None and n <= 0:
        n = None
    if m is not None and m <= 0:
        m = None
    if g is not None:
        if n is not None and n > g + 0.005:
            n = None
        if m is not None and m > g + 0.005:
            m = None
        if n is not None and m is not None and m > 0 and abs(n - g) < 0.005:
            n = round(g - m, 2)  # netto==brutto trotz ausgewiesener MwSt
        if n is None and m is not None and 0 <= m < g:
            n = round(g - m, 2)
        elif m is None and n is not None and 0 < n < g:
            m = round(g - n, 2)
        elif n is not None and m is not None and abs(g - (n + m)) > 0.02:
            m = round(g - n, 2)
    return g, n, m


def de_date(v):
    """ISO-Datum -> TT.MM.JJJJ (deutsche Darstellung)."""
    if not v:
        return "–"
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(v))
    if m:
        return f"{m.group(3)}.{m.group(2)}.{m.group(1)}"
    return str(v)


def de_eur(v):
    """Zahl -> deutsche Formatierung 1.234,56 €."""
    try:
        x = float(v or 0)
    except (TypeError, ValueError):
        return "0,00 €"
    s = f"{x:,.2f}"  # 1,234.56
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".") + " €"


def netto_eff(r):
    """Effektiver Nettobetrag einer Rechnung: Nettobetrag, sonst Brutto-MwSt, sonst Brutto."""
    n = r.get("nettobetrag")
    if n is not None:
        return n
    g, m = r.get("gesamtbetrag"), r.get("mwst")
    if g is not None and m is not None:
        return round(g - m, 2)
    return g or 0


def eff_betrag(r):
    """Brutto mit Vorzeichen: Gutschriften zählen negativ (Verrechnung im selben Zeitraum)."""
    g = r.get("gesamtbetrag") or 0
    return -g if r.get("ist_gutschrift") else g


def eff_netto(r):
    """Netto mit Vorzeichen (Gutschrift negativ)."""
    return -netto_eff(r) if r.get("ist_gutschrift") else netto_eff(r)


def gutschrift_abgrenzung(ab):
    """Gutschrift: Beträge werden negativ gebucht — Anteil vor Stichtag mindert NUR
    Insolvenzforderungen, Anteil ab Stichtag mindert NUR zahlbare Beträge."""
    return {
        **ab,
        "betrag_insolvenzforderung": -round(ab["betrag_insolvenzforderung"] or 0, 2),
        "betrag_zahhlbar": -round(ab["betrag_zahhlbar"] or 0, 2),
    }


def anmerkung(farbe, hinweis, stichtag_, start=None, ende=None, ab=None):
    """Kurze, regelbasierte Anmerkung (max. ~2 Sätze)."""
    h = (hinweis or "").strip()
    if farbe == "rot":
        if ab and ab.get("n_pre"):
            if ab.get("positionen"):
                basis = (f"{ab['n_pre']} von {ab['n_gesamt']} Positionen vor Stichtag {de_date(stichtag_)} "
                         f"-> {de_eur(ab['betrag_insolvenzforderung'])} Insolvenzforderung, "
                         f"{de_eur(ab['betrag_zahhlbar'])} zahlbar (positionsgenau)")
                if ab.get("rest_tage_gesamt"):
                    basis += (f"; Restbetrag pro-rata ueber {ab['rest_tage_pre']}/{ab['rest_tage_gesamt']} Tage "
                              f"des Zeitraums {de_date(start)} bis {de_date(ende)}")
            else:
                basis = (f"Leistungszeitraum {de_date(start)} bis {de_date(ende)}: {ab['n_pre']} von {ab['n_gesamt']} Tagen "
                         f"vor Stichtag {de_date(stichtag_)} -> {de_eur(ab['betrag_insolvenzforderung'])} "
                         f"Insolvenzforderung, {de_eur(ab['betrag_zahhlbar'])} zahlbar")
        else:
            basis = f"Leistungsdatum vor Stichtag {de_date(stichtag_)} -> Insolvenzforderung, nicht zahlen"
    elif farbe == "gelb":
        basis = f"Prueffall - nicht eindeutig zuordenbar"
    else:
        basis = f"Leistungszeitraum {de_date(start)} bis {de_date(ende)} im Verfahrenszeitraum ab {de_date(stichtag_)}"
    return f"{basis}. {h}".strip() if h else basis + "."
