"""Offline test van `packages/9 - Other/Meldingen Inbox.yaml`.

Alle beheermeldingen lopen hierdoor. Gaat dit stuk, dan hoort niemand meer dat
een backup mislukte. Getest wordt:

- lukt inleveren niet (geen antwoord, foute sleutel, storing), dan komt er een
  gewone melding; lukt het wel, dan niet; een herstel valt nooit terug;
- de sleutel staat in secrets.yaml en in een header, niet in het adres;
- het bericht is geldige JSON, ook met aanhalingstekens en regeleinden;
- elke aanroep in de packages geeft de verplichte velden mee, en de omgezette
  packages melden niet meer rechtstreeks.

Draaien:  .venv/bin/python -m pytest tests/test_meldingen_inbox.py
"""

import glob
import json
import os

import yaml
from jinja2 import Environment

MAP = os.path.join(os.path.dirname(__file__), "..", "packages", "9 - Other")
OMGEZET = ["Proxmox Backup.yaml", "Ansible Updates.yaml", "Proxmox NUC.yaml"]


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: ("!" + suffix, getattr(node, "value", None)))


def laad(pad):
    with open(pad, encoding="utf-8") as fh:
        return yaml.load(fh, Loader=_Loader)


PKG = laad(os.path.join(MAP, "Meldingen Inbox.yaml"))["meldingen_inbox_package"]
REST = PKG["rest_command"]["meldingen_inbox"]
SCRIPT = PKG["script"]["inbox_melding"]
INLEVEREN, TERUGVAL = SCRIPT["sequence"]


def render(template, **context):
    env = Environment()
    env.filters["to_json"] = json.dumps
    return env.from_string(template).render(**context).strip()


def test_terugval_alleen_als_inleveren_mislukt():
    v = TERUGVAL["if"][0]["value_template"]
    assert render(v, antwoord={"status": 204}) == "False"
    for antwoord in ({"status": 404}, {"status": 502}, {}, None):
        assert render(v, antwoord=antwoord) == "True", antwoord
    assert render(v) == "True"                       # time-out: de variabele bestaat niet
    assert render(v, hersteld=True) == "False"
    assert TERUGVAL["then"][0]["action"] == "notify.mobile_devices_robin"


def test_fout_bij_inleveren_stopt_het_script_niet():
    assert INLEVEREN["continue_on_error"] is True
    assert INLEVEREN["response_variable"] == "antwoord"
    assert REST["timeout"] <= 15


def test_sleutel_in_header_uit_secrets():
    assert REST["headers"]["Authorization"] == ("!secret", "meldingen_inbox_sleutel")
    assert REST["url"].endswith("/in/thuis")


def test_bericht_is_geldige_json():
    m = {"titel": 'a "b"', "tekst": "regel 1\nregel 2 {{ x }}", "hersteld": False}
    assert json.loads(render(REST["payload"], melding=m)) == {"meldingen": [m]}


def test_geen_melding_verloren_bij_gelijktijdige_jobs():
    assert SCRIPT["mode"] == "parallel" and SCRIPT["max"] >= 10


def _acties(o):
    if isinstance(o, dict):
        if "action" in o:
            yield o
        for w in o.values():
            yield from _acties(w)
    elif isinstance(o, list):
        for w in o:
            yield from _acties(w)


def test_elke_aanroep_klopt():
    verplicht = {k for k, f in SCRIPT["fields"].items() if f.get("required")}
    aantal = 0
    for pad in glob.glob(os.path.join(MAP, "*.yaml")):
        for a in _acties(laad(pad)):
            if a["action"] == "script.inbox_melding":
                aantal += 1
                assert verplicht <= set(a["data"]) <= set(SCRIPT["fields"]), (pad, a)
                assert a["data"].get("niveau", "vandaag") in ("nu", "vandaag"), pad
    assert aantal >= 11


def test_omgezette_packages_melden_niet_meer_rechtstreeks():
    for naam in OMGEZET:
        acties = [a["action"] for a in _acties(laad(os.path.join(MAP, naam)))]
        assert acties and not [a for a in acties if str(a).startswith("notify.")], naam
