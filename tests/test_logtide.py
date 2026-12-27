"""Offline test van `packages/9 - Other/LogTide.yaml`.

Dit package brengt storingen uit de centrale logging bij Robin. Getest wordt: de
webhook (alleen POST, alleen lokaal, id uit secrets.yaml), welke berichten een
melding geven, dat herstel dezelfde tag heeft als de storing, en dat tekst uit
logregels wordt afgekapt en geen link of actie kan bepalen.

De templates worden UIT HET YAML-BESTAND gelezen, niet overgetypt.

Draaien:  /usr/bin/python3 tests/test_logtide.py   (of via pytest)
"""

import ast
import os
import re

import yaml
from jinja2 import Environment

PAKKET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "packages", "9 - Other", "LogTide.yaml")


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_constructor("!secret", lambda loader, node: ("!secret", loader.construct_scalar(node)))

with open(PAKKET, encoding="utf-8") as fh:
    TEKST = fh.read()
AUTO = yaml.load(TEKST, Loader=_Loader)["logtide_package"]["automation"][0]
KIES = AUTO["actions"][1]
MELDING = KIES["then"][0]


class _Trigger:
    def __init__(self, json):
        self.json = json


def _env():
    env = Environment()
    env.filters["slugify"] = lambda s: re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")
    return env


def _render(template, ctx):
    uit = _env().from_string(template).render(**ctx).strip()
    # Zoals Home Assistant: een dict, getal of True/False wordt weer een echte waarde.
    try:
        return ast.literal_eval(uit)
    except (ValueError, SyntaxError):
        return uit


def draai(bericht):
    ctx = {"trigger": _Trigger(bericht)}
    for naam, template in AUTO["variables"].items():
        ctx[naam] = _render(template, ctx)
    if _render(KIES["if"][0]["value_template"], ctx) is not True:
        return None
    data = MELDING["data"]
    return {
        "title": str(_render(data["title"], ctx)),
        "message": str(_render(data["message"], ctx)),
        "tag": str(_render(data["data"]["tag"], ctx)),
        "url": data["data"]["url"],
        "niveau": _render(data["data"]["push"]["interruption-level"], ctx),
    }


ALERT = {"alert_name": "Kritieke systeemmelding", "log_count": 3, "threshold": 1, "time_window": 5, "link": "https://kwaad.example"}


def test_webhook_alleen_lokaal_post_en_geheim_id():
    trig = AUTO["triggers"][0]
    assert trig["trigger"] == "webhook" and trig["local_only"] is True and trig["allowed_methods"] == ["POST"]
    assert trig["webhook_id"] == ("!secret", "logtide_webhook")


def test_niets_kwijt_bij_meer_tegelijk():
    assert AUTO["mode"] == "queued" and AUTO["max"] >= 10


def test_alert_geeft_melding_met_aantal():
    m = draai({"type": "alert.triggered", "version": 1, "data": ALERT})
    assert m["title"] == "Logging: Kritieke systeemmelding"
    assert "3 regels in 5 minuten" in m["message"] and m["niveau"] == "active"


def test_herstel_vervangt_de_storing_zonder_geluid():
    storing = draai({"type": "alert.triggered", "data": ALERT})
    herstel = draai({"type": "alert.resolved", "data": dict(ALERT, message="weer goed")})
    assert herstel["title"].startswith("Hersteld: ") and herstel["niveau"] == "passive"
    assert herstel["tag"] == storing["tag"]


def _meting(host, **extra):
    m = {"unit": "%", "value": 91.23763, "labels": {"resource.host.name": host}, "threshold": 85, "condition": "above"}
    return dict({"alert_name": "Processor vol (thuis)", "alert_type": "metric", "log_count": 0, "threshold": 85,
                 "time_window": 15, "metric": m}, **extra)


def test_meting_toont_server_waarde_en_grens():
    m = draai({"type": "alert.triggered", "data": _meting("intel")})
    assert m["title"] == "Logging: Processor vol (thuis) op intel"
    assert m["message"] == "Gemeten 91.2% (grens 85)." and "regels" not in m["message"]


def test_meting_herstel_vervangt_alleen_dezelfde_server():
    storing = draai({"type": "alert.triggered", "data": _meting("intel")})
    zelfde = draai({"type": "alert.resolved", "data": _meting("intel", message="is back to normal")})
    ander = draai({"type": "alert.resolved", "data": _meting("intel02", message="is back to normal")})
    assert zelfde["tag"] == storing["tag"] != ander["tag"] and zelfde["message"].startswith("Nu 91.2%")


def test_meting_zonder_waarde_of_labels_breekt_niet():
    for m in (None, {}, {"value": None}, {"labels": None, "value": 3}):
        assert draai({"type": "alert.triggered", "data": dict(ALERT, metric=m)})["title"].startswith("Logging: ")


def test_monitor_omlaag_en_omhoog():
    d = {"monitor_name": "web1 stuurt logs", "severity": "high", "title": "x", "message": "geen logs"}
    assert draai({"type": "monitor.status_changed", "data": dict(d, status="down")})["title"].startswith("Logging: ")
    assert draai({"type": "monitor.status_changed", "data": dict(d, status="up")})["title"].startswith("Hersteld: ")


def test_lage_ernst_geeft_geen_melding():
    for e in ("low", "informational"):
        assert draai({"type": "incident.created", "data": {"title": "t", "message": "m", "severity": e}}) is None
    assert draai({"type": "incident.created", "data": {"title": "t", "message": "m", "severity": "critical"}})


def test_wacht_en_backup_van_de_vm():
    m = draai({"bron": "logtide", "type": "wacht", "ernst": "error", "titel": "LogTide heeft een storing", "melding": "schijf vol"})
    assert m["title"] == "Logging: LogTide heeft een storing" and m["message"] == "schijf vol"
    assert draai({"bron": "logtide", "type": "wacht", "ernst": "info", "titel": "LogTide werkt weer", "melding": "x"})["title"].startswith("Hersteld")
    assert draai({"bron": "logtide", "type": "backup", "ernst": "info", "titel": "t", "melding": "m"}) is None


def test_tekst_uit_logs_wordt_afgekapt_en_bepaalt_geen_link():
    m = draai({"type": "incident.created", "data": {"title": "A" * 5000, "message": "B" * 5000, "severity": "high", "link": "https://kwaad.example"}})
    assert len(m["title"]) < 150 and len(m["message"]) <= 300 and len(m["tag"]) < 80
    assert m["url"] == "https://logs.kroon18.slimhuys.nl"
    assert "d.link" not in TEKST


def test_leeg_of_vreemd_bericht_breekt_niet():
    for b in ({}, {"data": None}, {"type": "channel.test", "data": {"title": "Test", "message": "m", "severity": "informational"}}):
        draai(b)


if __name__ == "__main__":
    for naam, f in list(globals().items()):
        if naam.startswith("test_"):
            f()
            print("ok  ", naam)
