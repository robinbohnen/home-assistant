"""Offline test van de kostenpil in de kopbalk van het Overzicht
(dashboards/home/overzicht/header.yaml, toegevoegd 20-12-2026).

Draaien:  python3 tests/test_kostenpil.py      (nodig: PyYAML en node)

Haalt de button-card-JS letterlijk uit de YAML en draait die in node met
nagebootste `states`, zoals test_stroomprijs_regel.py.

Bewaakt: bedrag met komma en twee decimalen, groen bij een dag die geld
oplevert, "—" (en nooit "€ 0,00" of "NaN") als de sensor geen getal heeft,
en dat de pil altijd zichtbaar is en op zijn eigen sensor hertekent.
"""
import json
import os
import subprocess
import tempfile

import yaml

# Lokale werkmap voor node: vanaf de SMB-share duurt het opstarten 8-15 s (zie sv_render.py).
NODE_CWD = tempfile.gettempdir()

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KOP = os.path.join(CONFIG, "dashboards", "home", "overzicht", "header.yaml")
SENSOR = "sensor.total_costs_today_calculated"


def _vind_pil(knoop):
    if isinstance(knoop, dict):
        if knoop.get("template") == "ov_pill" and knoop.get("entity") == SENSOR:
            return knoop
        knoop = list(knoop.values())
    if isinstance(knoop, list):
        for k in knoop:
            gevonden = _vind_pil(k)
            if gevonden:
                return gevonden
    return None


with open(KOP, encoding="utf-8") as f:
    PIL = _vind_pil(yaml.safe_load(f))
assert PIL, "kostenpil niet gevonden in header.yaml"
CODE = PIL["custom_fields"]["c"].strip()
assert CODE.startswith("[[[") and CODE.endswith("]]]"), "pil is geen button-card-JS meer"
JS = CODE[3:-3]


def render(state):
    states = {} if state is None else {SENSOR: {"state": state, "attributes": {}}}
    prog = (
        "const states = " + json.dumps(states) + ";\n"
        "process.stdout.write((function(){" + JS + "})());"
    )
    return subprocess.run(["node", "-e", prog], cwd=NODE_CWD, capture_output=True, text=True, check=True).stdout


def test_bedrag():
    html = render("13.52")
    assert "vandaag · € 13,52" in html
    assert "--ov-ok" not in html


def test_twee_decimalen():
    assert "€ 4,10" in render("4.1")


def test_opbrengst_is_groen():
    html = render("-2.5")
    assert "€ -2,50" in html
    assert "--ov-ok" in html


def test_geen_getal():
    for state in ("unknown", "unavailable", "", None):
        html = render(state)
        assert "vandaag · —" in html, state
        assert "€ 0,00" not in html and "NaN" not in html, state


def test_altijd_zichtbaar_en_tik_naar_energie():
    assert "visibility" not in PIL
    assert PIL["tap_action"] == {"action": "navigate", "navigation_path": "#ov-energie"}


if __name__ == "__main__":
    for naam, f in list(globals().items()):
        if naam.startswith("test_"):
            f()
            print("ok", naam)
