"""Offline test: de kerstboom volgt het woonkamerlicht (28 november 2026).

Draaien:  python3 tests/test_woonkamer_kerstboom.py      (nodig: jinja2, pyyaml)
          of: python3 -m pytest tests/test_woonkamer_kerstboom.py

Leest `livingroom_kerstboom_volgen` letterlijk uit
packages/0 - Ground Floor/Livingroom/Lights.yaml en rekent hem door:

1. een van de twee woonkamergroepen aan -> kerstboom aan;
2. pas uit als BEIDE groepen uit zijn (spots uit terwijl de Hue-lampen nog
   branden laat de boom aan);
3. `unavailable`/`unknown` van een groep triggert niets;
4. een onbereikbaar stopcontact (na de kerst eruit) krijgt geen commando, en
   een boom die al goed staat ook niet;
5. (live, als /tmp/states.json er is) de entiteiten bestaan echt.
"""
import json
import os

import yaml
from jinja2 import Environment

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAKKET = f"{CONFIG}/packages/0 - Ground Floor/Livingroom/Lights.yaml"
LAMPEN = "light.woonkamer_lampen"
SPOTS = "light.woonkamer_spots"
BOOM = "switch.woonkamer_woonkamer_stopcontact_kerstboom"

with open(PAKKET, encoding="utf-8") as f:
    AUTO = next(a for a in yaml.safe_load(f)["livingsroom_lights_package"]["automation"]
                if a["id"] == "livingroom_kerstboom_volgen")


def draai(lampen, spots, boom, getriggerd="on"):
    """Toestand NA de wijziging; `getriggerd` is de nieuwe stand van de groep
    die veranderde. Geeft de aangeroepen actie terug, of None."""
    if getriggerd not in AUTO["triggers"][0]["to"]:
        return None
    staat = {LAMPEN: lampen, SPOTS: spots, BOOM: boom}
    env = Environment()
    ctx = {"is_state": lambda e, s: staat.get(e) == s,
           "states": lambda e: staat.get(e, "unknown")}
    for c in AUTO["conditions"]:
        if env.from_string(c["value_template"]).render(**ctx).strip() != "True":
            return None
    a = AUTO["actions"][0]
    return env.from_string(a["action"]).render(**ctx).strip(), a["target"]["entity_id"]


def test_aan_met_een_van_beide_groepen():
    assert draai("on", "off", "off") == ("switch.turn_on", BOOM)
    assert draai("off", "on", "off") == ("switch.turn_on", BOOM)
    assert draai("on", "on", "off") == ("switch.turn_on", BOOM)


def test_pas_uit_als_alles_uit_is():
    assert draai("off", "off", "on", getriggerd="off") == ("switch.turn_off", BOOM)
    # spots uit, Hue-lampen branden nog: boom blijft aan
    assert draai("on", "off", "on", getriggerd="off") is None
    assert draai("off", "on", "on", getriggerd="off") is None


def test_andere_groep_onbereikbaar():
    assert draai("unavailable", "on", "off") == ("switch.turn_on", BOOM)
    assert draai("off", "unavailable", "on", getriggerd="off") == ("switch.turn_off", BOOM)


def test_onbeschikbaar_triggert_niets():
    assert draai("unavailable", "off", "on", getriggerd="unavailable") is None
    assert draai("unknown", "off", "on", getriggerd="unknown") is None


def test_stopcontact_onbereikbaar_of_al_goed():
    assert draai("on", "off", "unavailable") is None
    assert draai("off", "off", "unknown", getriggerd="off") is None
    assert draai("on", "on", "on") is None
    assert draai("off", "off", "off", getriggerd="off") is None


def test_trigger_en_modus():
    t = AUTO["triggers"][0]
    assert t["trigger"] == "state" and t["entity_id"] == [LAMPEN, SPOTS]
    assert t["to"] == ["on", "off"]
    assert AUTO["mode"] == "restart"


def test_live_entiteiten_bestaan():
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        return
    with open(pad, encoding="utf-8") as f:
        live = {e["entity_id"] for e in json.load(f)}
    for e in (LAMPEN, SPOTS, BOOM):
        assert e in live, f"{e} bestaat niet in Home Assistant"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for naam, f in tests:
        f()
        print(f"ok  {naam}")
    print(f"{len(tests)} tests geslaagd")
