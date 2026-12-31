"""Test van de koppeling Alarmo -> alarm van UniFi Protect (31-12-2026).

Gaat dit mis, dan is het huis onbewaakt of gaat de sirene af terwijl iedereen thuis is.
De sjablonen uit de automatisering worden hier echt uitgerekend. Getest wordt:

- per stand van Alarmo gaat het juiste profiel aan en het andere uit;
- uit = allebei uit, ook als HA denkt dat ze al uit staan;
- een herstart van HA, en `pending`/`triggered` van Alarmo, schakelen niets;
- een paneel dat al aanstaat of afgaat wordt niet opnieuw ingeschakeld;
- volgt Protect niet, dan komt er een melding;
- met /tmp/states.json: de panelen bestaan live en kunnen `alarm_arm_away`.

Draaien:  python -m pytest tests/test_protect_alarm.py
"""

import json
import os
from pathlib import Path

import pytest
import yaml
from jinja2.nativetypes import NativeEnvironment

BASIS = Path(__file__).resolve().parent.parent
BESTAND = BASIS / "packages/0 - Ground Floor/Hallway/Alarm.yaml"
ALARMO = "alarm_control_panel.alarmo"
AWAY = "alarm_control_panel.garage_network_video_recorder_g2_garage_away"
NIGHT = "alarm_control_panel.garage_network_video_recorder_g2_garage_night"


class Lader(yaml.SafeLoader):
    """SafeLoader die `!secret` e.d. als tekst laat staan."""


Lader.add_multi_constructor("!", lambda lader, tag, node: f"!{tag}")
PAKKET = yaml.load(BESTAND.read_text(encoding="utf-8"), Loader=Lader)  # noqa: S506 - eigen SafeLoader
AUTO = next(a for a in PAKKET["hallway_alarm_package"]["automation"]
            if a["id"] == "alarm_protect_follows_alarmo")
VARS = AUTO["actions"][0]["variables"]
HERHAAL = AUTO["actions"][1]["repeat"]
CONTROLE = AUTO["actions"][2]


def reken(sjabloon, standen, **variabelen):
    env = NativeEnvironment()
    env.globals["states"] = lambda e: standen.get(e, "unknown")
    env.tests["is_state"] = lambda e, s: standen.get(e, "unknown") == s
    return env.from_string(sjabloon).render(**variabelen)


def variabelen(standen):
    uit = {}
    for naam, waarde in VARS.items():
        uit[naam] = reken(waarde, standen, **uit)
    return uit


def stappen(alarmo, away="disarmed", night="disarmed"):
    """De opdrachten die één poging naar Protect stuurt."""
    standen = {ALARMO: alarmo, AWAY: away, NIGHT: night}
    v = variabelen(standen)
    uitzetten, als = HERHAAL["sequence"][:2]
    assert uitzetten["action"] == "alarm_control_panel.alarm_disarm"
    opdrachten = [("uit", e) for e in reken(uitzetten["target"]["entity_id"], standen, **v)]
    if reken(als["if"][0]["value_template"], standen, **v):
        aan = als["then"][0]
        assert aan["action"] == "alarm_control_panel.alarm_arm_away"
        opdrachten.append(("aan", reken(aan["target"]["entity_id"], standen, **v)))
    return opdrachten


def volgt(alarmo, away, night):
    standen = {ALARMO: alarmo, AWAY: away, NIGHT: night}
    return reken(CONTROLE["if"][0]["value_template"], standen, **variabelen(standen))


@pytest.mark.parametrize(("alarmo", "verwacht"), [
    ("armed_away", [("uit", NIGHT), ("aan", AWAY)]),
    ("armed_vacation", [("uit", NIGHT), ("aan", AWAY)]),
    ("armed_home", [("uit", AWAY), ("aan", NIGHT)]),
    ("armed_night", [("uit", AWAY), ("aan", NIGHT)]),
    ("disarmed", [("uit", AWAY), ("uit", NIGHT)]),
])
def test_juiste_profiel_per_stand(alarmo, verwacht):
    assert stappen(alarmo) == verwacht


def test_wisselen_zet_het_oude_profiel_uit():
    assert stappen("armed_home", away="armed_away") == [("uit", AWAY), ("aan", NIGHT)]


@pytest.mark.parametrize("stand", ["arming", "armed_away", "pending", "triggered"])
def test_actief_profiel_niet_opnieuw_inschakelen(stand):
    assert stappen("armed_away", away=stand) == [("uit", NIGHT)]


def test_herstart_en_afgaan_schakelen_niets():
    (trigger,) = AUTO["triggers"]
    assert trigger["entity_id"] == ALARMO
    assert set(trigger["not_from"]) == {"unknown", "unavailable"}
    assert set(trigger["to"]) == {"armed_away", "armed_vacation", "armed_home", "armed_night", "disarmed"}


def test_uitschakelen_wacht_niet_op_inschakelen():
    assert AUTO["mode"] == "restart"
    uitzetten, als = HERHAAL["sequence"][:2]
    # Zonder continue_on_error stopt een storing bij Protect ook de melding.
    assert uitzetten["continue_on_error"] is True
    assert als["then"][0]["continue_on_error"] is True


@pytest.mark.parametrize(("standen", "goed"), [
    (("armed_away", "armed_away", "disarmed"), True),
    (("armed_away", "arming", "disarmed"), True),
    (("armed_away", "disarmed", "disarmed"), False),
    (("armed_away", "armed_away", "armed_away"), False),
    (("armed_home", "disarmed", "armed_away"), True),
    (("armed_home", "armed_away", "disarmed"), False),
    (("disarmed", "disarmed", "disarmed"), True),
    (("disarmed", "disarmed", "armed_away"), False),
    (("disarmed", "unavailable", "disarmed"), False),
    (("armed_away", "unavailable", "unavailable"), False),
])
def test_controle_ziet_of_protect_volgt(standen, goed):
    assert volgt(*standen) is goed


def test_melding_alleen_als_protect_niet_volgt():
    assert CONTROLE["then"] == []
    (melding,) = CONTROLE["else"]
    assert melding["action"] == "script.notify_critical"
    tekst = melding["data"]["bericht"]
    assert "sirene" in reken(tekst, {}, aan="")
    assert "niet bewaakt" in reken(tekst, {}, aan=AWAY)


def test_twee_pogingen_en_dan_stoppen():
    (of,) = HERHAAL["until"]
    assert of["condition"] == "or"
    pogingen, goed = (c["value_template"] for c in of["conditions"])
    env = NativeEnvironment()
    assert [env.from_string(pogingen).render(repeat={"index": i}) for i in (1, 2)] == [False, True]
    assert goed == CONTROLE["if"][0]["value_template"] == HERHAAL["sequence"][3]["wait_template"]


@pytest.mark.skipif(not os.path.exists("/tmp/states.json"), reason="geen /tmp/states.json")
def test_panelen_bestaan_live():
    live = {s["entity_id"]: s for s in json.loads(Path("/tmp/states.json").read_text(encoding="utf-8"))}
    for paneel in (AWAY, NIGHT):
        assert paneel in live
        assert live[paneel]["attributes"]["supported_features"] & 2, "kent alarm_arm_away niet"
