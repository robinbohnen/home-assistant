"""Offline test van het adres van de SLZB-MR3 (Zigbee + Thread), 13 december 2026.

Draaien:  python3 tests/test_slzb_adres.py
          of: python3 -m pytest tests/test_slzb_adres.py

De SLZB-MR3 is verhuisd naar het IoT-VLAN:

    192.168.2.207  ->  192.168.30.175

In deze repo staat het adres alleen in uitleg en in how-to-commando's (de
ZNP-ping, het SLZB-log). Wie bij een storing een commando met het oude adres
kopieert, krijgt "geen antwoord" en denkt dat de radio hangt. Deze test bewaakt:
1. het oude adres komt alleen nog voor op een regel die zegt dat het vroeger
   zo was ("toen", "daarvoor", "was");
2. de ZNP-ping en de herstelladder in Zigbee.yaml en de OTBR-uitleg en het
   SLZB-log in Thread.yaml noemen het nieuwe adres.

Het adres zelf staat buiten de repo ingesteld (SMLIGHT-integratie, OTBR-add-on,
Zigbee2MQTT op .203); zie de kop van packages/9 - Other/Zigbee.yaml.
"""
import os

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAPPEN = ["packages", "blueprints", "dashboards", "custom_templates", "custom_sentences", "docs"]

OUD = "192.168.2.207"
NIEUW = "192.168.30.175"
HISTORISCH = ("toen", "daarvoor", "was ")

ZIGBEE = os.path.join(CONFIG, "packages", "9 - Other", "Zigbee.yaml")
THREAD = os.path.join(CONFIG, "packages", "9 - Other", "Thread.yaml")


def bestanden():
    for map_ in MAPPEN:
        for wortel, _, namen in os.walk(os.path.join(CONFIG, map_)):
            for naam in namen:
                if naam.endswith((".yaml", ".yml", ".jinja", ".js", ".md")):
                    yield os.path.join(wortel, naam)
    yield os.path.join(CONFIG, "README.md")


def regels(pad):
    with open(pad, encoding="utf-8") as f:
        return f.read().splitlines()


def test_oud_adres_alleen_als_geschiedenis():
    fout = []
    for pad in bestanden():
        for nr, regel in enumerate(regels(pad), 1):
            if OUD in regel and not any(w in regel for w in HISTORISCH):
                fout.append(f"{os.path.relpath(pad, CONFIG)}:{nr}: {regel.strip()}")
    assert not fout, "oud SLZB-adres nog als huidig adres gebruikt:\n" + "\n".join(fout)


def test_znp_ping_gebruikt_nieuw_adres():
    ping = [r for r in regels(ZIGBEE) if "| nc " in r and "7638" in r]
    assert ping, "ZNP-ping niet gevonden in Zigbee.yaml"
    for r in ping:
        assert f"nc {NIEUW} 7638" in r, r


def test_herstelladder_en_kop_noemen_nieuw_adres():
    tekst = "\n".join(regels(ZIGBEE))
    assert f"SLZB-MR3 op {NIEUW}" in tekst
    assert f"Adres: {NIEUW}" in tekst


def test_thread_noemt_nieuw_adres():
    tekst = "\n".join(regels(THREAD))
    assert f"SLZB-MR3 op {NIEUW}" in tekst
    assert f"http://{NIEUW}/api2?action=5" in tekst
    assert OUD not in tekst


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for naam, f in tests:
        f()
        print(f"ok  {naam}")
    print(f"{len(tests)} tests geslaagd")
