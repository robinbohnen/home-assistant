"""Offline test van `packages/9 - Other/Proxmox Backup.yaml`.

Dat package is de enige plek waar we horen dat de backups van de Proxmox-cluster
mislukken of stilvallen. Een fout hier is dus onzichtbaar tot je een backup
nodig hebt. Getest wordt:

- de webhook: alleen POST, alleen lokaal, id uit secrets.yaml (niet in deze
  publieke repo);
- welke meldingen naar Robin gaan (fout en waarschuwing wel, info niet);
- de sensor "laatst geslaagd": alleen een geslaagde vzdump van Proxmox zet de
  tijd, al het andere laat hem staan (ook na een herstart: geen 'unknown');
- de controle om 09:00: te oud, nooit, en net op tijd.

De templates worden UIT HET YAML-BESTAND gelezen, niet overgetypt.

Draaien:  .venv/bin/python -m pytest tests/test_proxmox_backup.py
"""

import os
from datetime import datetime, timedelta, timezone

import yaml
from jinja2 import Environment

PAKKET = os.path.join(
    os.path.dirname(__file__), "..", "packages", "9 - Other", "Proxmox Backup.yaml"
)


class _Loader(yaml.SafeLoader):
    pass


# !secret onthouden als markering, zodat we kunnen zien dat het id er NIET letterlijk staat.
_Loader.add_constructor("!secret", lambda loader, node: ("!secret", loader.construct_scalar(node)))

with open(PAKKET, encoding="utf-8") as fh:
    PKG = yaml.load(fh, Loader=_Loader)["proxmox_backup_package"]

AUTOMATIONS = {a["id"]: a for a in PKG["automation"]}
SENSOREN = {s["unique_id"]: s for s in PKG["template"][0]["sensor"]}
NU = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def _env():
    env = Environment()
    env.globals["now"] = lambda: NU
    env.globals["none"] = None

    def as_datetime(v):
        try:
            return datetime.fromisoformat(str(v))
        except ValueError:
            return None

    env.filters["as_datetime"] = as_datetime
    env.globals["as_local"] = lambda t: t
    return env


def render(template, **context):
    return _env().from_string(template).render(**context).strip()


# --------------------------------------------------------------------- webhook
def test_webhook_alleen_lokaal_post_en_geheim_id():
    trig = AUTOMATIONS["proxmox_backup_webhook"]["triggers"][0]
    assert trig["trigger"] == "webhook"
    assert trig["local_only"] is True
    assert trig["allowed_methods"] == ["POST"]
    assert trig["webhook_id"] == ("!secret", "proxmox_backup_webhook")


def test_geen_melding_verloren_bij_gelijktijdige_jobs():
    a = AUTOMATIONS["proxmox_backup_webhook"]
    assert a["mode"] == "queued" and a["max"] >= 10


def _melding_voorwaarde():
    acties = AUTOMATIONS["proxmox_backup_webhook"]["actions"]
    als = next(x for x in acties if "if" in x)
    return als["if"][0]["value_template"], als["then"][0]


def test_fout_en_waarschuwing_wel_info_niet():
    voorwaarde, _ = _melding_voorwaarde()
    for ernst, verwacht in [("error", "True"), ("warning", "True"), ("info", "False"), ("notice", "False")]:
        assert render(voorwaarde, ernst=ernst) == verwacht, ernst


def test_meldingen_gaan_naar_robin():
    _, actie = _melding_voorwaarde()
    assert actie["action"] == "notify.mobile_devices_robin"
    assert AUTOMATIONS["proxmox_backup_te_oud"]["actions"][0]["action"] == "notify.mobile_devices_robin"


def test_lange_melding_wordt_ingekort():
    melding = AUTOMATIONS["proxmox_backup_webhook"]["variables"]["melding"]
    assert len(render(melding, trigger={"json": {"melding": "x" * 50000}})) == 2000
    assert render(melding, trigger={"json": {}}) == ""


# ------------------------------------------------------------- laatst geslaagd
def _laatst_geslaagd(data, vorige):
    return render(
        SENSOREN["proxmox_backup_laatst_geslaagd"]["state"],
        trigger={"event": {"data": data}},
        this={"state": vorige},
    )


GESLAAGD = {"bron": "proxmox", "type": "vzdump", "ernst": "info"}
VORIGE = "2026-12-04T02:41:00+00:00"


def test_geslaagde_backup_zet_de_tijd():
    assert _laatst_geslaagd(GESLAAGD, VORIGE) == NU.isoformat()


def test_al_het_andere_laat_de_tijd_staan():
    for data in [
        {**GESLAAGD, "ernst": "error"},
        {**GESLAAGD, "ernst": "warning"},
        {**GESLAAGD, "type": "verify"},
        {**GESLAAGD, "bron": "pbs"},
    ]:
        assert _laatst_geslaagd(data, VORIGE) == VORIGE, data


def test_zonder_eerdere_tijd_geen_unknown_als_tijd():
    for vorige in ["unknown", "unavailable", None, ""]:
        assert _laatst_geslaagd({**GESLAAGD, "ernst": "error"}, vorige) in ("None", ""), vorige


# --------------------------------------------------------------- 09:00-controle
def _te_oud(laatst):
    voorwaarde = AUTOMATIONS["proxmox_backup_te_oud"]["conditions"][0]["value_template"]
    return render(voorwaarde, states=lambda _e: laatst)


def test_controle_om_negen_uur():
    assert _te_oud((NU - timedelta(hours=6, minutes=30)).isoformat()) == "False"   # vannacht: goed
    assert _te_oud((NU - timedelta(hours=29)).isoformat()) == "False"              # trage nacht: goed
    assert _te_oud((NU - timedelta(hours=30, minutes=30)).isoformat()) == "True"   # nacht gemist
    assert _te_oud("unknown") == "True"                                            # nooit


def test_controle_draait_om_negen_uur():
    trig = AUTOMATIONS["proxmox_backup_te_oud"]["triggers"][0]
    assert trig == {"trigger": "time", "at": "09:00:00"}
