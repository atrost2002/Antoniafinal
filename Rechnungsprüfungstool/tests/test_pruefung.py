import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import date
from pruefung import (parse_leistungszeitraum, tage_inkl, abgrenzung, ampel,
                     stichtag, anmerkung)

HEUTE = date(2026, 12, 19)


def test_parse_spannne():
    s, e = parse_leistungszeitraum("01.10.2026-31.10.2026", None, HEUTE)
    assert (s, e) == (date(2026, 10, 1), date(2026, 10, 31))
    s, e = parse_leistungszeitraum("01.10.2026 – 31.10.2026", None, HEUTE)
    assert (s, e) == (date(2026, 10, 1), date(2026, 10, 31))


def test_parse_monat_oktober_2026():
    s, e = parse_leistungszeitraum("Oktober 2026", None, HEUTE)
    assert (s, e) == (date(2026, 10, 1), date(2026, 10, 31))
    assert tage_inkl(s, e) == 31


def test_parse_kw_quartal_jahr():
    s, e = parse_leistungszeitraum("KW 42 2026", None, HEUTE)
    assert tage_inkl(s, e) == 7
    assert s == date.fromisocalendar(2026, 42, 1)
    s, e = parse_leistungszeitraum("Q4 2026", None, HEUTE)
    assert (s, e) == (date(2026, 10, 1), date(2026, 12, 31))
    s, e = parse_leistungszeitraum("2026", None, HEUTE)
    assert tage_inkl(s, e) == 365  # 2026 ist kein Schaltjahr


def test_parse_einzeltag_und_sofort():
    s, e = parse_leistungszeitraum("am 15.10.2026", None, HEUTE)
    assert s == e == date(2026, 10, 15) and tage_inkl(s, e) == 1
    s, e = parse_leistungszeitraum("sofort", "2026-10-05", HEUTE)
    assert s == e == date(2026, 10, 5)


def test_parse_unbekannt_gibt_none():
    assert parse_leistungszeitraum("bald irgendwann", None, HEUTE) is None


def test_abgrenzung_spec_beispiel():
    # Antrag 09.10.2026, Zeitraum Oktober 2026 = 31 Tage; 8 Tage vor Antrag, 23 danach
    st = date(2026, 10, 9)
    a = abgrenzung(3100.0, date(2026, 10, 1), date(2026, 10, 31), st)
    assert a["n_gesamt"] == 31
    assert a["n_pre"] == 8
    assert a["n_im_zeitraum"] == 23
    assert a["betrag_insolvenzforderung"] == round(3100.0 * 8 / 31, 2)  # 800.00
    assert a["betrag_zahhlbar"] == round(3100.0 - 800.0, 2)                # 2300.00


def test_abgrenzung_komplett_vor_stichtag():
    st = date(2026, 10, 9)
    a = abgrenzung(1000.0, date(2026, 9, 1), date(2026, 9, 30), st)
    assert a["n_pre"] == 30 and a["betrag_insolvenzforderung"] == 1000.0 and a["betrag_zahhlbar"] == 0.0


def test_ampel_regeln():
    st = date(2026, 10, 9)
    assert ampel(date(2026, 9, 1), date(2026, 9, 30), st, HEUTE) == "rot"       # komplett vor Antrag
    assert ampel(date(2026, 10, 1), date(2026, 10, 31), st, HEUTE) == "rot"      # gemischt -> rot
    assert ampel(date(2026, 10, 9), date(2026, 10, 31), st, HEUTE) == "gruen"   # ab Antrag bis heute
    assert ampel(date(2026, 12, 1), date(2026, 12, 19), st, HEUTE) == "gruen"   # heute inkl.
    assert ampel(date(2026, 10, 1), date(2026, 10, 8), st, HEUTE, unsicher=True) == "gelb"
    assert ampel(date(2027, 1, 1), date(2027, 1, 31), st, HEUTE) == "gelb"       # Zukunft
    assert ampel(None, None, st, HEUTE) == "gelb"                               # nicht zuordenbar


def test_stichtag_eroeffnung_vorrang():
    assert stichtag({"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": "2026-11-15"}) == date(2026, 11, 15)
    assert stichtag({"datum_antragsstellung": "2026-10-09", "datum_eroeffnung": None}) == date(2026, 10, 9)


def test_anmerkung_enthaelt_hinweis():
    txt = anmerkung("gelb", "Widerspruch: Anhang-Mail bestaetigt Lieferdatum 05.10.2026, Rechnung nennt 01.10.2026", date(2026, 10, 9))
    assert "Prueffall" in txt and "Widerspruch" in txt


from pruefung import parse_betrag, betraege_plausibel, netto_eff


def test_parse_betrag_formate():
    assert parse_betrag(None) is None
    assert parse_betrag("") is None
    assert parse_betrag("abc") is None
    assert parse_betrag(894.39) == 894.39
    assert parse_betrag(1000) == 1000.0
    assert parse_betrag("894,39") == 894.39
    assert parse_betrag("1.234,56") == 1234.56
    assert parse_betrag("1.234,56 EUR") == 1234.56
    assert parse_betrag("1.234,56 €") == 1234.56
    assert parse_betrag("1,234.56") == 1234.56
    assert parse_betrag("1234.56") == 1234.56
    assert parse_betrag("44.259,62") == 44259.62
    assert parse_betrag("1.234") == 1234.0      # Tausender, keine Dezimalstelle
    assert parse_betrag("950.05") == 950.05
    assert parse_betrag("19.001,00") == 19001.0


def test_betraege_plausibel_ki_fehler():
    # KI hat 19001.0 als netto gelesen, brutto ist 950.05 -> netto verwerfen
    g, n, m = betraege_plausibel(950.05, 19001.0, None)
    assert g == 950.05 and n is None and m is None
    # mwst gesetzt, netto fehlt -> netto = brutto - mwst
    g, n, m = betraege_plausibel(3407.11, None, 543.99)
    assert n == round(3407.11 - 543.99, 2) and m == 543.99
    # netto gesetzt, mwst fehlt -> mwst = brutto - netto
    g, n, m = betraege_plausibel(87.63, 73.64, None)
    assert m == round(87.63 - 73.64, 2)
    # netto == brutto trotz mwst -> netto korrigieren
    g, n, m = betraege_plausibel(775.0, 775.0, 122.75)
    assert n == round(775.0 - 122.75, 2)
    # netto + mwst passt nicht zu brutto -> mwst anpassen
    g, n, m = betraege_plausibel(100.0, 84.0, 19.0)
    assert m == 16.0
    # mwst > brutto -> mwst verwerfen
    g, n, m = betraege_plausibel(50.0, None, 99.0)
    assert m is None


def test_netto_eff():
    assert netto_eff({"nettobetrag": 751.59, "gesamtbetrag": 894.39, "mwst": None}) == 751.59
    assert netto_eff({"nettobetrag": None, "gesamtbetrag": 100.0, "mwst": 19.0}) == 81.0
    assert netto_eff({"nettobetrag": None, "gesamtbetrag": 100.0, "mwst": None}) == 100.0
    assert netto_eff({"nettobetrag": None, "gesamtbetrag": None, "mwst": None}) == 0


from datetime import date as _date
from pruefung import de_date, de_eur


def test_de_date_de_eur():
    assert de_date("2026-10-09") == "09.10.2026"
    assert de_date(None) == "–"
    assert de_date(_date(2026, 10, 9)) == "09.10.2026"
    assert de_eur(44259.62) == "44.259,62 €"
    assert de_eur(894.39) == "894,39 €"
    assert de_eur(0) == "0,00 €"
    assert de_eur(None) == "0,00 €"
    assert de_eur(1000000) == "1.000.000,00 €"


def test_abgrenzung_ganzjaehriger_zeitraum():
    # 01.01.2026-31.12.2026, Stichtag 09.10.2026 -> taggenau abgrenzen
    ab = abgrenzung(1000.0, _date(2026, 1, 1), _date(2026, 12, 31), _date(2026, 10, 9))
    assert ab["n_gesamt"] == 365
    assert ab["n_pre"] == 281  # 01.01.-08.10.2026
    assert ab["betrag_insolvenzforderung"] == round(1000.0 * 281 / 365, 2)
    assert ab["betrag_zahhlbar"] == round(1000.0 - ab["betrag_insolvenzforderung"], 2)
    # gemischter Zeitraum -> rot (mit Abgrenzungsvorschlag)
    assert ampel(_date(2026, 1, 1), _date(2026, 12, 31), _date(2026, 10, 9), _date(2026, 12, 31)) == "rot"


def test_stichtag_selbst_ist_freigegeben_nur_davor_insolvenz():
    # Leistung NUR am Stichtag (09.10.2026): gruen, volle Zahlung, 0 Tage Insolvenzforderung
    ab = abgrenzung(310.0, _date(2026, 10, 9), _date(2026, 10, 9), _date(2026, 10, 9))
    assert ab["n_gesamt"] == 1 and ab["n_pre"] == 0
    assert ab["betrag_insolvenzforderung"] == 0.0 and ab["betrag_zahhlbar"] == 310.0
    assert ampel(_date(2026, 10, 9), _date(2026, 10, 9), _date(2026, 10, 9), _date(2026, 12, 20)) == "gruen"
    # gemischt 01.10.-31.10., Stichtag 09.10.: 8 Tage VOR Stichtag (01.-08.10.) = Insolvenzforderung,
    # der Stichtag selbst (09.10.) zaehlt NICHT dazu -> zahlbar
    ab2 = abgrenzung(3100.0, _date(2026, 10, 1), _date(2026, 10, 31), _date(2026, 10, 9))
    assert ab2["n_pre"] == 8 and ab2["n_im_zeitraum"] == 23
    assert ab2["betrag_insolvenzforderung"] == 800.0 and ab2["betrag_zahhlbar"] == 2300.0
    # Leistung nur VOR dem Stichtag: komplett rot
    assert ampel(_date(2026, 10, 1), _date(2026, 10, 8), _date(2026, 10, 9), _date(2026, 12, 20)) == "rot"


def test_abgrenzung_positionen_genau():
    from pruefung import parse_positionen, abgrenzung_positionen
    pos = parse_positionen([
        {"datum": "2026-10-08", "betrag": 1000.0, "text": "Leistung A"},
        {"datum": "2026-10-10", "betrag": 500.0, "text": "Leistung B"},
    ])
    ab = abgrenzung_positionen(pos, 1500.0, _date(2026, 10, 9))
    assert ab["betrag_insolvenzforderung"] == 1000.0   # 08.10. vor Stichtag
    assert ab["betrag_zahhlbar"] == 500.0               # 10.10. ab Stichtag
    assert ab["n_pre"] == 1 and ab["n_gesamt"] == 2 and ab.get("positionen")
    # Restbetrag ohne Position + Gesamtzeitraum -> pro-rata auf den Rest
    pos2 = parse_positionen([{"datum": "2026-10-08", "betrag": 100.0, "text": "A"}])
    ab2 = abgrenzung_positionen(pos2, 3100.0, _date(2026, 10, 9), _date(2026, 10, 1), _date(2026, 10, 31))
    # 100 vor Stichtag + Rest 3000 pro-rata: 3000*8/31 = 774.19 + 100 = 874.19
    assert ab2["betrag_insolvenzforderung"] == round(100 + 3000 * 8 / 31, 2) == 874.19
    assert ab2["betrag_zahhlbar"] == round(3100.0 - ab2["betrag_insolvenzforderung"], 2)


def test_nur_einzeldaten_keine_tageaufteilung():
    from pruefung import parse_positionen, abgrenzung_positionen
    pos = parse_positionen([
        {"datum": "2026-10-03", "betrag": 500.0, "text": "A"},
        {"datum": "2026-10-30", "betrag": 300.0, "text": "B"},
    ])
    # nur Einzeldaten (start == ende == 03.10.): Rest 200 NICHT pro-rata, sondern zahlbar
    ab = abgrenzung_positionen(pos, 1000.0, _date(2026, 10, 9), _date(2026, 10, 3), _date(2026, 10, 3))
    assert ab["betrag_insolvenzforderung"] == 500.0
    assert ab["betrag_zahhlbar"] == 500.0  # 300 (30.10.) + 200 Rest, kein Runterbrechen
    # echter Zeitraum (Oktober): Rest 200 pro-rata 8/31 vor Stichtag
    ab2 = abgrenzung_positionen(pos, 1000.0, _date(2026, 10, 9), _date(2026, 10, 1), _date(2026, 10, 31))
    assert ab2["betrag_insolvenzforderung"] == round(500 + 200 * 8 / 31, 2)
    assert ab2["betrag_zahhlbar"] == round(1000.0 - ab2["betrag_insolvenzforderung"], 2)


def test_position_mit_eigenem_zeitraum_pro_rata_und_einzeldatum_ganz():
    from pruefung import parse_positionen, abgrenzung_positionen
    st = _date(2026, 10, 9)
    # Position mit Einzeldatum 03.10. (500 €) -> GANZ Insolvenzforderung
    # Position mit Einzeldatum 30.10. (300 €) -> GANZ zahlbar
    # Position mit Zeitraum 01.10.-31.10. (310 €) -> pro-rata 8/31 vor Stichtag = 80 €
    pos = parse_positionen([
        {"datum": "2026-10-03", "betrag": 500.0, "text": "A"},
        {"datum": "2026-10-30", "betrag": 300.0, "text": "B"},
        {"start": "2026-10-01", "ende": "2026-10-31", "betrag": 310.0, "text": "Zeitraum-Leistung"},
    ])
    ab = abgrenzung_positionen(pos, 1110.0, st)
    assert ab["betrag_insolvenzforderung"] == 500.0 + 80.0      # 580.00
    assert ab["betrag_zahhlbar"] == 300.0 + 230.0               # 530.00
    assert ab["betrag_insolvenzforderung"] == 580.0 and ab["betrag_zahhlbar"] == 530.0


def test_verladen_ist_keine_leistung():
    from pruefung import leistungsdaten_aus_text, ist_kein_leistungskontext
    assert ist_kein_leistungskontext("Verladen am 05.10.2026")
    assert ist_kein_leistungskontext("Anlieferung 05.10.2026, Transport inkl.")
    assert not ist_kein_leistungskontext("Wareneingang 20.10.2026")
    res = leistungsdaten_aus_text("Verladen 05.10.2026; Wareneingang 20.10.2026")
    assert res == [(_date(2026, 10, 20), _date(2026, 10, 20))]


def test_position_ohne_datum_wird_mit_gesamtzeitraum_zusammengefasst():
    from pruefung import parse_positionen, abgrenzung_positionen
    st = _date(2026, 10, 9)
    # Pos1: 03.10. 500 € (eigenes Datum -> einzeln, ganz Insolvenzforderung)
    # Pos2: ohne Datum, 310 € -> landet im Rest, EINMALIG pro-rata ueber Oktober (8/31 = 80 €)
    pos = parse_positionen([
        {"datum": "2026-10-03", "betrag": 500.0, "text": "A"},
        {"betrag": 310.0, "text": "B (kein Datum)"},
    ])
    ab = abgrenzung_positionen(pos, 810.0, st, _date(2026, 10, 1), _date(2026, 10, 31))
    assert ab["betrag_insolvenzforderung"] == 500.0 + 80.0   # 580.00
    assert ab["betrag_zahhlbar"] == 230.0
    assert ab["n_gesamt"] == 1 and ab["n_pre"] == 1           # nur Pos1 zaehlt als Position
    assert ab["rest_tage_pre"] == 8 and ab["rest_tage_gesamt"] == 31


def test_testrechnung10_szenario_positionen_ohne_datum_nur_zeitraum():
    # Testrechnung_10: uebergeordneter Zeitraum 20.09.-15.11.2026, Positionen ohne Datum
    from pruefung import parse_positionen, abgrenzung_positionen
    st = _date(2026, 10, 9)
    pos = parse_positionen([
        {"betrag": 8500.0, "text": "Montagearbeiten"},
        {"betrag": 1500.0, "text": "Materialverbrauch"},
    ])
    ab = abgrenzung_positionen(pos, 11900.0, st, _date(2026, 9, 20), _date(2026, 11, 15))
    # keine datum-Position -> kompletter Betrag pro-rata ueber 57 Tage, 19 vor Stichtag
    assert ab["positionen"] is False
    assert ab["n_gesamt"] == 0
    assert ab["rest_tage_gesamt"] == 57 and ab["rest_tage_pre"] == 19
    assert ab["betrag_insolvenzforderung"] == round(11900.0 * 19 / 57, 2)
    assert ab["betrag_zahhlbar"] == round(11900.0 - ab["betrag_insolvenzforderung"], 2)


def test_anzahl_positionen_nicht_mit_resttagen_vermischen():
    from pruefung import parse_positionen, abgrenzung_positionen
    st = _date(2026, 10, 9)
    pos = parse_positionen([
        {"datum": "2026-10-03", "betrag": 500.0, "text": "A"},
        {"datum": "2026-10-30", "betrag": 300.0, "text": "B"},
    ])
    # Gesamt 1000 -> Rest 200 pro-rata ueber Oktober (31 Tage): Rest-Tage duerfen
    # NICHT in n_gesamt/n_pre (Positionen) einfliessen
    ab = abgrenzung_positionen(pos, 1000.0, st, _date(2026, 10, 1), _date(2026, 10, 31))
    assert ab["n_gesamt"] == 2 and ab["n_pre"] == 1          # 2 Positionen, 1 davor
    assert ab["rest_tage_gesamt"] == 31 and ab["rest_tage_pre"] == 8
    # Position mit eigenes Zeitraeriaum zaehlt als EINE Position
    pos2 = parse_positionen([{"start": "2026-10-01", "ende": "2026-10-31", "betrag": 310.0, "text": "ZR"}])
    ab2 = abgrenzung_positionen(pos2, 310.0, st, _date(2026, 10, 1), _date(2026, 10, 31))
    assert ab2["n_gesamt"] == 1 and ab2["n_pre"] == 1
    assert ab2["betrag_insolvenzforderung"] == 80.0


def test_verladung_ignoriert_entladung_zaehlt_pro_datum():
    from pruefung import leistungsdaten_aus_text
    # Verladung vor Stichtag, Entladung danach — nur Entladung zählt
    res = leistungsdaten_aus_text("Frachtbrief: Verladung 08.10.2026, Entladung 20.10.2026")
    assert res == [(_date(2026, 10, 20), _date(2026, 10, 20))]
    # umgekehrt: Entladung am Stichtag, Verladung davor
    res2 = leistungsdaten_aus_text("Verladung 08.10.2026, Entladung 09.10.2026")
    assert res2 == [(_date(2026, 10, 9), _date(2026, 10, 9))]
    # nur Verladung -> kein Leistungsdatum
    assert leistungsdaten_aus_text("Verladung 08.10.2026") == []


def test_gesamt_vor_stichtag_ist_komplette_insolvenzforderung():
    st = _date(2026, 10, 9)
    # kompletter Zeitraum vor Stichtag -> gesamter Betrag Insolvenzforderung, zahlbar 0
    ab = abgrenzung(1000.0, _date(2026, 10, 1), _date(2026, 10, 8), st)
    assert ab["n_pre"] == ab["n_gesamt"] == 8
    assert ab["betrag_insolvenzforderung"] == 1000.0 and ab["betrag_zahhlbar"] == 0.0
    assert ampel(_date(2026, 10, 1), _date(2026, 10, 8), st, _date(2026, 12, 20)) == "rot"
    # Einzeldatum vor Stichtag
    ab2 = abgrenzung(500.0, _date(2026, 10, 8), _date(2026, 10, 8), st)
    assert ab2["betrag_insolvenzforderung"] == 500.0 and ab2["betrag_zahhlbar"] == 0.0


def test_positionen_gesamt_vor_stichtag_komplett_insolvenz():
    from pruefung import parse_positionen, abgrenzung_positionen
    st = _date(2026, 10, 9)
    pos = parse_positionen([
        {"datum": "2026-10-03", "betrag": 500.0, "text": "A"},
        {"datum": "2026-10-08", "betrag": 300.0, "text": "B"},
    ])
    ab = abgrenzung_positionen(pos, 800.0, st, _date(2026, 10, 1), _date(2026, 10, 8))
    assert ab["betrag_insolvenzforderung"] == 800.0 and ab["betrag_zahhlbar"] == 0.0
    assert ab["n_pre"] == 2 and ab["n_gesamt"] == 2
