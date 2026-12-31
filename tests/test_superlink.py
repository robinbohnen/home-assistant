"""Test van de overstap naar UniFi SuperLink (USL Entry en USL Motion), 31-12-2026.

Een verkeerde entity-id geeft in HA geen fout: de lamp gaat gewoon niet aan en een open
deur wordt niet gemeld. Getest wordt:

- de oude Zigbee/Matter-id's staan nergens meer in packages, dashboards of sjablonen;
- twee oude melders werden er soms één: die staat dan niet dubbel in een lijst;
- "voordeur open terwijl niemand thuis" kijkt naar het Protect-alarm, niet naar Alarmo;
- met /tmp/states.json: de nieuwe id's bestaan live en hebben een herkenbare naam.

Draaien:  python -m pytest tests/test_superlink.py
"""

import json
import os
import re
from pathlib import Path

import pytest
import yaml
from jinja2 import Environment

BASIS = Path(__file__).resolve().parent.parent
B = "binary_sensor."
OUD = [B + n for n in (
    "entree_entree_voordeur_deur", "woonkamer_achterdeur_contact",
    "woonkamer_woonkamer_openslaande_deuren_deur", "speelkamer_openslaande_deuren_contact",
    "garage_achterdeur_contact", "entree_beweging_occupancy",
    "woonkamer_beweging_voor_occupancy", "woonkamer_beweging_achter_occupancy",
    "speelkamer_beweging_links_occupancy", "speelkamer_beweging_rechts_occupancy",
    "garage_beweging_voor_occupancy", "garage_beweging_achter_occupancy")]
NIEUW = {B + n for n in (
    "entree_usl_entry_voordeur_contact", "woonkamer_usl_entry_woonkamer_achterdeur_contact",
    "woonkamer_usl_entry_woonkamer_openslaande_deuren_contact",
    "speelkamer_usl_entry_speelkamer_openslaande_deuren_contact",
    "garage_usl_entry_garage_achterdeur_contact", "entree_usl_motion_entree_beweging",
    "woonkamer_usl_motion_woonkamer_voor_beweging", "woonkamer_usl_motion_woonkamer_achter_beweging",
    "speelkamer_usl_motion_speelkamer_beweging", "garage_usl_motion_garage_beweging")}
TEKST = {p: p.read_text(encoding="utf-8")
         for m in ("packages", "dashboards", "custom_templates")
         for p in (BASIS / m).rglob("*") if p.suffix in (".yaml", ".jinja")}
USL = re.compile(r"binary_sensor\.[a-z0-9_]*usl_(?:entry|motion)[a-z0-9_]*")
PANEEL = "alarm_control_panel.garage_network_video_recorder_g2_garage_"


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def test_oude_ids_weg():
    rest = [f"{p.name}: {o}" for p, t in TEKST.items() for o in OUD if re.search(re.escape(o) + r"\b", t)]
    assert not rest, rest


def test_nieuwe_ids_in_gebruik():
    assert {m for t in TEKST.values() for m in USL.findall(t)} == NIEUW


def _lijsten(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from _lijsten(v)
    elif isinstance(x, list):
        yield x
        for v in x:
            yield from _lijsten(v)


def test_niet_dubbel_in_een_lijst():
    for p, t in TEKST.items():
        if p.suffix != ".yaml" or "_usl_" not in t:
            continue
        for lijst in _lijsten(yaml.load(t, Loader=_Loader)):
            ids = [e for e in lijst if isinstance(e, str) and USL.fullmatch(e)]
            assert len(ids) == len(set(ids)), f"{p.name}: {ids}"


@pytest.mark.parametrize("away, night, melden", [
    ("disarmed", "disarmed", True),
    ("unavailable", "unknown", True),
    ("armed_away", "disarmed", False),
    ("disarmed", "armed_away", False),
    ("triggered", "disarmed", False),
])
def test_voordeurmelding_volgt_protect(away, night, melden):
    t = (BASIS / "packages/0 - Ground Floor/Hallway/Doors.yaml").read_text(encoding="utf-8")
    pkg = next(iter(yaml.load(t, Loader=_Loader).values()))
    a = next(a for a in pkg["automation"] if a["id"] == "hallway_frontdoor_opened_while_away")
    assert not any(c.get("entity_id") == "alarm_control_panel.alarmo" for c in a["conditions"])
    sjabloon = next(c["value_template"] for c in a["conditions"] if c.get("alias") == "Protect-alarm staat niet aan")
    standen = {PANEEL + "away": away, PANEEL + "night": night}
    uit = Environment().from_string(sjabloon).render(states=lambda e: standen[e])
    assert (uit.strip() == "True") is melden


def test_live():
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        pytest.skip("geen dump van HA")
    with open(pad, encoding="utf-8") as fh:
        live = {e["entity_id"]: e["attributes"].get("friendly_name", "") for e in json.load(fh)}
    assert NIEUW | {PANEEL + "away", PANEEL + "night"} <= live.keys()
    namen = [live[e] for e in NIEUW]
    assert len(namen) == len(set(namen)) and not [n for n in namen if n.startswith("USL")], namen
