"""Offline test: de stekkerdozen onder de overkapping volgen de achtertuinlampen (22 november 2026).

Draaien:  python3 tests/test_achtertuin_stekkerdozen.py      (nodig: jinja2, pyyaml)
          of: python3 -m pytest tests/test_achtertuin_stekkerdozen.py

Leest `lights_backyard_stekkerdozen_volgen` letterlijk uit
packages/3 - Outside/Backyard/Lights.yaml en rekent hem door:

1. lampen aan -> stekkerdozen aan, lampen uit -> stekkerdozen uit;
2. `unavailable`/`unknown` van de lampengroep doet niets (de trigger luistert
   alleen naar on/off);
3. tijdens het attentiesignaal van een kinderdeur gaan ze NIET aan (de
   ademende overkappingsspot kan de groep kort `on` maken), uit mag altijd;
4. de schakelaar en de timer worden letterlijk zo genoemd, en (live, als
   /tmp/states.json er is) bestaan ze ook echt.
"""
import json
import os

import yaml
from jinja2 import Environment

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAKKET = f"{CONFIG}/packages/3 - Outside/Backyard/Lights.yaml"
LAMPEN = "light.achtertuin_lampen"
STEKKER = "switch.achtertuin_achtertuin_overkapping_stopcontact_stekkerdozen"
TIMER = "timer.kinderdeur_attentie_bezig"

with open(PAKKET, encoding="utf-8") as f:
    AUTO = next(a for a in yaml.safe_load(f)["backyard_lights_package"]["automation"]
                if a["id"] == "lights_backyard_stekkerdozen_volgen")


class _S:
    def __init__(self, state):
        self.state = state


def draai(naar, timer="idle"):
    """Geeft de aangeroepen actie terug, of None als er niets gebeurt."""
    trig = AUTO["triggers"][0]
    if naar not in trig["to"]:
        return None
    env = Environment()
    ctx = {"trigger": {"to_state": _S(naar)},
           "is_state": lambda e, s: e == TIMER and timer == s}
    for c in AUTO["conditions"]:
        if env.from_string(c["value_template"]).render(**ctx).strip() != "True":
            return None
    a = AUTO["actions"][0]
    return env.from_string(a["action"]).render(**ctx), a["target"]["entity_id"]


def test_aan_en_uit_volgen():
    assert draai("on") == ("switch.turn_on", STEKKER)
    assert draai("off") == ("switch.turn_off", STEKKER)


def test_onbeschikbaar_doet_niets():
    assert draai("unavailable") is None
    assert draai("unknown") is None


def test_attentiesignaal_kinderdeur():
    assert draai("on", timer="active") is None
    assert draai("off", timer="active") == ("switch.turn_off", STEKKER)
    assert draai("on", timer="paused") == ("switch.turn_on", STEKKER)


def test_trigger_en_modus():
    t = AUTO["triggers"][0]
    assert t["trigger"] == "state" and t["entity_id"] == LAMPEN
    assert AUTO["mode"] == "restart"


def test_timer_bestaat_in_config():
    pad = f"{CONFIG}/packages/1 - First Floor/Bedroom Maxi/Door Opened During Bedtime Maxi.yaml"
    with open(pad, encoding="utf-8") as f:
        assert TIMER.split(".")[1] in yaml.safe_load(f)["maxi_opened_door_bedtime_package"]["timer"]


def test_live_entiteiten_bestaan():
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        return
    with open(pad, encoding="utf-8") as f:
        live = {e["entity_id"] for e in json.load(f)}
    for e in (LAMPEN, STEKKER, TIMER):
        assert e in live, f"{e} bestaat niet in Home Assistant"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for naam, f in tests:
        f()
        print(f"ok  {naam}")
    print(f"{len(tests)} tests geslaagd")
