"""Test van de zonverwachting (packages/3 - Outside/Backyard/Solarpanels.yaml), 5 december 2026.

Draaien:  .venv/bin/python tests/test_zonverwachting.py      (nodig: jinja2, pyyaml)

De drie sensoren `forecast_solar_production_today`, `_today_remaining` en
`_tomorrow` tellen de Forecast.Solar-verwachting van ALLE arrays op. Tot
15-08-2026 telde de batterijregie maar één array mee en zat daardoor ~35% te
laag; sinds 4-12-2026 ligt er een derde array (zolder achterzijde). Bewaakt
wordt:
1. elke sensor telt precies de drie arrays op, met de juiste periode per
   array (vandaag / resterend / morgen - niet per ongeluk een mix);
2. de som klopt, en de sensor is unavailable zodra één array geen waarde
   heeft (dan liever niets dan een te lage verwachting);
3. (live, met /tmp/states.json) alle bronnen bestaan in HA.
"""
import json
import os
import re

import yaml
from jinja2 import Environment

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAD = os.path.join(CONFIG, "packages", "3 - Outside", "Backyard", "Solarpanels.yaml")

# Per array: entity-id per periode. Een nieuw array: hier een regel erbij.
ARRAYS = {
    "overkapping": {
        "vandaag": "sensor.energy_production_today",
        "resterend": "sensor.energy_production_today_remaining",
        "morgen": "sensor.energy_production_tomorrow",
    },
    "zolder voorzijde": {
        "vandaag": "sensor.overloop_zolder_zonnepanelen_schatting_geschatte_energieproductie_vandaag",
        "resterend": "sensor.overloop_zolder_zonnepanelen_schatting_geschatte_energieproductie_resterend_vandaag",
        "morgen": "sensor.overloop_zolder_zonnepanelen_schatting_geschatte_energieproductie_morgen",
    },
    "zolder achterzijde": {
        "vandaag": "sensor.zolder_achterzijde_zonnepanelen_schatting_geschatte_energieproductie_vandaag",
        "resterend": "sensor.zolder_achterzijde_zonnepanelen_schatting_geschatte_energieproductie_resterend_vandaag",
        "morgen": "sensor.zolder_achterzijde_zonnepanelen_schatting_geschatte_energieproductie_morgen",
    },
}
SENSOREN = {
    "forecast_solar_production_today": "vandaag",
    "forecast_solar_production_today_remaining": "resterend",
    "forecast_solar_production_tomorrow": "morgen",
}


def _sensoren():
    with open(PAD, encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    uit = {}
    for blok in doc["backyard_solarpanels_package"]["template"]:
        for s in blok.get("sensor", []):
            uit[s["unique_id"]] = s
    return uit


S = _sensoren()
STATES = {}
UNAVAILABLE = ("unknown", "unavailable", None)


def _env():
    env = Environment()
    env.globals["states"] = lambda e: STATES.get(e, "unknown")
    env.globals["has_value"] = lambda e: STATES.get(e) not in UNAVAILABLE
    env.filters["float"] = lambda v, d=0: float(v) if re.fullmatch(r"-?\d+(\.\d+)?", str(v)) else d
    return env


ENV = _env()


def render(uid, veld):
    return ENV.from_string(S[uid][veld]).render().strip()


def test_elke_sensor_telt_alle_arrays_met_de_juiste_periode():
    for uid, periode in SENSOREN.items():
        tekst = S[uid]["state"] + S[uid]["availability"]
        gebruikt = set(re.findall(r"sensor\.[a-z0-9_]+", tekst))
        verwacht = {a[periode] for a in ARRAYS.values()}
        assert gebruikt == verwacht, (uid, gebruikt ^ verwacht)
        # In state én availability: anders telt hij een array dat weg is als 0.
        for e in verwacht:
            assert e in S[uid]["state"] and e in S[uid]["availability"], (uid, e)


def test_som_klopt():
    for uid, periode in SENSOREN.items():
        STATES.clear()
        for i, a in enumerate(ARRAYS.values()):
            STATES[a[periode]] = str([1.25, 2.5, 3.125][i])
        assert render(uid, "availability") == "True", uid
        assert float(render(uid, "state")) == 6.875, uid


def test_een_array_weg_is_unavailable():
    for uid, periode in SENSOREN.items():
        for weg in ARRAYS.values():
            STATES.clear()
            for a in ARRAYS.values():
                STATES[a[periode]] = "unavailable" if a is weg else "2.0"
            assert render(uid, "availability") == "False", (uid, weg[periode])


def test_live_bronnen_bestaan():
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        return
    with open(pad, encoding="utf-8") as f:
        states = {e["entity_id"]: e["state"] for e in json.load(f)}
    for a in ARRAYS.values():
        for e in a.values():
            assert e in states, f"{e} bestaat niet in HA"


if __name__ == "__main__":
    for naam, fn in list(globals().items()):
        if naam.startswith("test_"):
            fn()
            print(f"ok  {naam}")
