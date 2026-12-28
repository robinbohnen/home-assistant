"""Offline test van `packages/9 - Other/Ansible Updates.yaml`.

Dat package is de enige plek waar we horen dat de wekelijkse Ansible-run op
tools rood is of niet heeft gedraaid (22 en 29 november 2026 bleef dat twee
weken onopgemerkt). Getest wordt:

- de webhook: alleen POST, alleen lokaal, id uit secrets.yaml (niet in deze
  publieke repo);
- een rode run geeft een melding, een groene niet; de rode playbooks en hosts
  staan in de melding;
- de sensor "laatst groen": alleen een groene run zet de tijd;
- de controle om 09:00: 8 dagen grens, en "nooit".

De templates worden UIT HET YAML-BESTAND gelezen, niet overgetypt.

Draaien:  python -m pytest tests/test_ansible_updates.py
"""

import os
from datetime import datetime, timedelta, timezone

import yaml
from jinja2 import Environment

PAKKET = os.path.join(
    os.path.dirname(__file__), "..", "packages", "9 - Other", "Ansible Updates.yaml"
)


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_constructor("!secret", lambda loader, node: ("!secret", loader.construct_scalar(node)))

with open(PAKKET, encoding="utf-8") as fh:
    PKG = yaml.load(fh, Loader=_Loader)["ansible_updates_package"]

AUTOMATIONS = {a["id"]: a for a in PKG["automation"]}
SENSOREN = {s["unique_id"]: s for s in PKG["template"][0]["sensor"]}
NU = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)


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


ROOD = {
    "result": "failed",
    "reason": "een of meer playbooks rood; zie de samenvatting onderaan het log",
    "playbooks": [
        {"playbook": "preflight.yml", "rc": 0, "failed_hosts": ""},
        {"playbook": "media/update.yml", "rc": 2, "failed_hosts": "media"},
        {"playbook": "cloudvikings/mail.yml", "rc": 4, "failed_hosts": ""},
    ],
}


# --------------------------------------------------------------------- webhook
def test_webhook_alleen_lokaal_post_en_geheim_id():
    trig = AUTOMATIONS["ansible_update_webhook"]["triggers"][0]
    assert trig["trigger"] == "webhook"
    assert trig["local_only"] is True
    assert trig["allowed_methods"] == ["POST"]
    assert trig["webhook_id"] == ("!secret", "ansible_update_webhook")


def _melding():
    acties = AUTOMATIONS["ansible_update_webhook"]["actions"]
    als = next(x for x in acties if "if" in x)
    return als["if"][0]["value_template"], als["then"][0]


def test_rood_wel_groen_niet():
    voorwaarde, _ = _melding()
    for result, verwacht in [("failed", "True"), ("onbekend", "True"), ("ok", "False")]:
        assert render(voorwaarde, result=result) == verwacht, result


def test_meldingen_gaan_naar_de_inbox_en_groen_sluit_ze():
    _, actie = _melding()
    te_oud = AUTOMATIONS["ansible_update_te_oud"]["actions"][0]
    groen = next(x for x in AUTOMATIONS["ansible_update_webhook"]["actions"] if "if" in x)["else"][0]
    for a in (actie, te_oud, groen):
        assert a["action"] == "script.inbox_melding"
        assert a["data"]["sleutel"] == "ansible-update"
    assert groen["data"]["hersteld"] is True
    assert "hersteld" not in actie["data"] and "hersteld" not in te_oud["data"]


def test_rode_playbooks_en_hosts_in_de_melding():
    rood = AUTOMATIONS["ansible_update_webhook"]["variables"]["rood"]
    assert render(rood, trigger={"json": ROOD}) == "media/update.yml (media), cloudvikings/mail.yml"
    assert render(rood, trigger={"json": {"result": "ok", "playbooks": []}}) == ""
    assert render(rood, trigger={"json": {}}) == ""


def test_lege_of_rare_body_geeft_geen_fout():
    v = AUTOMATIONS["ansible_update_webhook"]["variables"]
    assert render(v["result"], trigger={"json": {}}) == "onbekend"
    assert render(v["reason"], trigger={"json": {"reason": "x" * 5000}}) == "x" * 300


# ----------------------------------------------------------------- laatst groen
def _laatst_groen(result, vorige):
    return render(
        SENSOREN["ansible_updates_laatst_groen"]["state"],
        trigger={"event": {"data": {"result": result}}},
        this={"state": vorige},
    )


VORIGE = "2026-12-06T03:46:45+00:00"


def test_groene_run_zet_de_tijd():
    assert _laatst_groen("ok", VORIGE) == NU.isoformat()


def test_rode_run_laat_de_tijd_staan():
    assert _laatst_groen("failed", VORIGE) == VORIGE


def test_zonder_eerdere_tijd_geen_unknown_als_tijd():
    for vorige in ["unknown", "unavailable", None, ""]:
        assert _laatst_groen("failed", vorige) in ("None", ""), vorige


# --------------------------------------------------------------- 09:00-controle
def _te_oud(laatst):
    voorwaarde = AUTOMATIONS["ansible_update_te_oud"]["conditions"][0]["value_template"]
    return render(voorwaarde, states=lambda _e: laatst)


def test_controle_om_negen_uur():
    assert _te_oud((NU - timedelta(days=1, hours=5)).isoformat()) == "False"   # zondag gedraaid
    assert _te_oud((NU - timedelta(days=7, hours=23)).isoformat()) == "False"  # trage week
    assert _te_oud((NU - timedelta(days=8, hours=1)).isoformat()) == "True"    # week gemist
    assert _te_oud("unknown") == "True"                                        # nooit


def test_controle_draait_om_negen_uur():
    assert AUTOMATIONS["ansible_update_te_oud"]["triggers"][0] == {"trigger": "time", "at": "09:00:00"}
