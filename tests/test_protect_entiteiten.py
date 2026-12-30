"""Offline test van de UniFi Protect-koppeling (30 december 2026).

Draaien:  python3 -m pytest tests/test_protect_entiteiten.py   (nodig: pyyaml, jinja2)

Protect is opnieuw toegevoegd (nu vanaf de UNVR) en de entiteiten kregen namen
als <area>_<apparaat>_<entiteit>. Bewaakt wordt:
1. de oude id's staan nergens meer in de config;
2. de plekken die op een camera leunen gebruiken de camera van de juiste RUIMTE
   (de oude G4 Instants uit keuken en woonkamer hangen nu in entree en speelkamer);
3. het slot opent alleen op een verse, herkende vingerafdruk;
4. (live, als /tmp/states.json er is) alle gebruikte Protect-id's bestaan echt.
"""
import datetime as dt
import json
import os
import re
from types import SimpleNamespace as NS

import jinja2
import pytest
import yaml

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAPPEN = ["packages", "blueprints", "dashboards", "custom_templates"]
OUD = re.compile(
    r"\b(?:(?:camera|binary_sensor|switch|event)\.g4_doorbell_|"
    r"(?:camera|binary_sensor|switch)\.g4_instant_|"
    r"(?:camera|binary_sensor|switch)\.g6_180_)[a-z0-9_]+"
)
PROTECT = re.compile(
    r"\b(?:camera|binary_sensor|switch|event)\.[a-z0-9_]*"
    r"(?:g4_doorbell|g4_instant|g5_ultra_turret|g5_turret_ultra|g6_180|g6_instant)[a-z0-9_]*"
)
BEL = "camera.voortuin_g4_doorbell_voortuin_high_resolution_channel"
VOORTUIN = "camera.voortuin_g6_180_voortuin_high_resolution_channel"
VERWACHT = {
    "packages/0 - Ground Floor/Hallway/Doors.yaml": [BEL],
    "packages/9 - Other/Alarm.yaml": [VOORTUIN],
    "packages/9 - Other/Lights.yaml": [
        "binary_sensor.woonkamer_g6_instant_woonkamer_beweging",
        "binary_sensor.keuken_g6_instant_keuken_beweging",
    ],
    "packages/3 - Outside/Frontyard/Movement.yaml": [
        "binary_sensor.voortuin_g6_180_voortuin_persoon_gedetecteerd",
    ],
    "dashboards/home/overzicht.yaml": [BEL, VOORTUIN],
    "dashboards/home/dashboard.yaml": [BEL, "binary_sensor.keuken_g6_instant_keuken_beweging"],
}
VINGER = "event.voortuin_g4_doorbell_voortuin_vingerafdruk"


class HALoader(yaml.SafeLoader):
    """SafeLoader die HA-tags als !include en !secret negeert."""


HALoader.add_multi_constructor("!", lambda loader, suffix, node: None)


def lees(rel):
    with open(f"{CONFIG}/{rel}", encoding="utf-8") as f:
        return f.read()


def bestanden():
    for basis in MAPPEN:
        for map_, _, namen in os.walk(f"{CONFIG}/{basis}"):
            for n in namen:
                if n.endswith((".yaml", ".jinja")):
                    yield os.path.relpath(os.path.join(map_, n), CONFIG)


def test_oude_ids_nergens_meer():
    resten = {b: OUD.findall(lees(b)) for b in bestanden()}
    assert not {b: r for b, r in resten.items() if r}


@pytest.mark.parametrize("rel", VERWACHT)
def test_juiste_camera_per_plek(rel):
    tekst = lees(rel)
    yaml.load(tekst, Loader=HALoader)
    assert [e for e in VERWACHT[rel] if e not in tekst] == []


def test_cameradashboard_toont_alle_cameras_een_keer():
    kaart = yaml.load(lees("dashboards/home/cameras.yaml"), Loader=HALoader)["cards"][0]
    ids = [c["camera_entity"] for c in kaart["cameras"]]
    assert len(ids) == len(set(ids)) == 9


def slot():
    pakket = next(iter(yaml.load(
        lees("packages/0 - Ground Floor/Hallway/Lock.yaml"), Loader=HALoader).values()))
    return next(a for a in pakket["automation"] if a.get("id") == "hallway_lock_unlock_fingerprint")


NU = dt.datetime(2026, 12, 30, 15, 0, tzinfo=dt.timezone.utc)
VERS = "2026-12-30T14:59:59.500+00:00"
OUDER = "2026-12-22T17:16:55.632+00:00"


def als_datum(waarde, default=None):
    try:
        return dt.datetime.fromisoformat(waarde)
    except ValueError:
        return default


def st(state, soort="identified", ulp="abc", **extra):
    return NS(state=state, attributes=type("A", (dict,), {"__getattr__": dict.get})(
        event_type=soort, ulp_id=ulp, **extra))


@pytest.mark.parametrize("oud, nieuw, open_", [
    (st(OUDER), st(VERS), True),
    (st("unknown"), st(VERS), True),                   # eerste scan na toevoegen
    (st("unknown"), st("unknown"), False),             # gezien op 30-12-2026
    (st(VERS), st(VERS), False),                       # alleen attributen gewijzigd
    (st("unknown"), st(OUDER), False),                 # oude scan komt terug
    (st("unavailable"), st(VERS), False),
    (st(OUDER, restored=True), st(VERS), False),
    (None, st(VERS), False),
    (st(OUDER), None, False),
    (st(OUDER), st(VERS, "not_identified", ""), False),
    (st(OUDER), st(VERS, ulp=""), False),
    (st(OUDER), st(VERS, ulp=None), False),
])
def test_slot_opent_alleen_op_verse_scan(oud, nieuw, open_):
    sjabloon = next(c for c in slot()["conditions"] if c["condition"] == "template")
    omg = jinja2.Environment()
    omg.globals.update(now=lambda: NU, as_datetime=als_datum)
    uit = omg.from_string(sjabloon["value_template"]).render(
        trigger=NS(event=NS(data=NS(old_state=oud, new_state=nieuw))))
    assert uit.strip() == str(open_)


def test_slot_luistert_alleen_naar_de_vingerafdruk():
    a = slot()
    assert [t["event_data"]["entity_id"] for t in a["triggers"]] == [VINGER]
    personen = next(c for c in a["conditions"] if c["condition"] == "or")["conditions"]
    assert personen and all(
        c["entity_id"] == VINGER and c["attribute"] == "ulp_id" and c["state"] for c in personen)


def test_live_protect_ids_bestaan():
    if not os.path.exists("/tmp/states.json"):
        pytest.skip("geen /tmp/states.json")
    with open("/tmp/states.json", encoding="utf-8") as f:
        live = {s["entity_id"] for s in json.load(f)}
    gebruikt = {e for b in bestanden() for e in PROTECT.findall(lees(b))}
    assert gebruikt and not gebruikt - live
