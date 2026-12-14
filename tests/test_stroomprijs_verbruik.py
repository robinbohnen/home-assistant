"""Offline test van de kwartierverbruik-lijn in de STROOMPRIJS-grafiek
(dashboards/home/overzicht/kolom_midden.yaml, 26-11-2026).

Draaien:  python3 tests/test_stroomprijs_verbruik.py      (nodig: PyYAML en node)

De lijn legt over de prijsbalken hoeveel kWh er per kwartier van het net kwam.
De `data_generator` vraagt de 5-minutenstatistiek (`change`) van de meterstand
netafname op via `hass.callWS` en telt die per kwartier op. Deze test haalt die
JS letterlijk uit de YAML en draait hem in node met een nagebootste `hass`.

Bewaakt:
  - drie 5-minutenblokken worden één kwartier, op het MIDDEN van het kwartier
    (daar staan ook de prijsbalken; anders loopt de lijn een half kwartier voor)
  - het lopende, nog niet volle kwartier wordt niet getekend (schijnbare duik)
  - niets van voor het begin van de grafiek; ontbrekende/negatieve waarden
  - zonder recorder of bij een fout: lege lijn in plaats van een kapotte kaart
  - de twee y-assen: elke serie hoort bij precies één as (op naam), de prijsas
    houdt zijn afronding op 2 cent, de verbruiksas rondt af op een halve kWh
  - de lijn stopt bij het laatste kwartier (extend_to: false) en staat in de legenda
"""
import json
import os
import subprocess
import tempfile

import yaml

# Lokale werkmap voor node: vanaf de SMB-share duurt het opstarten 8-15 s (zie sv_render.py).
NODE_CWD = tempfile.gettempdir()

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KAART = os.path.join(CONFIG, "dashboards", "home", "overzicht", "kolom_midden.yaml")
ID = "sensor.slimhuys_zonneplan_verbruik_totaal"
KW = 15 * 60000


def _vind_grafiek(knoop):
    """De apexcharts-card van STROOMPRIJS: de enige met een serie `verbruik`."""
    if isinstance(knoop, dict):
        if knoop.get("type") == "custom:apexcharts-card" and any(
            s.get("name") == "verbruik" for s in knoop.get("series", [])
        ):
            return knoop
        knoop = list(knoop.values())
    if isinstance(knoop, list):
        for k in knoop:
            gevonden = _vind_grafiek(k)
            if gevonden:
                return gevonden
    return None


def _vind_regel(knoop):
    if isinstance(knoop, dict):
        regel = (knoop.get("custom_fields") or {}).get("regel")
        if isinstance(regel, str) and "zonneplan_dagniveau_vandaag" in regel:
            return regel
        knoop = list(knoop.values())
    if isinstance(knoop, list):
        for k in knoop:
            gevonden = _vind_regel(k)
            if gevonden:
                return gevonden
    return None


with open(KAART, encoding="utf-8") as f:
    DOC = yaml.safe_load(f)
GRAFIEK = _vind_grafiek(DOC)
assert GRAFIEK, "STROOMPRIJS-grafiek met serie 'verbruik' niet gevonden"
LIJN = next(s for s in GRAFIEK["series"] if s.get("name") == "verbruik")
GEN = LIJN["data_generator"]


def node(prog):
    return subprocess.run(["node", "-e", prog], cwd=NODE_CWD, capture_output=True, text=True, check=True).stdout


def genereer(stats=None, start=0, end=None, nu=None, fout=False, geen_ws=False):
    """Draai de data_generator; geeft (punten, verzoeken aan callWS)."""
    end = end if end is not None else start + 30 * 3600000
    nu = nu if nu is not None else end
    hass = "{}" if geen_ws else (
        "{ callWS: async (m) => { verzoeken.push(m); "
        + ("throw new Error('recorder weg');" if fout else "return " + json.dumps({ID: stats or []}) + ";")
        + " } }"
    )
    prog = (
        "const verzoeken = [];\n"
        f"Date.now = () => {nu};\n"
        "const gen = new (Object.getPrototypeOf(async function(){}).constructor)"
        "('entity', 'start', 'end', 'hass', 'moment', " + json.dumps("'use strict'; " + GEN) + ");\n"
        f"gen({{}}, new Date({start}), new Date({end}), {hass}, null)"
        ".then((r) => process.stdout.write(JSON.stringify({punten: r, verzoeken: verzoeken})));"
    )
    uit = json.loads(node(prog))
    return uit["punten"], uit["verzoeken"]


def vijf(t0, waarden):
    """5-minutenstatistiek vanaf t0 (ms), zoals HA die teruggeeft."""
    return [{"start": t0 + i * 300000, "end": t0 + (i + 1) * 300000, "change": w} for i, w in enumerate(waarden)]


T0 = 1795672800000  # 26-11-2026 06:00 UTC, een kwartiergrens


def test_kwartier_is_som_op_het_midden():
    punten, _ = genereer(vijf(T0, [0.1, 0.2, 0.3, 0.05, 0.05, 0.1]), start=T0, nu=T0 + 30 * 60000)
    assert punten == [[T0 + KW // 2, 0.6], [T0 + KW + KW // 2, 0.2]]


def test_lopend_kwartier_niet_getekend():
    # het tweede kwartier heeft pas twee van de drie blokken
    punten, _ = genereer(vijf(T0, [0.1, 0.1, 0.1, 0.4, 0.4]), start=T0, nu=T0 + 27 * 60000)
    assert [p[0] for p in punten] == [T0 + KW // 2]


def test_niets_van_voor_het_venster():
    punten, _ = genereer(vijf(T0 - KW, [1, 1, 1, 0.1, 0.1, 0.1]), start=T0, nu=T0 + KW)
    assert punten == [[T0 + KW // 2, 0.3]]


def test_ontbrekend_en_negatief():
    punten, _ = genereer(vijf(T0, [None, 0.2, -0.5, 0.1, "x", 0.1]), start=T0, nu=T0 + 2 * KW)
    assert punten == [[T0 + KW // 2, 0], [T0 + KW + KW // 2, 0.2]]


def test_iso_tijden_werken_ook():
    from datetime import datetime, timezone
    iso = lambda ms: datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()
    stats = [{"start": iso(p["start"]), "end": iso(p["end"]), "change": p["change"]} for p in vijf(T0, [0.1, 0.1, 0.1])]
    punten, _ = genereer(stats, start=T0, nu=T0 + KW)
    assert punten == [[T0 + KW // 2, 0.3]]


def test_verzoek_aan_recorder():
    start = T0 + 7 * 60000  # midden in een kwartier: vraag vanaf de kwartiergrens
    _, verzoeken = genereer([], start=start, end=start + 30 * 3600000, nu=T0 + 3 * 3600000)
    assert len(verzoeken) == 1
    v = verzoeken[0]
    assert v["type"] == "recorder/statistics_during_period"
    assert v["statistic_ids"] == [ID] and v["period"] == "5minute" and v["types"] == ["change"]
    # alleen tot nu: de toekomst heeft geen statistiek
    assert v["start_time"].startswith("2026-11-26T06:00:00") and v["end_time"].startswith("2026-11-26T09:00:00")


def test_zonder_recorder_of_bij_fout_leeg():
    assert genereer(start=T0, geen_ws=True)[0] == []
    assert genereer(start=T0, fout=True)[0] == []


def test_lijn_stopt_bij_laatste_kwartier():
    assert LIJN["type"] == "line"
    assert LIJN["extend_to"] is False
    assert LIJN["entity"] == ID


def test_elke_serie_op_precies_een_as():
    assen = GRAFIEK["apex_config"]["yaxis"]
    assert isinstance(assen, list) and len(assen) == 2
    # Bewust niet de card-optie `yaxis:` (die gooit de EVAL-min/max weg).
    assert "yaxis" not in GRAFIEK
    namen = [s["name"] for s in GRAFIEK["series"]]
    gekoppeld = [n for a in assen for n in a["seriesName"]]
    assert sorted(gekoppeld) == sorted(namen), (gekoppeld, namen)
    assert assen[0]["seriesName"] == ["zeer laag", "laag", "gemiddeld", "hoog", "piek"]
    assert assen[1]["seriesName"] == ["verbruik"] and assen[1]["opposite"] is True


def _eval(functie, waarde):
    body = functie.strip()
    assert body.startswith("EVAL:")
    return json.loads(node(f"process.stdout.write(JSON.stringify(({body[5:]})({waarde})));"))


def test_prijsas_houdt_afronding():
    prijs = GRAFIEK["apex_config"]["yaxis"][0]
    assert _eval(prijs["max"], 0.44) == 0.44
    assert _eval(prijs["max"], 0.601) == 0.62
    assert _eval(prijs["min"], 0.2) == 0
    assert _eval(prijs["min"], -0.031) == -0.04


def test_verbruiksas_halve_kwh():
    as_ = GRAFIEK["apex_config"]["yaxis"][1]
    assert as_["min"] == 0
    assert _eval(as_["max"], 0.76) == 1
    assert _eval(as_["max"], 3.57) == 4
    assert _eval(as_["max"], 1.5) == 1.5
    assert _eval(as_["max"], 0.02) == 0.5
    assert _eval(as_["max"], 0) == 0.5


def test_lijn_in_legenda():
    regel = _vind_regel(DOC).strip()
    html = node("const states = {};\nprocess.stdout.write((function(){" + regel[3:-3] + "})());")
    assert "verbruik/kwartier" in html
    assert LIJN["color"] in html


if __name__ == "__main__":
    for naam, fn in list(globals().items()):
        if naam.startswith("test_") and callable(fn):
            fn()
            print("ok ", naam)
