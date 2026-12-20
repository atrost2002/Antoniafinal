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


def anmerkung(farbe, hinweis, stichtag_, start=None, ende=None, ab=None):
    """Kurze, regelbasierte Anmerkung (max. ~2 Sätze)."""
    h = (hinweis or "").strip()
    if farbe == "rot":
        if ab and ab.get("n_pre"):
            basis = (f"Leistungszeitraum {start} bis {ende}: {ab['n_pre']} von {ab['n_gesamt']} Tagen "
                     f"vor Stichtag {stichtag_.isoformat()} -> {ab['betrag_insolvenzforderung']:.2f} EUR "
                     f"Insolvenzforderung, {ab['betrag_zahhlbar']:.2f} EUR zahlbar")
        else:
            basis = f"Leistungsdatum vor Stichtag {stichtag_.isoformat()} -> Insolvenzforderung, nicht zahlen"
    elif farbe == "gelb":
        basis = f"Prueffall - nicht eindeutig zuordenbar"
    else:
        basis = f"Leistungszeitraum {start} bis {ende} im Verfahrenszeitraum ab {stichtag_.isoformat()}"
    return f"{basis}. {h}".strip() if h else basis + "."
