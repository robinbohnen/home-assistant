"""Offline test van `sensor.veelgebruikers` (packages/9 - Other/Veelgebruikers.yaml), 9 december 2026.

Draaien:  .venv/bin/python -m pytest tests/test_veelgebruikers.py      (nodig: jinja2, pyyaml, pytest)

Rendert de echte `gemeten`-variabele en de sensor-templates uit de package
met een nagebootste `states()`. Bewaakt wordt:
1. de groepmeters van de Shelly Pro 4PM staan erin, de serverkast in plaats
   van de serverrack-stekker (die gaat eruit, anders telt het rack dubbel);
2. negatieve ruis van een groepmeter (-1,3 W) telt als 0 W en blijft meldend,
   `unavailable`/`unknown` vallen er wel uit;
3. sorteren, top zes en de tellers kloppen;
4. de groepmeters en de VR940 hebben elk een eigen naam (geen dubbele namen).
"""
import json
import math
import os

import yaml
from jinja2 import Environment

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAD = f"{CONFIG}/packages/9 - Other/Veelgebruikers.yaml"

GROEPEN = {
    "sensor.garage_serverkast_vermogen",
    "sensor.garage_warmtepomp_vermogen",
    "sensor.garage_reserve_1_vermogen",
    "sensor.garage_reserve_2_vermogen",
}


def is_number(v):
    # Zoals HA: float() moet lukken en nan/inf tellen niet.
    try:
        f = float(v)
    except (TypeError, ValueError):
        return False
    return not (math.isnan(f) or math.isinf(f))


def f_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def laad():
    with open(PAD) as fh:
        blok = yaml.safe_load(fh)["veelgebruikers_package"]["template"][0]
    acties = blok["action"]
    return acties[0]["variables"]["stekkers"], acties[1]["variables"]["gemeten"], blok["sensor"][0]


def render(states):
    stekkers, gemeten_tpl, sensor = laad()
    env = Environment()
    env.filters["float"] = f_float
    env.filters["to_json"] = json.dumps
    env.filters["from_json"] = json.loads
    env.globals["is_number"] = is_number
    env.globals["states"] = lambda e: states.get(e, "unknown")
    gemeten = json.loads(env.from_string(gemeten_tpl).render(stekkers=stekkers).replace("'", '"'))
    ctx = {"gemeten": gemeten, "stekkers": stekkers}
    state = env.from_string(sensor["state"]).render(**ctx)
    attrs = {k: env.from_string(v).render(**ctx) for k, v in sensor["attributes"].items()}
    return gemeten, int(state), attrs


def test_groepmeters_erin_serverrack_stekker_eruit():
    stekkers, _, _ = laad()
    assert GROEPEN <= set(stekkers)
    assert stekkers["sensor.garage_serverkast_vermogen"] == "Serverkast"
    assert "sensor.garage_garage_stopcontact_serverrack_vermogen" not in stekkers
    # De ventilatoren zijn een eigen stekker en blijven.
    assert "sensor.garage_garage_stopcontact_serverrack_ventilatoren_vermogen" in stekkers


def test_namen_uniek():
    stekkers, _, _ = laad()
    namen = list(stekkers.values())
    assert len(namen) == len(set(namen)), [n for n in namen if namen.count(n) > 1]
    # De VR940 en de groep warmtepomp zijn (nog) niet hetzelfde apparaat.
    assert stekkers["sensor.vaillant_vr940_power"] != stekkers["sensor.garage_warmtepomp_vermogen"]


def test_namen_kort_genoeg_voor_de_popup():
    stekkers, _, _ = laad()
    assert all(len(n) <= 24 for n in stekkers.values())


def test_negatieve_ruis_wordt_nul_en_blijft_meldend():
    gemeten, state, attrs = render({
        "sensor.garage_serverkast_vermogen": "114.6",
        "sensor.garage_reserve_1_vermogen": "-1.3",
        "sensor.garage_reserve_2_vermogen": "0.0",
        "sensor.garage_warmtepomp_vermogen": "unavailable",
    })
    per_id = {g["id"]: g["watt"] for g in gemeten}
    assert per_id["sensor.garage_reserve_1_vermogen"] == 0
    assert per_id["sensor.garage_reserve_2_vermogen"] == 0
    assert "sensor.garage_warmtepomp_vermogen" not in per_id
    assert state == 115
    assert attrs["meldend"] == "3"
    assert attrs["actief"] == "1"


def test_niet_numeriek_valt_eruit():
    gemeten, state, attrs = render({
        "sensor.garage_serverkast_vermogen": "unknown",
        "sensor.garage_reserve_1_vermogen": "nan",
        "sensor.garage_reserve_2_vermogen": "",
    })
    assert gemeten == []
    assert state == 0
    assert attrs["meldend"] == "0"


def test_sortering_top_zes_en_tellers():
    stekkers, _, _ = laad()
    waarden = {e: str(i * 10) for i, e in enumerate(stekkers)}
    gemeten, state, attrs = render(waarden)
    watts = [g["watt"] for g in gemeten]
    assert watts == sorted(watts, reverse=True)
    assert state == sum(i * 10 for i in range(len(stekkers)))
    top = attrs["top"]
    assert top.count("'naam'") == 6
    assert attrs["stekkers"] == str(len(stekkers))
    assert attrs["meldend"] == str(len(stekkers))
    assert attrs["actief"] == str(len(stekkers) - 1)  # de eerste staat op 0 W


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-v"]))
