"""Offline test van `sensor.groepen` (packages/9 - Other/Groepen.yaml), 9 december 2026.

Draaien:  .venv/bin/python -m pytest tests/test_groepen.py      (nodig: jinja2, pyyaml, pytest)

Rendert de echte templates uit de package met een nagebootste `states()` en
`state_attr()`, en bootst na dat HA `variables:` met native types rendert
(daar hangt `huis_w` van af). Bewaakt wordt:
1. alle groepmeters staan erin, met unieke namen;
2. de som, de sortering en de tellers kloppen; negatieve ruis telt als 0 W;
3. `ongemeten_w` is huis min groepen, nooit onder 0, en `none` als het
   huisverbruik ontbreekt (geen verzonnen getal);
4. geen groep staat in Groepen.yaml én met een stekker die erop hangt in
   Veelgebruikers.yaml zonder dat dat zo bedoeld is: alleen de groepen met
   één apparaat mogen in beide.
"""
import ast
import json
import math
import os

import yaml
from jinja2 import Environment

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAD = f"{CONFIG}/packages/9 - Other/Groepen.yaml"
VEEL = f"{CONFIG}/packages/9 - Other/Veelgebruikers.yaml"

ALLE = {
    "sensor.garage_serverkast_vermogen",
    "sensor.garage_warmtepomp_vermogen",
    "sensor.garage_reserve_1_vermogen",
    "sensor.garage_reserve_2_vermogen",
    "sensor.meterkast_meterkast_beltrafo_vermogen",
    "sensor.meterkast_output_1_vermogen",
    "sensor.meterkast_output_2_vermogen",
    "sensor.meterkast_output_3_vermogen",
    "sensor.meterkast_airco_zolder_vermogen",
    "sensor.meterkast_beneden_vermogen",
    "sensor.meterkast_keuken_eiland_vermogen",
    "sensor.meterkast_1e_verdieping_vermogen",
    # 4PM 4, groep 9-10-11-12 (21 december 2026)
    "sensor.meterkast_technische_ruimte_zolder_vermogen",
    "sensor.meterkast_keuken_aanrecht_vermogen",
    "sensor.meterkast_oven_vermogen",
    "sensor.meterkast_quooker_vaatwasser_vermogen",
}
EEN_APPARAAT = {
    "sensor.garage_serverkast_vermogen",
    "sensor.garage_warmtepomp_vermogen",
    "sensor.meterkast_airco_zolder_vermogen",
    "sensor.meterkast_oven_vermogen",
    # Wasdroger en wasmachine (2 januari 2027)
    "sensor.garage_reserve_1_vermogen",
    "sensor.garage_reserve_2_vermogen",
}


def is_number(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return False
    return not (math.isnan(f) or math.isinf(f))


def f_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def native(s):
    # Zoals HA een `variables:`-waarde teruggeeft: als het een Python-literal
    # is, dat type; anders de tekst.
    s = s.strip()
    try:
        return ast.literal_eval(s)
    except (ValueError, SyntaxError):
        return s


def laad():
    with open(PAD) as fh:
        blok = yaml.safe_load(fh)["groepen_package"]["template"][0]
    acties = blok["action"]
    return acties[0]["variables"]["groepen"], acties[1]["variables"], blok["sensor"][0]


def render(states, huis_w=None):
    groepen, var, sensor = laad()
    env = Environment()
    env.filters["float"] = f_float
    env.filters["to_json"] = json.dumps
    env.filters["from_json"] = json.loads
    env.globals["is_number"] = is_number
    env.globals["states"] = lambda e: states.get(e, "unknown")
    env.globals["state_attr"] = lambda e, a: huis_w if (e, a) == ("sensor.huis_verbruik", "huis_w") else None
    ctx = {"groepen": groepen}
    ctx["gemeten"] = native(env.from_string(var["gemeten"]).render(**ctx))
    ctx["huis_w"] = native(env.from_string(var["huis_w"]).render(**ctx))
    state = int(env.from_string(sensor["state"]).render(**ctx))
    attrs = {k: native(env.from_string(v).render(**ctx)) for k, v in sensor["attributes"].items()}
    return state, attrs


def test_alle_groepmeters_erin_met_unieke_namen():
    groepen, _, sensor = laad()
    assert set(groepen) == ALLE
    namen = list(groepen.values())
    assert len(namen) == len(set(namen))
    assert sensor["unit_of_measurement"] == "W"
    assert sensor["unique_id"] == "groepen"


def test_som_sortering_en_ruis():
    state, a = render({
        "sensor.garage_serverkast_vermogen": "114.6",
        "sensor.meterkast_beneden_vermogen": "312.1",
        "sensor.garage_reserve_1_vermogen": "-1.3",
        "sensor.meterkast_output_1_vermogen": "unavailable",
    }, huis_w=988)
    assert state == 115 + 312
    assert [g["watt"] for g in a["groepen"]] == [312, 115, 0]
    assert a["groepen"][0]["naam"] == "Beneden"
    assert a["meldend"] == 3
    assert a["aantal"] == len(ALLE)


def test_ongemeten_is_huis_min_groepen():
    _, a = render({"sensor.meterkast_beneden_vermogen": "300"}, huis_w=988)
    assert a["huis_w"] == 988
    assert a["ongemeten_w"] == 688


def test_ongemeten_nooit_onder_nul():
    # De meters en de omvormer melden niet op hetzelfde moment.
    _, a = render({"sensor.meterkast_beneden_vermogen": "1200"}, huis_w=988)
    assert a["ongemeten_w"] == 0


def test_zonder_huisverbruik_geen_verzonnen_getal():
    state, a = render({"sensor.meterkast_beneden_vermogen": "300"}, huis_w=None)
    assert state == 300
    assert a["huis_w"] is None
    assert a["ongemeten_w"] is None


def test_alleen_groepen_met_een_apparaat_ook_in_veelgebruikers():
    with open(VEEL) as fh:
        blok = next(b for b in yaml.safe_load(fh)["veelgebruikers_package"]["template"] if "trigger" in b)
    stekkers = blok["action"][0]["variables"]["stekkers"]
    assert set(stekkers) & ALLE == EEN_APPARAAT


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-v"]))


def test_live_alle_groepmeters_bestaan():
    """Live (als /tmp/states.json er is): elke groepmeter in Groepen.yaml
    bestaat echt in HA, en elke Shelly-groepmeter (een `_vermogen` met een
    eigen `_overstroom`-sensor in de garage of meterkast) staat in de lijst.
    Zo valt een nieuwe 4PM die nog niet is toegevoegd vanzelf op."""
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        return
    with open(pad, encoding="utf-8") as fh:
        live = {e["entity_id"] for e in json.load(fh)}
    groepen, _, _ = laad()
    assert set(groepen) - live == set(), "groepmeter bestaat niet in HA"
    shelly = {
        e.replace("binary_sensor.", "sensor.").replace("_overstroom", "_vermogen")
        for e in live
        if e.startswith(("binary_sensor.meterkast_", "binary_sensor.garage_"))
        and e.endswith("_overstroom")
    }
    assert shelly - set(groepen) == set(), "Shelly-groepmeter ontbreekt in Groepen.yaml"
