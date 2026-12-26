"""Offline test van `packages/9 - Other/Netwerkwacht.yaml`.

Getest wordt: de webhook is alleen lokaal en POST met het id uit secrets.yaml
(deze repo is publiek), onbekende berichten geven geen melding, en "opgelost"
bevat begin, duur en oorzaak. Dat laatste is nodig omdat de push van het begin
niet aankomt als internet weg is.

De templates worden UIT HET YAML-BESTAND gelezen, niet overgetypt.

Draaien:  python -m pytest tests/test_netwerkwacht.py
"""

import os
from datetime import datetime, timezone

import yaml
from jinja2 import Environment

PAKKET = os.path.join(os.path.dirname(__file__), "..", "packages", "9 - Other", "Netwerkwacht.yaml")


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_constructor("!secret", lambda loader, node: ("!secret", loader.construct_scalar(node)))

with open(PAKKET, encoding="utf-8") as fh:
    AUTO = yaml.load(fh, Loader=_Loader)["netwerkwacht_package"]["automation"][0]


def render(template, **context):
    env = Environment()
    env.filters["timestamp_custom"] = lambda v, f, local=True: datetime.fromtimestamp(v, timezone.utc).strftime(f)
    return " ".join(env.from_string(template).render(**context).split())


def bericht(json):
    v = {k: render(t, trigger={"json": json}) for k, t in AUTO["variables"].items()}
    data = AUTO["actions"][0]["data"]
    return render(data["title"], **v), render(data["message"], **v)


def mag_door(json):
    return render(AUTO["conditions"][0]["value_template"], trigger={"json": json}) == "True"


STORING = {"fase": "storing", "titel": "Internetverbinding weg", "uitleg": "Provider of modem.", "start": 36000, "duur": None}


def test_webhook_alleen_lokaal_post_en_geheim_id():
    trig = AUTO["triggers"][0]
    assert trig["trigger"] == "webhook"
    assert trig["local_only"] is True
    assert trig["allowed_methods"] == ["POST"]
    assert trig["webhook_id"] == ("!secret", "netwerkwacht_webhook")


def test_melding_alleen_naar_robin():
    assert [a["action"] for a in AUTO["actions"]] == ["notify.mobile_devices_robin"]


def test_begin():
    assert mag_door(STORING)
    assert bericht(STORING) == ("Netwerkstoring", "Internetverbinding weg, sinds 10:00. Provider of modem.")


def test_opgelost_vertelt_het_hele_verhaal():
    titel, tekst = bericht({**STORING, "fase": "opgelost", "duur": 95})
    assert titel == "Netwerk hersteld"
    assert tekst == "Internetverbinding weg. Begon om 10:00, duurde 95 seconden. Provider of modem."
    assert "duurde 10 minuten" in bericht({**STORING, "fase": "opgelost", "duur": 630})[1]


def test_vreemde_berichten():
    for json in ({}, {"fase": "x"}, {"fase": None}):
        assert not mag_door(json), json
    bericht({"fase": "storing"})
    assert len(bericht({**STORING, "uitleg": "x" * 5000})[1]) < 600
