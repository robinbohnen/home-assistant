"""Offline test van de condities van automation `brandweer_tts_nesthub`.

Die automatisering roept de laatste brandweermelding om op de Sonos en zet hem
op de Awtrix-klok in de keuken: direct bij een nieuwe melding, en nog eens als
de entreedeur opengaat binnen 2 minuten na de melding.

Fout die hier vastgezet wordt (2026-12-20): de leeftijd van de melding kwam uit
`last_changed` van `input_text.brandweer_laatste_melding_fonetisch`. Na een
herstart staat die op het opstartmoment, dus de deur openen kort na een
herstart riep de oude melding opnieuw om. Nu telt `input_datetime.
brandweer_laatste_melding`, die alleen de webhook zet.

De condities worden UIT HET YAML-BESTAND gelezen, niet overgetypt.

Draaien:  python3 -m pytest tests/test_brandweer_tts.py
"""

import datetime as dt
import os
from types import SimpleNamespace

import yaml
from jinja2 import Environment

PAKKET = os.path.join(
    os.path.dirname(__file__), "..", "packages", "9 - Other", "Brandweer Automations.yaml"
)

NU = dt.datetime(2026, 12, 20, 12, 0, 0).astimezone()


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def _automatisering():
    with open(PAKKET, encoding="utf-8") as fh:
        pakket = yaml.load(fh, Loader=_Loader)
    for a in pakket["brandweer_package"]["automation"]:
        if a["id"] == "brandweer_tts_nesthub":
            return a
    raise AssertionError("automation brandweer_tts_nesthub niet gevonden")


def _as_timestamp(waarde, default=None):
    """HA's as_timestamp: een naïeve datum/tijd geldt als lokale tijd."""
    try:
        return dt.datetime.fromisoformat(str(waarde)).astimezone().timestamp()
    except ValueError:
        if default is None:
            raise
        return default


def _evalueer(conditie, context):
    """Minimale nabootsing van HA's conditie-evaluatie (or/and/trigger/template)."""
    soort = conditie["condition"]
    if soort == "or":
        return any(_evalueer(c, context) for c in conditie["conditions"])
    if soort == "and":
        return all(_evalueer(c, context) for c in conditie["conditions"])
    if soort == "trigger":
        ids = conditie["id"] if isinstance(conditie["id"], list) else [conditie["id"]]
        return context["trigger"].id in ids
    if soort == "template":
        env = Environment()
        uitkomst = env.from_string(conditie["value_template"]).render(**context).strip()
        return uitkomst == "True"
    raise AssertionError(f"conditie {soort!r} niet nagebootst in de test")


def mag_omroepen(trigger_id, van, naar, melding_om, tekst_last_changed=None):
    """`melding_om`: state van input_datetime.brandweer_laatste_melding.
    `tekst_last_changed`: last_changed van de input_text (mag er niet toe doen)."""
    staat = lambda s: SimpleNamespace(state=s) if s is not None else None  # noqa: E731
    trigger = SimpleNamespace(id=trigger_id, from_state=staat(van), to_state=staat(naar))
    toestanden = {"input_datetime.brandweer_laatste_melding": melding_om}
    tekst = SimpleNamespace(last_changed=tekst_last_changed or NU)
    # `states('...')` en `states.input_text...` moeten allebei werken.
    class _States:
        input_text = SimpleNamespace(brandweer_laatste_melding_fonetisch=tekst)

        def __call__(self, entiteit):
            return toestanden.get(entiteit, "unknown")

    context = {
        "trigger": trigger,
        "now": lambda: NU,
        "states": _States(),
        "as_timestamp": _as_timestamp,
    }
    return all(_evalueer(c, context) for c in _automatisering()["conditions"])


def _tijd(seconden_geleden):
    return (NU - dt.timedelta(seconds=seconden_geleden)).strftime("%Y-%m-%d %H:%M:%S")


def test_triggers_hebben_ids():
    ids = {t.get("id") for t in _automatisering()["triggers"]}
    assert ids == {"deur", "melding"}


def test_nieuwe_melding_wordt_omgeroepen():
    assert mag_omroepen("melding", "oud", "nieuw", _tijd(1))


def test_reload_met_zelfde_tekst_niet():
    assert not mag_omroepen("melding", "zelfde", "zelfde", _tijd(1))


def test_herstart_van_input_text_niet():
    assert not mag_omroepen("melding", None, "oude melding", _tijd(3 * 3600))


def test_deur_kort_na_melding_wel():
    assert mag_omroepen("deur", "off", "on", _tijd(60))


def test_deur_lang_na_melding_niet():
    assert not mag_omroepen("deur", "off", "on", _tijd(3 * 60))


def test_deur_na_herstart_niet():
    """De fout zelf: melding uren oud, maar `last_changed` van de tekst staat op
    het opstartmoment (net nu)."""
    assert not mag_omroepen(
        "deur", "off", "on", _tijd(5 * 3600), tekst_last_changed=NU - dt.timedelta(seconds=30)
    )


def test_deur_zonder_bekende_meldingstijd_niet():
    assert not mag_omroepen("deur", "off", "on", "unknown")
    assert not mag_omroepen("deur", "off", "on", "unavailable")


if __name__ == "__main__":
    for naam, f in list(globals().items()):
        if naam.startswith("test_"):
            f()
            print("ok", naam)
