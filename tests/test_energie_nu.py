"""Offline test van de ENERGIE · NU-kaart (dashboards/home/overzicht/kolom_midden.yaml).

Draaien:  python3 tests/test_energie_nu.py      (nodig: PyYAML en node)

Haalt de button-card-JS (`custom_fields.flow`) letterlijk uit de YAML en draait
die in node met nagebootste `states`, net zoals button-card dat in de browser
doet. Zo testen we de echte code en geen kopie ervan.

Bewaakt vooral de MarkeDroid-stand achteraan de accuregel (26-10-2026):
korte woorden per stand, accentkleur bij ingrijpen, rood bij "stil", en
weglaten als er geen regie-veld is.
"""
import json
import os
import subprocess
import tempfile

import yaml

# Lokale werkmap voor node: vanaf de SMB-share duurt het opstarten 8-15 s (zie sv_render.py).
NODE_CWD = tempfile.gettempdir()

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KAART = os.path.join(CONFIG, "dashboards", "home", "overzicht", "kolom_midden.yaml")


def _vind_flow(knoop):
    """Zoek de button-card met entity sensor.huis_verbruik en een flow-veld."""
    if isinstance(knoop, dict):
        if knoop.get("entity") == "sensor.huis_verbruik" and "flow" in (knoop.get("custom_fields") or {}):
            return knoop["custom_fields"]["flow"]
        knoop = list(knoop.values())
    if isinstance(knoop, list):
        for k in knoop:
            gevonden = _vind_flow(k)
            if gevonden:
                return gevonden
    return None


with open(KAART, encoding="utf-8") as f:
    FLOW = _vind_flow(yaml.safe_load(f)).strip()
assert FLOW.startswith("[[[") and FLOW.endswith("]]]"), "flow is geen button-card-JS meer"
JS = FLOW[3:-3]


def st(state, **attrs):
    return {"state": str(state), "attributes": attrs}


BASIS = {
    "sensor.huis_verbruik": st(2.564, unit_of_measurement="kW"),
    "sensor.zon_vermogen_nu": st(1220, unit_of_measurement="W"),
    "sensor.live_energieverbruik_totaal": st(0.803),
    "sensor.accu_vermogen": st(1047),
    "sensor.accu_lading": st(68),
    "sensor.accu_status": st("ontladen"),
    "sensor.accu_capaciteit": st(51.2, afslag_procent=10),
    "binary_sensor.markedroid_verbinding": st("on"),
    "sensor.markedroid_exportbegrenzer": st("uit"),
}


def render(**extra):
    states = dict(BASIS)
    for k, v in extra.items():
        states[k.replace("__", ".", 1)] = v
    prog = (
        "const states = " + json.dumps(states) + ";\n"
        "const entity = states['sensor.huis_verbruik'];\n"
        "const hass = {states};\n"
        "process.stdout.write((function(){" + JS + "})());"
    )
    uit = subprocess.run(["node", "-e", prog], cwd=NODE_CWD, capture_output=True, text=True, check=True)
    return uit.stdout


def regie(state, **attrs):
    attrs.setdefault("flex_w", None)
    return st(state, **attrs)


def test_eigen_verbruik_in_inkt():
    html = render(sensor__markedroid_regie=regie("eigen_verbruik"))
    assert "MarkeDroid" in html
    assert "eigen verbruik</span>" in html
    assert "var(--primary-text-color)\">eigen verbruik" in html


def test_ingrijpen_in_accentkleur():
    html = render(sensor__markedroid_regie=regie("geforceerd_laden"))
    assert "var(--ov-accent)\">laadt van net" in html


def test_flex_met_vermogen():
    html = render(sensor__markedroid_regie=regie("flex", flex_w=3000))
    assert "flex-opdracht 3000 W" in html


def test_flex_zonder_vermogen():
    html = render(sensor__markedroid_regie=regie("flex"))
    assert "flex-opdracht</span>" in html


def test_exportbegrenzer_dicht():
    html = render(sensor__markedroid_regie=regie("eigen_verbruik"),
                  sensor__markedroid_exportbegrenzer=st("actief"))
    assert "eigen verbruik · teruglevering dicht" in html


def test_niet_geleverd_weggelaten():
    html = render(sensor__markedroid_regie=regie("niet_geleverd"))
    assert "MarkeDroid" not in html


def test_verlopen_weggelaten():
    html = render(sensor__markedroid_regie=regie("unavailable"))
    assert "MarkeDroid" not in html


def test_stil_in_rood():
    html = render(sensor__markedroid_regie=regie("unavailable"),
                  binary_sensor__markedroid_verbinding=st("off"))
    assert "var(--ov-bad)\">stil" in html


def test_zonder_markedroid_sensoren_geen_fout():
    states_zonder = {k: v for k, v in BASIS.items() if "markedroid" not in k}
    BASIS_OUD = dict(BASIS)
    BASIS.clear()
    BASIS.update(states_zonder)
    try:
        html = render()
    finally:
        BASIS.clear()
        BASIS.update(BASIS_OUD)
    assert "MarkeDroid" not in html
    assert "ontlaadt" in html  # de rest van de kaart blijft werken


def test_zon_per_string():
    # Sinds 4-11-2026 weer per string (Solarman): elk gedeeld door zijn eigen
    # piekvermogen. 2703 / 5406 = 50%, 4054 / 4054 = 100% -> geel.
    html = render(sensor__zon_vermogen_nu=st(6757, unit_of_measurement="W"),
                  sensor__zon_vermogen_zw=st(2703, piekvermogen=5406),
                  sensor__zon_vermogen_o=st(4054, piekvermogen=4054))
    assert "· ZW 50%" in html
    assert "var(--ov-clip)\">· O 100%" in html


def test_zon_zonder_strings_geen_percentages():
    html = render()
    assert "ZW" not in html and "· O " not in html
    assert "1220" in html


def test_accu_dagtellers_in_kwh():
    # De utility_meters staan sinds 4-11-2026 in kWh, niet meer in Wh.
    html = render(sensor__accu_vandaag_geladen=st(3.5),
                  sensor__accu_vandaag_ontladen=st(8.1))
    assert "+3,5 / −8,1 kWh" in html


def test_momentopname_uit_een_sensor():
    # 4-11-2026: zon, net, accu en huis uit de attributen van huis_verbruik,
    # niet uit de losse sensoren (die lopen niet gelijk). De losse sensoren
    # staan hier bewust op andere getallen: die mogen niet doorkomen.
    html = render(sensor__huis_verbruik=st(1.467, unit_of_measurement="kW", bron="deye",
                                           net_w=814, zon_w=653, accu_w=0, huis_w=1467),
                  sensor__accu_vermogen=st(0), sensor__accu_status=st("rust"))
    assert "653" in html and "814" in html and "1467" in html
    assert "1220" not in html  # zon_vermogen_nu uit BASIS
    assert "803" not in html   # P1 uit BASIS


def test_zonder_attributen_de_losse_sensoren():
    html = render()
    assert "1220" in html and "803" in html


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for naam, f in tests:
        f()
        print("ok ", naam)
    print(f"{len(tests)} tests geslaagd")
