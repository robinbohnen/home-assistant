"""Offline test van `sensor.veelgebruikers` (packages/9 - Other/Veelgebruikers.yaml), 9 december 2026.

Draaien:  .venv/bin/python -m pytest tests/test_veelgebruikers.py      (nodig: jinja2, pyyaml, pytest)

Rendert de echte `gemeten`-variabele en de sensor-templates uit de package
met een nagebootste `states()`. Bewaakt wordt:
1. alleen groepmeters met één apparaat staan erin (serverkast, warmtepomp-
   buitenunit, airco zolder), steeds in plaats van de stekker of de VR940 van
   datzelfde apparaat, anders telt het dubbel; groepen met meer apparaten
   (reserve, beneden, ...) staan er niet in;
2. negatieve ruis van een groepmeter (-1,3 W) telt als 0 W en blijft meldend,
   `unavailable`/`unknown` vallen er wel uit;
3. sorteren, top zes en de tellers kloppen;
4. elke regel heeft een eigen naam (geen dubbele namen);
5. "Warmtepomp binnen" = VR940 min buitenunit, nooit onder 0, en weg (niet 0)
   als de VR940 stil is; zo telt de compressor niet dubbel en blijft het
   element (3-fase, geen groepmeter) toch zichtbaar.
"""
import json
import math
import os

import yaml
from jinja2 import Environment

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAD = f"{CONFIG}/packages/9 - Other/Veelgebruikers.yaml"

# Groepmeter -> wat hij vervangt (mag dan niet meer in de lijst staan).
EEN_APPARAAT = {
    "sensor.garage_serverkast_vermogen": "sensor.garage_garage_stopcontact_serverrack_vermogen",
    "sensor.garage_warmtepomp_vermogen": "sensor.vaillant_vr940_power",
    "sensor.meterkast_airco_zolder_vermogen": "sensor.overloop_zolder_overloop_zolder_stopcontact_airco_vermogen",
    # 4PM 4 (21 december 2026): de oven had nooit een eigen stekker.
    "sensor.meterkast_oven_vermogen": None,
    # 2 januari 2027: de stekkers zijn weg, de groepmeters meten deze twee.
    "sensor.garage_reserve_1_vermogen": "sensor.garage_garage_stopcontact_droger_en_verlengsnoer_vermogen",
    "sensor.garage_reserve_2_vermogen": "sensor.garage_garage_stopcontact_wasmachine_vermogen",
}
# Powercalc-schattingen per soort (docs/powercalc.md), zonder wat achter een
# gemeten stekker hangt.
POWERCALC = {
    "sensor.lampen_buiten_power": "Lampen buiten",
    "sensor.lampen_binnen_power": "Lampen binnen",
    "sensor.sonos_zonder_tv_kast_power": "Sonos-speakers",
    "sensor.stopcontacten_eigen_verbruik_power": "Stekkers eigen gebruik",
}
MEER_APPARATEN = {
    "sensor.meterkast_meterkast_beltrafo_vermogen",
    "sensor.meterkast_output_1_vermogen",
    "sensor.meterkast_output_2_vermogen",
    "sensor.meterkast_output_3_vermogen",
    "sensor.meterkast_beneden_vermogen",
    "sensor.meterkast_keuken_eiland_vermogen",
    "sensor.meterkast_1e_verdieping_vermogen",
    "sensor.meterkast_technische_ruimte_zolder_vermogen",
    "sensor.meterkast_keuken_aanrecht_vermogen",
    # Quooker en vaatwasser: de vaatwasser-stekker staat al in de lijst.
    "sensor.meterkast_quooker_vaatwasser_vermogen",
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
        blok = next(b for b in yaml.safe_load(fh)["veelgebruikers_package"]["template"] if "trigger" in b)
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


def test_groepmeters_met_een_apparaat_vervangen_hun_stekker():
    stekkers, _, _ = laad()
    for groep, vervangen in EEN_APPARAAT.items():
        assert groep in stekkers, groep
        assert vervangen not in stekkers, vervangen
    assert stekkers["sensor.garage_serverkast_vermogen"] == "Serverkast"
    assert stekkers["sensor.garage_warmtepomp_vermogen"] == "Warmtepomp"
    assert stekkers["sensor.meterkast_airco_zolder_vermogen"] == "Airco zolder"
    assert stekkers["sensor.meterkast_oven_vermogen"] == "Oven"


def test_groepen_met_meer_apparaten_niet_in_de_lijst():
    stekkers, _, _ = laad()
    assert not (MEER_APPARATEN & set(stekkers))
    # De ventilatoren zijn een eigen stekker en blijven.
    assert "sensor.garage_garage_stopcontact_serverrack_ventilatoren_vermogen" in stekkers


def test_powercalc_groepen_zonder_dubbeltelling():
    stekkers, _, _ = laad()
    for e, naam in POWERCALC.items():
        assert stekkers[e] == naam
    # Deze bevatten de Hue Bars en de Sonos Arc achter de tv-kaststekker.
    assert "sensor.verlichting_power" not in stekkers
    assert "sensor.sonos_boxen_power" not in stekkers
    # Geen losse schattingen of kamergroepen naast de groepen: dat telt dubbel.
    assert not [e for e in stekkers if e.endswith(("_verlichting_power", "_device_power"))]
    assert not [e for e in stekkers if "sonos" in e and e not in POWERCALC]


def test_powercalc_groep_telt_mee_en_rondt_af():
    gemeten, state, _ = render({"sensor.lampen_buiten_power": "41.76",
                                "sensor.stopcontacten_eigen_verbruik_power": "11.58",
                                "sensor.lampen_binnen_power": "unavailable"})
    assert [(g["naam"], g["watt"]) for g in gemeten] == [("Lampen buiten", 42), ("Stekkers eigen gebruik", 12)]
    assert state == 54


def test_live_alle_regels_bestaan():
    """Live (als /tmp/states.json er is): een hernoemde of verdwenen sensor
    valt anders stil uit de lijst, zoals de CV-ketel, was en droger."""
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        return
    with open(pad, encoding="utf-8") as fh:
        live = {e["entity_id"] for e in json.load(fh)}
    stekkers, _, _ = laad()
    assert set(stekkers) - live == set()


def test_namen_uniek():
    stekkers, _, _ = laad()
    namen = list(stekkers.values())
    assert len(namen) == len(set(namen)), [n for n in namen if namen.count(n) > 1]


def test_namen_kort_genoeg_voor_de_popup():
    stekkers, _, _ = laad()
    assert all(len(n) <= 24 for n in stekkers.values())


def test_negatieve_ruis_wordt_nul_en_blijft_meldend():
    gemeten, state, attrs = render({
        "sensor.garage_serverkast_vermogen": "114.6",
        "sensor.meterkast_airco_zolder_vermogen": "-1.3",
        "sensor.garage_warmtepomp_vermogen": "0.0",
        "sensor.charging_station_active_power": "unavailable",
    })
    per_id = {g["id"]: g["watt"] for g in gemeten}
    assert per_id["sensor.meterkast_airco_zolder_vermogen"] == 0
    assert per_id["sensor.garage_warmtepomp_vermogen"] == 0
    assert "sensor.charging_station_active_power" not in per_id
    assert state == 115
    assert attrs["meldend"] == "3"
    assert attrs["actief"] == "1"


def test_niet_numeriek_valt_eruit():
    gemeten, state, attrs = render({
        "sensor.garage_serverkast_vermogen": "unknown",
        "sensor.garage_warmtepomp_vermogen": "nan",
        "sensor.meterkast_airco_zolder_vermogen": "",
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


def laad_binnen():
    with open(PAD) as fh:
        blokken = yaml.safe_load(fh)["veelgebruikers_package"]["template"]
    return next(s for b in blokken for s in b.get("sensor", []) if s.get("unique_id") == "warmtepomp_binnen_vermogen")


def render_binnen(states):
    s = laad_binnen()
    env = Environment()
    env.filters["float"] = f_float
    env.globals["is_number"] = is_number
    env.globals["states"] = lambda e: states.get(e, "unknown")
    beschikbaar = env.from_string(s["availability"]).render().strip() == "True"
    return beschikbaar, env.from_string(s["state"]).render().strip()


def test_warmtepomp_binnen_staat_in_de_lijst():
    stekkers, _, _ = laad()
    assert stekkers["sensor.warmtepomp_binnen_vermogen"] == "Warmtepomp binnen"
    assert "sensor.vaillant_vr940_power" not in stekkers


def test_warmtepomp_binnen_is_vr940_min_buitenunit():
    # Nagemeten 10 december 2026, 10:39.
    assert render_binnen({"sensor.vaillant_vr940_power": "4711",
                          "sensor.garage_warmtepomp_vermogen": "16.5"}) == (True, "4694")


def test_warmtepomp_binnen_nooit_onder_nul():
    # VR940 loopt een minuut achter op een compressor die net opregelt.
    assert render_binnen({"sensor.vaillant_vr940_power": "800",
                          "sensor.garage_warmtepomp_vermogen": "1200"}) == (True, "0")


def test_warmtepomp_binnen_zonder_buitenunit_is_de_vr940():
    assert render_binnen({"sensor.vaillant_vr940_power": "2321",
                          "sensor.garage_warmtepomp_vermogen": "unavailable"}) == (True, "2321")


def test_warmtepomp_binnen_weg_als_vr940_stil_is():
    beschikbaar, _ = render_binnen({"sensor.vaillant_vr940_power": "unavailable",
                                    "sensor.garage_warmtepomp_vermogen": "16.5"})
    assert beschikbaar is False


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-v"]))
