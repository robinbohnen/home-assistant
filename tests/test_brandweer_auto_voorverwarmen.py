"""Offline test: wanneer `brandweer_start_car_hvac` de auto mag voorverwarmen.

Regel (rooster backup: A -> B, B -> C, C -> A; de derde ploeg is "vrij"):
  - ik heb dienst  -> altijd verwarmen
  - ik ben backup  -> verwarmen als de dienstdoende ploeg onderbezet is
  - ik ben vrij    -> verwarmen als dienstdoende EN backup onderbezet zijn
"Onderbezet" = minder dan 8 beschikbaar of PreCom-status krap/onderbezet.
Bij onbekende data verwarmen (fail-safe). Als backup of vrij gaat er dan
ook een push met prioriteit uit, met de reden erin.

De `variables:` worden UIT HET YAML-BESTAND gelezen en net als in HA op
volgorde gerenderd (uitkomst als Python-waarde gelezen), niet overgetypt.

Draaien:  python3 -m pytest tests/test_brandweer_auto_voorverwarmen.py
"""

import ast
import os

import pytest
import yaml
from jinja2 import Environment

PAKKET = os.path.join(
    os.path.dirname(__file__), "..", "packages", "9 - Other", "Brandweer Automations.yaml"
)
ALIAS = "Ik heb dienst, of ik word waarschijnlijk opgeroepen"


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def _automatisering():
    with open(PAKKET, encoding="utf-8") as fh:
        pakket = yaml.load(fh, Loader=_Loader)
    for a in pakket["brandweer_package"]["automation"]:
        if a["id"] == "brandweer_start_car_hvac":
            return a
    raise AssertionError("automation brandweer_start_car_hvac niet gevonden")


def _render_ha(env, template, context):
    """Zoals HA: renderen, strippen en waar mogelijk als Python-waarde lezen."""
    uit = env.from_string(template).render(**context).strip()
    try:
        return ast.literal_eval(uit)
    except (ValueError, SyntaxError):
        return uit


def variabelen(dienst, mijn, aantallen, statussen=None):
    """Render de variabelen van de automatisering met een nagebootste
    state-machine.

    `dienst`/`mijn` = 'A'..'C' (of iets onleesbaars), `aantallen` =
    {'A': 9, ...} zoals de REST-sensor (ontbrekend = 'unavailable'),
    `statussen` = {'A': 'ok', ...} of None als de bezettingssensor leeg is."""
    toestand = {
        "input_select.brandweer_dienstdoende_ploeg": f"{dienst} Ploeg",
        "input_select.brandweer_mijn_huidige_ploeg": f"{mijn} Ploeg",
        "input_text.brandweer_laatste_melding": "P 1 BR woning Uden",
    }
    for letter, aantal in aantallen.items():
        toestand[f"sensor.bezetting_ploeg_{letter.lower()}"] = str(aantal)
    ploegen = (
        None
        if statussen is None
        else [{"ploeg": p, "status": s, "aantal": 0} for p, s in statussen.items()]
    )

    def states(entiteit):
        return toestand.get(entiteit, "unavailable")

    def state_attr(entiteit, attribuut):
        if entiteit == "sensor.brandweer_bezetting" and attribuut == "ploegen":
            return ploegen
        return None

    env = Environment()
    context = {"states": states, "state_attr": state_attr}
    for naam, template in _automatisering()["variables"].items():
        context[naam] = _render_ha(env, str(template), context)
    # De conditie zelf ook echt renderen, niet alleen de variabele lezen.
    conditie = next(c for c in _automatisering()["conditions"] if c.get("alias") == ALIAS)
    context["conditie"] = _render_ha(env, conditie["value_template"], context)
    # En de pushtekst zoals hij op de telefoon komt.
    push = _push_actie()["then"][0]["data"]["message"]
    context["pushtekst"] = _render_ha(env, push, context)
    return context


def _push_actie():
    return next(
        a for a in _automatisering()["actions"] if str(a.get("alias", "")).startswith("Push")
    )


def voorverwarmen(dienst, mijn, aantallen, statussen=None):
    v = variabelen(dienst, mijn, aantallen, statussen)
    assert isinstance(v["conditie"], bool), f"geen boolean uit de conditie: {v['conditie']!r}"
    return v["conditie"]


OK = {"A": "ok", "B": "ok", "C": "ok"}
VOL = {"A": 10, "B": 10, "C": 10}
KORT = 6  # onder de grens van 8
BACKUP = {"A": "B", "B": "C", "C": "A"}
ROOSTER = [("A", "B", "C"), ("B", "C", "A"), ("C", "A", "B")]  # dienst, backup, vrij


@pytest.mark.parametrize("dienst, backup, vrij", ROOSTER)
def test_ik_heb_dienst_altijd(dienst, backup, vrij):
    assert voorverwarmen(dienst, dienst, VOL, OK)


@pytest.mark.parametrize("dienst, backup, vrij", ROOSTER)
def test_ik_ben_backup(dienst, backup, vrij):
    # Dienstdoend op orde: niet.
    assert not voorverwarmen(dienst, backup, VOL, OK)
    # Dienstdoend onderbezet: wel.
    assert voorverwarmen(dienst, backup, dict(VOL, **{dienst: KORT}), OK)
    # Alleen mijn eigen (backup)ploeg kort maakt niet uit.
    assert not voorverwarmen(dienst, backup, dict(VOL, **{backup: KORT}), OK)
    # Vrije ploeg kort maakt ook niet uit.
    assert not voorverwarmen(dienst, backup, dict(VOL, **{vrij: KORT}), OK)


@pytest.mark.parametrize("dienst, backup, vrij", ROOSTER)
def test_ik_ben_vrij(dienst, backup, vrij):
    assert not voorverwarmen(dienst, vrij, VOL, OK)
    # Alleen dienstdoend kort: de backup vangt het op.
    assert not voorverwarmen(dienst, vrij, dict(VOL, **{dienst: KORT}), OK)
    # Alleen backup kort: dienstdoend redt het zelf.
    assert not voorverwarmen(dienst, vrij, dict(VOL, **{backup: KORT}), OK)
    # Allebei kort: dan ik.
    assert voorverwarmen(dienst, vrij, dict(VOL, **{dienst: KORT, backup: KORT}), OK)


def test_grens_van_8():
    assert not voorverwarmen("C", "A", dict(VOL, C=8), OK)
    assert voorverwarmen("C", "A", dict(VOL, C=7), OK)


@pytest.mark.parametrize("status", ["krap", "onderbezet"])
def test_precom_status_telt_ook(status):
    assert voorverwarmen("C", "A", VOL, dict(OK, C=status))
    assert not voorverwarmen("C", "B", VOL, dict(OK, C=status))
    assert voorverwarmen("C", "B", VOL, dict(OK, C=status, A=status))


def test_lege_bezettingssensor_valt_terug_op_aantal():
    assert not voorverwarmen("C", "A", VOL, None)
    assert voorverwarmen("C", "A", dict(VOL, C=KORT), None)


def test_onbekend_aantal_dan_toch_verwarmen():
    assert voorverwarmen("C", "A", dict(VOL, C="unavailable"), OK)
    assert voorverwarmen("C", "B", dict(VOL, C="unavailable", A="unavailable"), OK)


def test_onleesbare_ploegen_dan_toch_verwarmen():
    assert voorverwarmen("unknown", "B", VOL, OK)
    assert voorverwarmen("C", "unknown", VOL, OK)


def test_live_situatie_20_december():
    """C dienst (11), ik in B (vrij), A backup (9), alles ok: niet."""
    assert not voorverwarmen("C", "B", {"A": 9, "B": 9, "C": 11}, OK)


@pytest.mark.parametrize(
    "mijn, aantallen, statussen, verwacht",
    [
        ("A", dict(VOL, C=6), OK, "C-ploeg heeft dienst en is onderbezet (6 beschikbaar). Jij bent backup."),
        ("A", VOL, dict(OK, C="krap"), "C-ploeg heeft dienst en is onderbezet (10 beschikbaar, krap). Jij bent backup."),
        ("B", dict(VOL, C=6, A="unavailable"), OK,
         "C-ploeg (6 beschikbaar) en backup A-ploeg (? beschikbaar) zijn allebei onderbezet. Jij bent de derde ploeg."),
    ],
)
def test_reden_in_de_push(mijn, aantallen, statussen, verwacht):
    v = variabelen("C", mijn, aantallen, statussen)
    assert v["reden"] == verwacht
    assert v["pushtekst"] == "P 1 BR woning Uden " + verwacht


@pytest.mark.parametrize(
    "mijn, verwacht_rol", [("C", "dienst"), ("A", "backup"), ("B", "vrij"), ("unknown", "onbekend")]
)
def test_rol(mijn, verwacht_rol):
    assert variabelen("C", mijn, VOL, OK)["rol"] == verwacht_rol


def test_push_alleen_zonder_dienst_en_met_prioriteit():
    push = _push_actie()
    assert push["if"][0]["value_template"] == "{{ rol != 'dienst' }}"
    stuur = push["then"][0]
    assert stuur["action"] == "notify.mobile_devices_robin"
    assert stuur.get("continue_on_error") is True
    data = stuur["data"]["data"]
    assert data["importance"] == "high" and data["priority"] == "high"
    assert data["push"]["interruption-level"] == "time-sensitive"


def test_push_staat_voor_het_voorverwarmen_en_hangt_niet_aan_de_auto():
    acties = _automatisering()["actions"]
    assert acties[0] is _push_actie() or acties[0] == _push_actie()
    warm = acties[1]
    assert warm["then"][0]["target"]["entity_id"] == "button.hrh85f_start_air_conditioner"
    assert any(c.get("entity_id") == "device_tracker.hrh85f_locatie" for c in warm["if"])
    assert "conditions" in _automatisering()
    assert not any(
        c.get("entity_id") == "device_tracker.hrh85f_locatie" for c in _automatisering()["conditions"]
    )
