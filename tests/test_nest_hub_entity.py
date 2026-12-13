"""Offline test van de nieuwe entity-id van de Nest Hub in de woonkamer (13 december 2026).

Draaien:  python3 tests/test_nest_hub_entity.py      (nodig: pyyaml)
          of: python3 -m pytest tests/test_nest_hub_entity.py

De Cast-entiteit van de Nest Hub heet sinds 13-12-2026

    media_player.woonkamer  ->  media_player.woonkamer_woonkamer_google_nest_hub

Een automatisering op een entity-id die niet meer bestaat, gaat stil kapot:
geen fout, geen trigger. De Hub zou dan het mini-dashboard niet meer tonen.
Deze test bewaakt:
1. geen enkel bestand in packages/, blueprints/, dashboards/ en custom_* noemt
   de oude id nog (`media_player.woonkamer_sonos` e.d. zijn andere apparaten en
   tellen niet mee);
2. de cast-automatisering triggert op de nieuwe id en stuurt die aan via de
   variabele `hub`;
3. Cast.yaml is nog geldige YAML;
4. (live, als /tmp/states.json er is) de nieuwe id bestaat echt en de oude niet.
"""
import os
import re

import yaml

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAPPEN = ["packages", "blueprints", "dashboards", "custom_templates", "custom_sentences"]

OUD = "media_player.woonkamer"
NIEUW = "media_player.woonkamer_woonkamer_google_nest_hub"
OUD_RE = re.compile(re.escape(OUD) + r"(?![A-Za-z0-9_])")
CAST = os.path.join(CONFIG, "packages", "0 - Ground Floor", "Livingroom", "Cast.yaml")


class HALoader(yaml.SafeLoader):
    """SafeLoader die HA-tags als !include, !input en !secret negeert."""


HALoader.add_multi_constructor("!", lambda loader, suffix, node: None)


def bestanden():
    for map_ in MAPPEN:
        for wortel, _, namen in os.walk(os.path.join(CONFIG, map_)):
            for naam in namen:
                if naam.endswith((".yaml", ".yml", ".jinja", ".js")):
                    yield os.path.join(wortel, naam)


def cast_automatisering():
    with open(CAST, encoding="utf-8") as f:
        doc = yaml.load(f, Loader=HALoader)
    autos = [a for a in doc["livingroom_cast_package"]["automation"]
             if a.get("id") == "livingroom_always_cast_nest_hub"]
    assert len(autos) == 1
    return autos[0]


def test_oude_id_nergens_meer():
    fout = []
    for pad in bestanden():
        with open(pad, encoding="utf-8") as f:
            for nr, regel in enumerate(f, 1):
                # Uitleg in commentaar mag de oude naam noemen; echte verwijzingen niet.
                if not regel.lstrip().startswith("#") and OUD_RE.search(regel):
                    fout.append(f"{os.path.relpath(pad, CONFIG)}:{nr}: {regel.strip()}")
    assert not fout, "oude Nest Hub-id nog in gebruik:\n" + "\n".join(fout)


def test_cast_automatisering_gebruikt_nieuwe_id():
    auto = cast_automatisering()
    hub_triggers = [t for t in auto["triggers"] if str(t.get("entity_id", "")).startswith("media_player.")]
    assert {t["id"] for t in hub_triggers} == {"idle", "off", "paused"}
    for t in hub_triggers:
        assert t["entity_id"] == NIEUW, t
    variabelen = auto["actions"][0]["variables"]
    assert variabelen["hub"] == NIEUW
    # Alle andere verwijzingen lopen via `hub`, zodat een volgende hernoeming
    # maar op één plek hoeft.
    assert "hub" in variabelen["stond_uit"] and "media_player." not in variabelen["stond_uit"]


def test_cast_nog_geldige_yaml():
    cast_automatisering()


def test_live_id_bestaat():
    import json
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        return
    with open(pad, encoding="utf-8") as f:
        live = {e["entity_id"]: e for e in json.load(f)}
    assert NIEUW in live, f"{NIEUW} bestaat niet in Home Assistant"
    assert OUD not in live, f"{OUD} bestaat nog: welke van de twee is de Hub?"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for naam, f in tests:
        f()
        print(f"ok  {naam}")
    print(f"{len(tests)} tests geslaagd")
