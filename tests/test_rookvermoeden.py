"""Offline test van het rookvermoeden in garage en meterkast (30 december 2026).

Draaien:  python3 -m pytest tests/test_rookvermoeden.py   (nodig: pyyaml, jinja2)

De UP Air Quality-sensoren hangen nu aan de UNVR en heten <ruimte>_up_air_quality_<ruimte>_*.
Een verkeerde naam geeft geen fout: de template zegt dan gewoon "geen rook". Bewaakt wordt:
1. de oude namen staan nergens meer in de config;
2. de drempels werken met de namen van nu, per ruimte;
3. de melding leest bestaande sensoren;
4. (live, als /tmp/states.json er is) alle gebruikte sensoren bestaan en meten.
"""
import json
import os
import re

import jinja2
import pytest
import yaml

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAKKET = f"{CONFIG}/packages/9 - Other/Rookvermoeden.yaml"
RUIMTES = ["garage", "meterkast"]
REF = "sensor.woonkamer_woonkamer_multisensor_pm2_5"
OUD = re.compile(r"\bsensor\.up_air_quality_(?:garage|meterkast)")
NIEUW = re.compile(r"\bsensor\.(?:garage|meterkast)_up_air_quality_(?:garage|meterkast)_[a-z0-9_]+")


def pm(ruimte):
    return f"sensor.{ruimte}_up_air_quality_{ruimte}_pm2_5"


def config_teksten():
    for basis in ("packages", "dashboards", "blueprints", "custom_templates"):
        for map_, _, namen in os.walk(f"{CONFIG}/{basis}"):
            for n in namen:
                if n.endswith((".yaml", ".jinja")):
                    pad = os.path.join(map_, n)
                    with open(pad, encoding="utf-8") as f:
                        yield os.path.relpath(pad, CONFIG), f.read()


def pakket():
    with open(PAKKET, encoding="utf-8") as f:
        return yaml.safe_load(f)["rookvermoeden_package"]


def ha_float(waarde, default=None):
    try:
        return float(waarde)
    except (TypeError, ValueError):
        return default


def render(sjabloon, staten, **extra):
    env = jinja2.Environment()
    env.filters["float"] = ha_float
    return env.from_string(sjabloon).render(
        states=lambda e: staten.get(e, "unknown"), **extra
    ).strip()


def rook(ruimte, staten):
    sensor = next(s for s in pakket()["template"][0]["binary_sensor"]
                  if s["unique_id"] == f"rookvermoeden_{ruimte}")
    return render(sensor["state"], staten).lower() == "true"


def test_oude_namen_zijn_weg():
    assert [p for p, t in config_teksten() if OUD.search(t)] == []


@pytest.mark.parametrize("ruimte", RUIMTES)
@pytest.mark.parametrize("waarde, woonkamer, verwacht", [
    ("120", "5", True),        # lokale rook
    ("35", "12.5", True),      # precies op de grens
    ("34.9", "5", False),      # onder de vaste ondergrens
    ("114", "128", False),     # koken: woonkamer net zo hoog
    ("100", "unavailable", True),   # geen referentie: vaste grens
    ("99", "unavailable", False),
    ("unavailable", "5", False),
])
def test_drempels(ruimte, waarde, woonkamer, verwacht):
    assert rook(ruimte, {pm(ruimte): waarde, REF: woonkamer}) is verwacht


@pytest.mark.parametrize("ruimte", RUIMTES)
def test_ruimtes_beinvloeden_elkaar_niet(ruimte):
    ander = next(r for r in RUIMTES if r != ruimte)
    assert rook(ruimte, {pm(ander): "300", pm(ruimte): "3", REF: "5"}) is False


@pytest.mark.parametrize("ruimte", RUIMTES)
def test_melding_leest_de_juiste_sensoren(ruimte):
    v = pakket()["automation"][0]["actions"][0]["variables"]
    basis = render(v["sensor"], {}, ruimte=ruimte)
    staten = {f"{basis}_pm2_5": "80", f"{basis}_temperatuur": "31.5", f"{basis}_koolstofdioxide": "900"}
    assert f"{basis}_pm2_5" == pm(ruimte)
    assert [render(v[k], staten, sensor=basis) for k in ("pm", "temp", "co2")] == ["80", "31.5", "900.0"]


def test_live_sensoren_bestaan_en_meten():
    if not os.path.exists("/tmp/states.json"):
        pytest.skip("geen /tmp/states.json")
    with open("/tmp/states.json", encoding="utf-8") as f:
        live = {s["entity_id"]: s["state"] for s in json.load(f)}
    gebruikt = {REF} | {pm(r) for r in RUIMTES}
    gebruikt |= {f"sensor.{r}_up_air_quality_{r}_{m}" for r in RUIMTES
                 for m in ("temperatuur", "koolstofdioxide")}
    for pad, tekst in config_teksten():
        for regel in tekst.splitlines():
            if not regel.lstrip().startswith("#"):
                gebruikt |= set(NIEUW.findall(regel))
    stuk = {e: live.get(e, "bestaat niet") for e in gebruikt
            if live.get(e) in (None, "unavailable", "unknown")}
    assert stuk == {}
