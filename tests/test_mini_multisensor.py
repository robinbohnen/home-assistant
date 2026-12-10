"""Offline test van de multisensor in de slaapkamer van Mini (Emma), 10 december 2026.

Draaien:  .venv/bin/python -m pytest tests/test_mini_multisensor.py   (nodig: pyyaml, pytest)

Dezelfde ALPSTUGA als bij Maxi en in de grote slaapkamer, dezelfde dag als die
laatste aangesloten. Bewaakt wordt:
1. de automatisering van het schermpje is die van Maxi, met de entiteiten van
   deze kamer en Mini's bestaande slaaptijd-sensor;
2. klimaatregie, kamertegels, zolderairco en de dashboards lezen allemaal de
   multisensor; de oude TIMMERFLOTTE staat alleen nog als terugval in
   kamers.jinja en als terugvalregel op de klimaatkaart;
3. de weergave: luchtregel + popup op het overzicht, kaart + grafiekpopup op
   de klimaatpagina, zonder resten van Maxi of de grote slaapkamer;
4. tegen /tmp/states.json (als die er is): de gebruikte entiteiten bestaan.
"""
import json
import os
import re

import yaml

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = "sensor.slaapkamer_emma_slaapkamer_mini_multisensor_"
MULTI = P + "temperatuur"
OUD = "sensor.slaapkamer_emma_slaapkamer_mini_temperatuur_temperatuur"
SCHERM = "switch.slaapkamer_emma_slaapkamer_mini_multisensor_scherm"
SLAAPTIJD = "binary_sensor.slaapkamer_mini_slaaptijd"


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def laad(rel):
    with open(os.path.join(CONFIG, rel), encoding="utf-8") as f:
        return yaml.load(f, Loader=_Loader)


def tekst(rel):
    with open(os.path.join(CONFIG, rel), encoding="utf-8") as f:
        return f.read()


def test_scherm_automatisering_is_die_van_maxi():
    eigen = laad("packages/2 - Second Floor/Bedroom Mini/Multisensor.yaml")["bedroom_mini_multisensor_package"]["automation"][0]
    maxi = laad("packages/1 - First Floor/Bedroom Maxi/Multisensor.yaml")["bedroom_maxi_multisensor_package"]["automation"][0]
    vertaald = (json.dumps({k: maxi[k] for k in ("mode", "triggers", "conditions", "actions")})
                .replace("switch.slaapkamer_logan_slaapkamer_maxi_multisensor_display", SCHERM)
                .replace("binary_sensor.slaapkamer_maxi_slaaptijd", SLAAPTIJD)
                .replace("Hij slaapt - scherm uit", "Zij slaapt - scherm uit"))
    assert json.loads(vertaald) == {k: eigen[k] for k in ("mode", "triggers", "conditions", "actions")}
    assert eigen["id"] == "bedroom_mini_multisensor_display"


def test_slaaptijd_sensor_bestaat_al_in_de_luchtreiniger_package():
    sensoren = laad("packages/2 - Second Floor/Bedroom Mini/Aircleaner.yaml")["bedroom_mini_aircleaner_package"]["template"][0]["binary_sensor"]
    assert any(s["unique_id"] == "slaapkamer_mini_slaaptijd" for s in sensoren)


def test_overal_dezelfde_thermometer():
    zone = re.search(r"'slaapkamer_emma': \{(.*?)\}", tekst("custom_templates/klimaat.jinja"), re.S).group(1)
    assert f"'temp': '{MULTI}'" in zone
    kamer = re.search(r"\{'slug': 'slaapkamer_emma',(.*?)\}", tekst("custom_templates/kamers.jinja"), re.S).group(1)
    assert f"'klimaat': '{MULTI}'" in kamer and OUD in kamer.split("'extra'")[1]
    ac = laad("packages/2 - Second Floor/Attic/AC.yaml")["attic_ac_package"]["sensor"][0]["entity_ids"]
    assert MULTI in ac and OUD not in ac


def test_oude_thermometer_alleen_nog_als_terugval():
    for rel in ("dashboards/home/overzicht.yaml", "dashboards/home/overzicht/kolom_links.yaml",
                "dashboards/home/dashboard.yaml", "dashboards/home/klimaat.yaml"):
        rest = [l for l in tekst(rel).splitlines() if OUD in l]
        if rel.endswith("klimaat.yaml"):
            assert len(rest) == 1 and "Terugval-thermometer" in rest[0], rest
        else:
            assert not rest, (rel, rest)


def test_overzicht():
    o = tekst("dashboards/home/overzicht.yaml")
    rechts = tekst("dashboards/home/overzicht/kolom_rechts.yaml")
    assert 'navigation_path: "#ov-lucht-mini"' in rechts and P + "luchtkwaliteit" in rechts
    popup = o[o.index('hash: "#ov-lucht-mini"'):]
    popup = popup[:popup.index("# --------- Lucht garage")]
    assert SCHERM in popup and SLAAPTIJD in popup and P + "kooldioxide" in popup
    for vreemd in ("logan", "maxi_", "slaapkamer_slaapkamer", "binary_sensor.slaapkamer_slaaptijd"):
        assert vreemd not in popup.lower(), vreemd


def test_maxi_en_mini_naast_elkaar_zoals_garage_en_meterkast():
    """Robin, 10-12-2026: Maxi en Mini delen één regel; slaapkamer klein, zoals de rest."""
    rechts = laad("dashboards/home/overzicht/kolom_rechts.yaml")
    tweetallen, losse = [], []

    def zoek(n):
        if isinstance(n, dict):
            if n.get("type") == "horizontal-stack" and any((c.get("variables") or {}).get("kort") for c in n.get("cards", [])):
                tweetallen.append(n)
                return
            if n.get("template") == "ov_lucht":
                losse.append(n["variables"]["naam"])
            for v in n.values():
                zoek(v)
        elif isinstance(n, list):
            for v in n:
                zoek(v)

    zoek(rechts)
    namen = [[c["variables"]["naam"] for c in s["cards"]] for s in tweetallen]
    assert ["Lucht Maxi", "Lucht Mini"] in namen and ["Lucht garage", "Lucht meterkast"] in namen
    assert tweetallen[0]["card_mod"] == tweetallen[1]["card_mod"], "zelfde opmaak als garage/meterkast"
    for s in tweetallen:
        assert all(c["variables"].get("kort") is True for c in s["cards"])
    assert losse == ["Lucht woonkamer", "Lucht slaapkamer"], losse


def test_klimaatpagina():
    k = tekst("dashboards/home/klimaat.yaml")
    assert "kaart: mini" in k and "KAMERLUCHT · MINI" in k
    assert 'hash: "#klimaat-mini"' in k and 'navigation_path: "#klimaat-mini"' in k
    kaart = k[k.index("# ------------------------------------------- KAMERLUCHT MINI"):]
    kaart = kaart[:kaart.index("# ============================ KOLOM 2")]
    assert "slaapkamer_slaapkamer" not in kaart and "logan" not in kaart
    assert f"entity: {SCHERM}" in kaart


def test_live_entiteiten_bestaan():
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        return
    with open(pad, encoding="utf-8") as f:
        live = {s["entity_id"] for s in json.load(f)}
    if MULTI not in live:
        return  # een oudere states.json van voor de multisensor
    nodig = [MULTI, OUD, SCHERM, SLAAPTIJD] + [P + m for m in ("kooldioxide", "luchtvochtigheid", "pm2_5", "luchtkwaliteit")]
    assert not [e for e in nodig if e not in live]


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-v"]))
