"""Test van `packages/9 - Other/Presence.yaml` (Robin thuis / Samantha thuis).

Op 30-12-2026 bleken beide wifi-trackers niet meer te bestaan in HA. Dat geeft geen
fout: het wifi-signaal telt dan stil niet mee. Getest wordt, met de kansen uit het
YAML-bestand:

- de oude namen zijn weg en de gebruikte entiteiten bestaan live (/tmp/states.json);
- GPS beslist: wifi alleen zet niemand thuis, en wegvallende wifi zet niemand weg.

Draaien:  python -m pytest tests/test_presence.py
"""

import json
import os

import pytest
import yaml

PAKKET = os.path.join(os.path.dirname(__file__), "..", "packages", "9 - Other", "Presence.yaml")


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)

with open(PAKKET, encoding="utf-8") as fh:
    TEKST = fh.read()
PKG = next(iter(yaml.load(TEKST, Loader=_Loader).values()))
SENSOREN = {s["name"]: s for s in PKG["binary_sensor"]}


def kans(sensor, **standen):
    """De Bayesiaanse kans zoals HA hem rekent; None = niet beschikbaar, telt niet mee."""
    p = sensor["prior"]
    for o in sensor["observations"]:
        stand = standen["gps" if o["entity_id"].startswith("person.") else "wifi"]
        if stand is None:
            continue
        waar, onwaar = o["prob_given_true"], o["prob_given_false"]
        if stand != o["to_state"]:
            waar, onwaar = 1 - waar, 1 - onwaar
        p = p * waar / (p * waar + (1 - p) * onwaar)
    return p


def test_beide_sensoren_met_gps_en_wifi():
    assert set(SENSOREN) == {"Robin thuis", "Samantha thuis"}
    for s in SENSOREN.values():
        assert sorted(o["entity_id"].split(".")[0] for o in s["observations"]) == ["device_tracker", "person"]


@pytest.mark.parametrize("naam", ["Robin thuis", "Samantha thuis"])
@pytest.mark.parametrize("gps, wifi, thuis", [
    ("home", "home", True),
    ("home", "not_home", True),
    ("home", None, True),
    ("not_home", "home", False),
    ("not_home", "not_home", False),
    ("not_home", None, False),
])
def test_gps_beslist(naam, gps, wifi, thuis):
    s = SENSOREN[naam]
    assert (kans(s, gps=gps, wifi=wifi) >= s["probability_threshold"]) is thuis


def test_oude_trackers_weg():
    assert "device_tracker.iphone_9" not in TEKST
    assert "device_tracker.apple_iphone_samantha" not in TEKST


def test_entiteiten_bestaan_live():
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        pytest.skip("geen dump van HA")
    with open(pad, encoding="utf-8") as fh:
        live = {e["entity_id"] for e in json.load(fh)}
    gebruikt = {o["entity_id"] for s in SENSOREN.values() for o in s["observations"]}
    assert gebruikt <= live, gebruikt - live
