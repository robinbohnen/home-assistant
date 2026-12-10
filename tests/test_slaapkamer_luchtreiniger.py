"""Offline test van de luchtreiniger en multisensor in de grote slaapkamer, 10 december 2026.

Draaien:  .venv/bin/python -m pytest tests/test_slaapkamer_luchtreiniger.py   (nodig: jinja2, pyyaml, pytest)

Robin vroeg "hetzelfde als de luchtreiniger van Maxi/Mini, en de weergave
ook zo". Deze test bewaakt dat het ook hetzelfde blijft:

1. De luchtreiniger gebruikt dezelfde blueprint, met de eigen bedtijd van deze
   kamer, alleen `klimaat_wakker` als wakker-vlag en zonder melding (besluit
   Robin, 10-12-2026).
2. De automatisering van het schermpje is die van Maxi, alleen met de
   entiteiten van deze kamer. Wijzigt Maxi, dan faalt dit tot ze weer gelijk
   lopen.
3. De slaaptijd-sensor: eigen bedtijd, weekendhelper op vrijdag en zaterdag,
   's ochtends tot het huis wakker is, en een helper op 00:00 (nog niet
   ingesteld) valt terug op 22:30.
4. Klimaatregie, kamertegels, zolderairco en de dashboards lezen allemaal de
   multisensor; de oude TIMMERFLOTTE staat alleen nog als terugval in
   kamers.jinja.
5. De weergave: luchtregel + popup op het overzicht, tegel in de
   schakelaarpopup, teller in de rechterkolom, veelgebruikers.
6. Tegen /tmp/states.json (als die er is): elke bestaande entiteit die hier
   gebruikt wordt bestaat ook echt.
"""
import datetime as dt
import json
import os
import re

import yaml
from jinja2 import Environment

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BED = f"{CONFIG}/packages/1 - First Floor/Bedroom"
MAXI = f"{CONFIG}/packages/1 - First Floor/Bedroom Maxi"

MULTI = "sensor.slaapkamer_slaapkamer_multisensor_temperatuur"
OUD = "sensor.slaapkamer_slaapkamer_temperatuur_temperatuur"
REINIGER = "switch.slaapkamer_slaapkamer_stopcontact_luchtreiniger"
SCHERM = "switch.slaapkamer_slaapkamer_multisensor_scherm"
SLAAPTIJD = "binary_sensor.slaapkamer_slaaptijd"


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def laad(pad):
    with open(pad, encoding="utf-8") as f:
        return yaml.load(f, Loader=_Loader)


def tekst(rel):
    with open(os.path.join(CONFIG, rel), encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------------------ 1. luchtreiniger
def test_luchtreiniger_zelfde_blueprint_eigen_bedtijd():
    a = laad(f"{BED}/Aircleaner.yaml")["bedroom_aircleaner_package"]["automation"][0]
    maxi = laad(f"{MAXI}/Aircleaner.yaml")["bedroom_maxi_aircleaner_package"]["automation"][0]
    assert a["use_blueprint"]["path"] == maxi["use_blueprint"]["path"] == "robin/luchtreiniger_kamer.yaml"
    i = a["use_blueprint"]["input"]
    assert i["reiniger"] == REINIGER
    assert i["lampen"] == ["light.slaapkamer_lampen"]
    assert i["avondrust"] == "input_datetime.bedtime_slaapkamer_1h_off"
    assert i["slaaptijd"] == SLAAPTIJD
    assert i["wakker_vlaggen"] == ["input_boolean.klimaat_wakker"]
    assert "melding" not in i, "geen melding voor de eigen slaapkamer (besluit Robin)"
    assert a["id"] == "bedroom_aircleaner"


def test_helpers_bestaan_en_zonder_initial():
    h = laad(f"{BED}/Bedtime.yaml")["bedtime_slaapkamer_package"]["input_datetime"]
    assert set(h) == {"bedtime_slaapkamer", "bedtime_slaapkamer_weekend", "bedtime_slaapkamer_1h_off"}
    for naam, d in h.items():
        assert d["has_time"] is True and "initial" not in d, f"{naam}: initial zet je eigen tijd bij elke herstart terug"


# ------------------------------------------------------- 2. schermpje = Maxi
def test_scherm_automatisering_is_die_van_maxi():
    eigen = laad(f"{BED}/Multisensor.yaml")["bedroom_multisensor_package"]["automation"][0]
    maxi = laad(f"{MAXI}/Multisensor.yaml")["bedroom_maxi_multisensor_package"]["automation"][0]
    vertaald = json.dumps({k: maxi[k] for k in ("mode", "triggers", "conditions", "actions")})
    vertaald = (vertaald
                .replace("switch.slaapkamer_logan_slaapkamer_maxi_multisensor_display", SCHERM)
                .replace("binary_sensor.slaapkamer_maxi_slaaptijd", SLAAPTIJD)
                .replace("Hij slaapt - scherm uit", "Er wordt geslapen - scherm uit"))
    assert json.loads(vertaald) == {k: eigen[k] for k in ("mode", "triggers", "conditions", "actions")}


# ------------------------------------------------------ 3. slaaptijd-sensor
def _sensor():
    return laad(f"{BED}/Bedtime.yaml")["bedtime_slaapkamer_package"]["template"][0]["binary_sensor"][0]


def render(nu, helpers, wakker="on"):
    states = {"input_boolean.klimaat_wakker": wakker, **helpers}
    env = Environment()
    env.globals.update(
        now=lambda: nu,
        states=lambda e: states.get(e, "unknown"),
        is_state=lambda e, v: states.get(e) == v,
        today_at=lambda t: dt.datetime.combine(nu.date(), dt.time.fromisoformat(t)),
    )
    s = _sensor()
    return (env.from_string(s["state"]).render().strip(),
            env.from_string(s["attributes"]["bedtijd_vandaag"]).render().strip())


HELPERS = {"input_datetime.bedtime_slaapkamer": "22:30:00",
           "input_datetime.bedtime_slaapkamer_weekend": "23:30:00"}
DI = dt.date(2026, 12, 8)   # dinsdag
VR = dt.date(2026, 12, 11)  # vrijdag


def test_slaaptijd_doordeweeks():
    assert render(dt.datetime.combine(DI, dt.time(22, 29)), HELPERS) == ("False", "22:30:00")
    assert render(dt.datetime.combine(DI, dt.time(22, 30)), HELPERS)[0] == "True"


def test_slaaptijd_weekend():
    assert render(dt.datetime.combine(VR, dt.time(23, 0)), HELPERS) == ("False", "23:30:00")
    assert render(dt.datetime.combine(VR, dt.time(23, 30)), HELPERS)[0] == "True"


def test_slaaptijd_ochtend_tot_het_huis_wakker_is():
    ochtend = dt.datetime.combine(DI, dt.time(7, 0))
    assert render(ochtend, HELPERS, wakker="off")[0] == "True"
    assert render(ochtend, HELPERS, wakker="on")[0] == "False"
    # Noodrem: na 12:00 is het huis niet ineens weer in slaap.
    assert render(dt.datetime.combine(DI, dt.time(13, 0)), HELPERS, wakker="off")[0] == "False"


def test_slaaptijd_helper_nog_niet_ingesteld():
    for leeg in ({}, {"input_datetime.bedtime_slaapkamer": "00:00:00"},
                 {"input_datetime.bedtime_slaapkamer": "unavailable"}):
        assert render(dt.datetime.combine(DI, dt.time(15, 0)), leeg) == ("False", "22:30:00"), leeg
        assert render(dt.datetime.combine(DI, dt.time(22, 45)), leeg)[0] == "True", leeg


# ------------------------------------------- 4. overal dezelfde thermometer
def test_klimaatregie_kamers_en_airco_lezen_de_multisensor():
    k = tekst("custom_templates/klimaat.jinja")
    zone = re.search(r"'slaapkamer': \{(.*?)\}", k, re.S).group(1)
    assert f"'temp': '{MULTI}'" in zone
    kamers = tekst("custom_templates/kamers.jinja")
    kamer = re.search(r"\{'slug': 'slaapkamer',(.*?)\}", kamers, re.S).group(1)
    assert f"'klimaat': '{MULTI}'" in kamer
    assert OUD in kamer.split("'extra'")[1], "de oude thermometer hoort als terugval in `extra`"
    ac = laad(f"{CONFIG}/packages/2 - Second Floor/Attic/AC.yaml")["attic_ac_package"]["sensor"][0]["entity_ids"]
    assert MULTI in ac and OUD not in ac, "één stem per kamer in het gemiddelde"


def test_oude_thermometer_alleen_nog_als_terugval():
    for rel in ("dashboards/home/overzicht.yaml", "dashboards/home/overzicht/kolom_links.yaml",
                "dashboards/home/dashboard.yaml", "dashboards/home/klimaat.yaml"):
        t = tekst(rel)
        rest = [l for l in t.splitlines() if OUD in l]
        if rel.endswith("klimaat.yaml"):
            assert len(rest) == 1 and "Terugval-thermometer" in rest[0], rest
        else:
            assert not rest, (rel, rest)


# ---------------------------------------------------------- 5. de weergave
def test_overzicht():
    o = tekst("dashboards/home/overzicht.yaml")
    rechts = tekst("dashboards/home/overzicht/kolom_rechts.yaml")
    assert 'hash: "#ov-lucht-slaapkamer"' in o
    assert 'navigation_path: "#ov-lucht-slaapkamer"' in rechts
    assert "sensor.slaapkamer_slaapkamer_multisensor_luchtkwaliteit" in rechts
    assert f"'{REINIGER}'" in rechts, "teller van de schakelaars"
    assert f"entity: {REINIGER}" in o and "primary: Luchtreiniger slaapkamer" in o
    popup = o[o.index('hash: "#ov-lucht-slaapkamer"'):]
    popup = popup[:popup.index("# --------- Lucht garage")]
    assert SCHERM in popup and SLAAPTIJD in popup
    assert "maxi" not in popup.lower() and "logan" not in popup.lower()


def test_klimaatpagina():
    k = tekst("dashboards/home/klimaat.yaml")
    assert "kaart: slaapkamer" in k
    assert 'hash: "#klimaat-slaapkamer"' in k and 'navigation_path: "#klimaat-slaapkamer"' in k
    assert f"entity: {SCHERM}" in k


def test_veelgebruikers():
    blokken = laad(f"{CONFIG}/packages/9 - Other/Veelgebruikers.yaml")["veelgebruikers_package"]["template"]
    stekkers = next(b for b in blokken if "trigger" in b)["action"][0]["variables"]["stekkers"]
    assert stekkers["sensor.slaapkamer_slaapkamer_stopcontact_luchtreiniger_vermogen"] == "Luchtreiniger slaapkamer"


# ------------------------------------------------------------- 6. live
def test_live_entiteiten_bestaan():
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        return
    with open(pad, encoding="utf-8") as f:
        live = {s["entity_id"] for s in json.load(f)}
    if "sensor.slaapkamer_slaapkamer_multisensor_temperatuur" not in live:
        return  # een oudere states.json van voor de multisensor
    nodig = [MULTI, OUD, REINIGER, SCHERM, "light.slaapkamer_lampen", "input_boolean.klimaat_wakker",
             "sensor.slaapkamer_slaapkamer_multisensor_kooldioxide",
             "sensor.slaapkamer_slaapkamer_multisensor_luchtvochtigheid",
             "sensor.slaapkamer_slaapkamer_multisensor_pm2_5",
             "sensor.slaapkamer_slaapkamer_multisensor_luchtkwaliteit",
             "sensor.slaapkamer_slaapkamer_stopcontact_luchtreiniger_vermogen"]
    ontbreekt = [e for e in nodig if e not in live]
    assert not ontbreekt, ontbreekt


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-v"]))
