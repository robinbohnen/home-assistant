"""Offline test van het GROEPEN-blok in de energiepopup (dashboards/home/overzicht.yaml), 10 december 2026.

Draaien:  .venv/bin/python -m pytest tests/test_groepen_popup.py      (nodig: PyYAML en node)

Haalt de button-card-JS van het veld `groepen` letterlijk uit de YAML en draait
die in node met nagebootste `states`/`entity`, zoals test_nest_hub_markedroid.py.
Bewaakt wordt:
1. groepen die iets trekken krijgen een rij, hoogste eerst; groepen op 0 W
   staan samen op één regel;
2. de laatste rij is "3-fase en niet gemeten" (`ongemeten_w`), en de balken
   schalen op het huis, net als VEELGEBRUIKERS;
3. de kop meldt hoeveel er gemeten is, en hoeveel meters zich niet melden;
4. zonder meting of zonder huisverbruik geen kapotte kaart en geen verzonnen getal.
"""
import json
import os
import re
import subprocess
import tempfile

import yaml

# Lokale werkmap voor node: vanaf de SMB-share duurt het opstarten 8-15 s (zie sv_render.py).
NODE_CWD = tempfile.gettempdir()

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KAART = os.path.join(CONFIG, "dashboards", "home", "overzicht.yaml")


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def _vind(knoop):
    if isinstance(knoop, dict):
        if knoop.get("entity") == "sensor.groepen" and isinstance((knoop.get("custom_fields") or {}).get("groepen"), str):
            return knoop
        knoop = list(knoop.values())
    if isinstance(knoop, list):
        for k in knoop:
            gevonden = _vind(k)
            if gevonden:
                return gevonden
    return None


with open(KAART, encoding="utf-8") as f:
    _KAART = _vind(yaml.load(f, Loader=_Loader))
assert _KAART, "GROEPEN-kaart (sensor.groepen, veld `groepen`) niet gevonden in overzicht.yaml"
_TEKST = _KAART["custom_fields"]["groepen"].strip()
assert _TEKST.startswith("[[[") and _TEKST.endswith("]]]")
JS = _TEKST[3:-3]


def groepen(state, lijst, huis_w=6163, ongemeten_w=None, meldend=None, aantal=12):
    if ongemeten_w is None and huis_w is not None:
        ongemeten_w = max(0, huis_w - sum(r[1] for r in lijst))
    return {"state": str(state), "attributes": {
        "groepen": [{"naam": n, "watt": w, "id": "sensor.x"} for n, w in lijst],
        "huis_w": huis_w, "ongemeten_w": ongemeten_w,
        "meldend": len(lijst) if meldend is None else meldend, "aantal": aantal,
    }}


def render(sensor):
    states = {"sensor.groepen": sensor}
    prog = (
        "const states = " + json.dumps(states) + ";\n"
        "const entity = states['sensor.groepen'];\n"
        "process.stdout.write((function(){" + JS + "})());"
    )
    return subprocess.run(["node", "-e", prog], cwd=NODE_CWD, capture_output=True, text=True, check=True).stdout


LIVE = [("Beneden", 301), ("Meterkast en beltrafo", 132), ("Serverkast", 115), ("Keuken eiland", 87),
        ("1e verdieping", 78), ("Warmtepomp buitenunit", 15), ("Airco zolder", 4),
        ("Reserve 1", 0), ("Reserve 2", 0), ("Output 1", 0), ("Output 2", 0), ("Output 3", 0)]


def namen_in_rijen(html):
    return re.findall(r'text-overflow:ellipsis">([^<]+)</span>', html)


def test_rijen_hoogste_eerst_en_ongemeten_als_laatste():
    html = render(groepen(732, LIVE))
    assert "GROEPEN" in html
    assert namen_in_rijen(html) == ["Beneden", "Meterkast en beltrafo", "Serverkast", "Keuken eiland",
                                    "1e verdieping", "Warmtepomp buitenunit", "Airco zolder",
                                    "3-fase en niet gemeten"]
    assert "5431 W" in html


def test_nullen_samen_op_een_regel():
    html = render(groepen(732, LIVE))
    assert "0 W: Reserve 1, Reserve 2, Output 1, Output 2, Output 3" in html


def test_kop_en_schaal_op_het_huis():
    html = render(groepen(732, LIVE))
    assert "732 W van de 6163 W gemeten" in html
    # Beneden 301 van 6163 W -> 4,88 % van de breedte, niet de volle breedte.
    assert "width:4.88" in html
    assert "van 12 meters" not in html


def test_meters_die_zich_niet_melden_in_de_kop():
    html = render(groepen(301, [("Beneden", 301)], meldend=11))
    assert "11 van 12 meters" in html


def test_kilowatt_boven_tienduizend():
    html = render(groepen(301, [("Beneden", 301)], huis_w=12500))
    assert "12,5 kW" in html


def test_zonder_huisverbruik_geen_ongemeten_rij():
    html = render(groepen(301, [("Beneden", 301)], huis_w=None, ongemeten_w=None))
    assert "3-fase" not in html
    assert "gemeten</span>" not in html
    assert "Beneden" in html


def test_zonder_meting():
    assert "nog geen meting" in render({"state": "unavailable", "attributes": {}})
    assert "geen groepmeter meldt zich" in render(groepen(0, []))


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-v"]))
