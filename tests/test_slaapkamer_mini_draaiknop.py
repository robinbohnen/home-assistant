"""Offline test: de draaiknop (IKEA BILRESA) in de slaapkamer van Mini (1 december 2026).

Draaien:  python3 tests/test_slaapkamer_mini_draaiknop.py      (nodig: jinja2, pyyaml)
          of: python3 -m pytest tests/test_slaapkamer_mini_draaiknop.py

Leest `bedroom_mini_draaiknop` letterlijk uit
packages/2 - Second Floor/Bedroom Mini/Lights.yaml en rekent hem door zoals Home
Assistant dat doet (variabelen -> condities -> choose):

1. de negen event-entiteiten zitten in de goede trigger (rechtsom/linksom/drukken),
   op alle drie de kanalen;
2. rechtsom = N tikjes feller, tot 100%; uit + rechtsom zet hem aan;
3. linksom = N tikjes donkerder, nooit onder 1% en nooit uit; uit + linksom doet niets;
4. drukken (enkel, dubbel, ...) togglet; long_press/long_release doen niets;
5. een onbereikbare lampgroep krijgt geen commando;
6. unknown/unavailable van de knop triggert niets;
7. (live, als /tmp/states.json er is) de entiteiten bestaan echt.
"""
import ast
import json
import os

import yaml
from jinja2 import Environment

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAKKET = f"{CONFIG}/packages/2 - Second Floor/Bedroom Mini/Lights.yaml"
LAMP = "light.slaapkamer_mini_lampen"
KNOP = "event.slaapkamer_emma_slaapkamer_mini_draaiknop_knop_{}"

with open(PAKKET, encoding="utf-8") as f:
    AUTO = next(a for a in yaml.safe_load(f)["bedroom_mini_lights_package"]["automation"]
                if a["id"] == "bedroom_mini_draaiknop")

ENV = Environment()


def _native(tekst):
    """Zoals HA: een template die op een getal/bool/lijst lijkt, wordt dat type."""
    tekst = tekst.strip()
    try:
        return ast.literal_eval(tekst)
    except (ValueError, SyntaxError):
        return tekst


def _render(template, ctx):
    if not isinstance(template, str):
        return template
    return _native(ENV.from_string(template).render(**ctx))


def _trigger_id(entity_id):
    for t in AUTO["triggers"]:
        if entity_id in t["entity_id"]:
            return t["id"]
    return None


def draai(knop_nr, event_type, lamp="on", brightness=128, van="2026-12-01T19:00:00+00:00",
          naar="2026-12-01T19:00:05+00:00"):
    """Eén event van knop `knop_nr`. Geeft (actie, data) terug of None."""
    entity = KNOP.format(knop_nr)
    tid = _trigger_id(entity)
    t = next(t for t in AUTO["triggers"] if t["id"] == tid)
    if van in t["not_from"] or naar in t["not_to"]:
        return None
    staat = {LAMP: lamp, "input_number.lights_transition_seconds": "1"}
    attrs = {LAMP: {"brightness": brightness if lamp == "on" else None}}
    ctx = {
        "trigger": {"id": tid, "to_state": {"state": naar, "attributes": {"event_type": event_type}}},
        "is_state": lambda e, s: staat.get(e) == s,
        "states": lambda e: staat.get(e, "unknown"),
        "state_attr": lambda e, a: attrs.get(e, {}).get(a),
    }
    for naam, template in AUTO["variables"].items():
        ctx[naam] = _render(template, ctx)
    for c in AUTO["conditions"]:
        if _render(c["value_template"], ctx) is not True:
            return None
    for tak in AUTO["actions"][0]["choose"]:
        ok = True
        for c in tak["conditions"]:
            if c["condition"] == "trigger":
                ids = c["id"] if isinstance(c["id"], list) else [c["id"]]
                ok = tid in ids
            else:
                ok = _render(c["value_template"], ctx) is True
            if not ok:
                break
        if ok:
            stap = tak["sequence"][0]
            assert _render(stap["target"]["entity_id"], ctx) == LAMP
            data = {k: _render(v, ctx) for k, v in stap["data"].items()}
            return stap["action"], data
    return None


def pct(brightness):
    return round(brightness / 2.55)


def test_kanalen_en_richtingen():
    for kanaal in range(3):
        basis = kanaal * 3
        assert _trigger_id(KNOP.format(basis + 1)) == "rechtsom"
        assert _trigger_id(KNOP.format(basis + 2)) == "linksom"
        assert _trigger_id(KNOP.format(basis + 3)) == "drukken"
    alle = sorted(e for t in AUTO["triggers"] for e in t["entity_id"])
    assert alle == sorted(KNOP.format(n) for n in range(1, 10))


def test_rechtsom_feller():
    actie, data = draai(1, "multi_press_1", brightness=128)
    assert actie == "light.turn_on" and data["brightness_pct"] == pct(128) + 5
    actie, data = draai(4, "multi_press_4", brightness=128)
    assert data["brightness_pct"] == pct(128) + 20


def test_rechtsom_tot_100():
    _, data = draai(7, "multi_press_8", brightness=240)
    assert data["brightness_pct"] == 100
    assert draai(1, "multi_press_1", brightness=255) is None


def test_rechtsom_als_uit_zet_aan():
    actie, data = draai(1, "multi_press_3", lamp="off")
    assert actie == "light.turn_on" and data["brightness_pct"] == 15


def test_linksom_donkerder_maar_nooit_uit():
    actie, data = draai(2, "multi_press_2", brightness=128)
    assert actie == "light.turn_on" and data["brightness_pct"] == pct(128) - 10
    _, data = draai(5, "multi_press_8", brightness=20)
    assert data["brightness_pct"] == 1
    # al op 1%: geen commando, en zeker geen turn_off
    assert draai(8, "multi_press_1", brightness=3) is None


def test_linksom_als_uit_doet_niets():
    assert draai(2, "multi_press_3", lamp="off") is None


def test_drukken_togglet():
    for nr in (3, 6, 9):
        for gebaar in ("multi_press_1", "multi_press_2", "multi_press_3"):
            assert draai(nr, gebaar)[0] == "light.toggle"
            assert draai(nr, gebaar, lamp="off")[0] == "light.toggle"


def test_lang_drukken_doet_niets():
    assert draai(3, "long_press") is None
    assert draai(3, "long_release") is None
    assert draai(1, "") is None


def test_lampgroep_onbereikbaar():
    assert draai(3, "multi_press_1", lamp="unavailable") is None
    assert draai(1, "multi_press_1", lamp="unavailable") is None
    assert draai(2, "multi_press_1", lamp="unknown") is None


def test_onbeschikbare_knop_triggert_niets():
    assert draai(1, "multi_press_1", van="unavailable") is None
    assert draai(3, "multi_press_1", naar="unavailable") is None
    assert draai(3, "multi_press_1", van="unknown") is None


def test_modus():
    assert AUTO["mode"] == "queued"
    assert AUTO["actions"][0]["default"] == []


def test_live_entiteiten_bestaan():
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        return
    with open(pad, encoding="utf-8") as f:
        live = {e["entity_id"]: e for e in json.load(f)}
    assert LAMP in live, f"{LAMP} bestaat niet in Home Assistant"
    for n in range(1, 10):
        e = KNOP.format(n)
        assert e in live, f"{e} bestaat niet in Home Assistant"
        soorten = live[e]["attributes"]["event_types"]
        if _trigger_id(e) == "drukken":
            assert "long_press" in soorten, f"{e} is geen drukknop-endpoint"
        else:
            assert "long_press" not in soorten, f"{e} is geen draai-endpoint"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for naam, f in tests:
        f()
        print(f"ok  {naam}")
    print(f"{len(tests)} tests geslaagd")
