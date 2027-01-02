"""Offline test van de klaarmeldingen van wasmachine en droger (2 januari 2027).

Draaien:  python -m pytest tests/test_laundry.py      (nodig: jinja2, pyyaml)

Leest packages/0 - Ground Floor/Garage/Laundry.yaml en speelt de twee
draait-sensoren (drempel, delay_on, delay_off) na op vermogensreeksen zoals de
groepmeters ze in december 2026 maten:
1. een dip van 301 s op 7 W midden in een was geeft geen tweede melding;
2. twee wassen met 313 s ertussen (rust op 5 W) geven er wel twee;
3. de stilstanden van 136 s aan het eind van een droogbeurt knippen hem niet;
4. een weggevallen meter is geen klare was;
5. (live, als /tmp/states.json er is) de gebruikte meters bestaan en melden.
"""
import json
import os
import re

import yaml
from jinja2 import Environment

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(f"{CONFIG}/packages/0 - Ground Floor/Garage/Laundry.yaml", encoding="utf-8") as fh:
    PAKKET = yaml.safe_load(fh)["garage_laundry_package"]
SENSOREN = {s["unique_id"]: s for b in PAKKET["template"] for s in b["binary_sensor"]}
WAS, DROGER = "sensor.garage_reserve_2_vermogen", "sensor.garage_reserve_1_vermogen"


def _float(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def render(tpl, entiteit, waarde):
    env = Environment()
    env.filters["float"] = _float
    env.globals["states"] = lambda e: str(waarde) if e == entiteit else "unknown"
    env.globals["is_number"] = lambda v: _float(v, None) is not None
    return env.from_string(tpl).render().strip()


def sec(t):
    u, m, s = map(int, t.split(":"))
    return u * 3600 + m * 60 + s


def beurten(uid, entiteit, reeks):
    """reeks = [(seconden, watt)]; geeft het aantal keer aan -> uit."""
    s = SENSOREN[uid]
    aan, uit = sec(s["delay_on"]), sec(s["delay_off"])
    staat, sinds, klaar = False, None, 0
    for duur, watt in reeks:
        wil = render(s["state"], entiteit, watt) == "True"
        if wil == staat:
            sinds = None
            continue
        sinds = (sinds or 0) + duur
        if sinds >= (uit if staat else aan):
            klaar += staat
            staat, sinds = wil, None
    return klaar


def test_dip_na_centrifuge_is_niet_het_einde():
    assert beurten("wasmachine_draait", WAS,
                   [(2800, 334), (301, 6.9), (2000, 64), (600, 4.5)]) == 1


def test_twee_wassen_kort_na_elkaar():
    assert beurten("wasmachine_draait", WAS,
                   [(4200, 511), (313, 5.0), (4200, 2185), (600, 4.5)]) == 2


def test_droger_stilstand_knipt_de_beurt_niet():
    eind = [(136, 14.5), (8, 120)] * 20
    assert beurten("droger_draait", DROGER, [(9000, 400)] + eind + [(600, 1)]) == 1


def test_meter_weg_is_geen_klare_was():
    s = SENSOREN["wasmachine_draait"]
    assert render(s["availability"], WAS, "unavailable") == "False"
    assert render(s["availability"], WAS, "4.5") == "True"
    a = next(a for a in PAKKET["automation"] if a["id"] == "garage_wasmachine_klaar")
    assert (a["triggers"][0]["from"], a["triggers"][0]["to"]) == ("on", "off")


def test_drempel_attribuut_klopt_met_de_sensor():
    for s in SENSOREN.values():
        assert float(re.search(r">=\s*([\d.]+)", s["state"]).group(1)) == s["attributes"]["drempel"]


def test_duur_zonder_correctie_want_wachttijden_gelijk():
    s = SENSOREN["wasmachine_draait"]
    assert sec(s["delay_on"]) == sec(s["delay_off"])


def test_live_meters_bestaan_en_melden():
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        return
    with open(pad, encoding="utf-8") as fh:
        live = {e["entity_id"]: e["state"] for e in json.load(fh)}
    for uid, e in (("wasmachine_draait", WAS), ("droger_draait", DROGER)):
        assert e in SENSOREN[uid]["state"]
        assert _float(live.get(e), None) is not None, e


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-v"]))
