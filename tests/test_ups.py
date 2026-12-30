"""Offline test van `packages/9 - Other/UPS.yaml`.

De UPS in het rack voedt beide Proxmox-NUC's en daarmee Home Assistant zelf. De
meldingen moeten dus kloppen op het moment dat het misgaat, en zwijgen als er
niets aan de hand is. Getest wordt, met de templates UIT HET YAML-BESTAND:

- "op batterij": alleen bij OB, niet bij een zelftest (TEST/CAL), niet op net,
  en pas na een minuut;
- "bijna leeg": bij LB of <= 10 min resttijd, alleen op batterij; valt de
  NUT-resttijd weg, dan telt die van UniFi;
- "stroom terug": alleen bij een overgang OB -> OL en alleen na een eerdere
  "op batterij"-melding (geen melding na een zelftest);
- "onbereikbaar": tien minuten zonder waarde, ook als HA al zonder waarde
  opstart, en hooguit eens per zes uur;
- de berichten zijn leesbaar (minuten, procenten) en gaan naar de volwassenen;
  "bijna leeg" is critical.

Draaien:  python -m pytest tests/test_ups.py
"""

import os
from datetime import datetime, timedelta, timezone

import yaml
from jinja2 import Environment

PAKKET = os.path.join(os.path.dirname(__file__), "..", "packages", "9 - Other", "UPS.yaml")


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)

with open(PAKKET, encoding="utf-8") as fh:
    PKG = yaml.load(fh, Loader=_Loader)["ups_package"]
A = {a["id"]: a for a in PKG["automation"]}
NU = datetime(2026, 12, 14, 18, 0, tzinfo=timezone.utc)

STATUS = "sensor.garage_ups2ugarage_statusgegevens"
REST_NUT = "sensor.ups2ugarage_batterijduur"
REST_UNIFI = "sensor.garage_ups_2u_garage_batterijduur"
BATT = "sensor.garage_ups2ugarage_laadniveau_batterij"


class _State:
    def __init__(self, state, last_changed=NU):
        self.state = state
        self.last_changed = last_changed


def render(template, waarden=None, attrs=None, objecten=None, **ctx):
    """Rendert een HA-template met een nagebootste states()/state_attr()."""
    waarden = waarden or {}
    attrs = attrs or {}
    env = Environment()

    def states(eid=None):
        return waarden.get(eid, "unknown")

    class _Domein:
        def __init__(self, domein):
            self.domein = domein

        def __getattr__(self, naam):
            return (objecten or {}).get(f"{self.domein}.{naam}")

    states_obj = type("S", (), {"__call__": lambda self, e: states(e), "sensor": _Domein("sensor")})()

    def _float(v, d=0.0):
        try:
            return float(v)
        except (TypeError, ValueError):
            return d

    def _int(v, d=0):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return d

    env.filters["float"] = _float
    env.filters["int"] = _int
    env.globals.update(
        states=states_obj,
        state_attr=lambda e, a: attrs.get((e, a)),
        now=lambda: NU,
        timedelta=timedelta,
        none=None,
    )
    return env.from_string(template).render(**ctx).strip()


def _trigger_tpl(aid):
    return A[aid]["triggers"][0]["value_template"]


# -------------------------------------------------------------- op batterij
def test_op_batterij_alleen_bij_ob_en_niet_bij_zelftest():
    tpl = _trigger_tpl("ups_op_batterij")
    gevallen = {
        "OL CHRG": "False",
        "OL": "False",
        "OB DISCHRG": "True",
        "ob dischrg": "True",
        "OB LB DISCHRG": "True",
        "OB TEST": "False",
        "OB CAL": "False",
        "OBX": "False",
        "unavailable": "False",
        "unknown": "False",
    }
    for status, verwacht in gevallen.items():
        assert render(tpl, {STATUS: status}) == verwacht, status


def test_op_batterij_pas_na_een_minuut():
    assert A["ups_op_batterij"]["triggers"][0]["for"] == "00:01:00"


def test_op_batterij_bericht_met_minuten_en_procent():
    msg = A["ups_op_batterij"]["actions"][0]["data"]["message"]
    tekst = render(msg, {BATT: "87", REST_NUT: "2520"})
    assert "batterij 87%" in tekst and "nog ongeveer 42 min" in tekst
    # NUT-resttijd weg: UniFi vult aan.
    tekst = render(msg, {BATT: "87", REST_NUT: "unavailable", REST_UNIFI: "600"})
    assert "nog ongeveer 10 min" in tekst
    # Beide weg: geen "nog ongeveer -0 min".
    tekst = render(msg, {BATT: "87"})
    assert "nog ongeveer" not in tekst and "batterij 87%" in tekst


# ---------------------------------------------------------------- bijna leeg
def test_bijna_leeg():
    tpl = _trigger_tpl("ups_bijna_leeg")
    gevallen = [
        ({STATUS: "OB DISCHRG", REST_NUT: "3600"}, "False"),
        ({STATUS: "OB DISCHRG", REST_NUT: "601"}, "False"),
        ({STATUS: "OB DISCHRG", REST_NUT: "600"}, "True"),
        ({STATUS: "OB DISCHRG", REST_NUT: "120.5"}, "True"),
        ({STATUS: "OB LB DISCHRG", REST_NUT: "3600"}, "True"),
        # Op net nooit, ook niet met een rare lage schatting of LB.
        ({STATUS: "OL CHRG", REST_NUT: "100"}, "False"),
        ({STATUS: "OL LB", REST_NUT: "100"}, "False"),
        # Geen NUT-resttijd: UniFi telt.
        ({STATUS: "OB DISCHRG", REST_NUT: "unavailable", REST_UNIFI: "300"}, "True"),
        # Geen enkele resttijd: alleen LB beslist.
        ({STATUS: "OB DISCHRG"}, "False"),
    ]
    for waarden, verwacht in gevallen:
        assert render(tpl, waarden) == verwacht, waarden


def test_bijna_leeg_is_critical_naar_volwassenen():
    actie = A["ups_bijna_leeg"]["actions"][0]
    assert actie["action"] == "script.notify_critical"
    assert actie["data"]["doelgroep"] == "notify.mobile_devices_adults"
    tekst = render(actie["data"]["bericht"], {REST_NUT: "480"})
    assert "nog ongeveer 8 min" in tekst and "Home Assistant" in tekst


# -------------------------------------------------------------- stroom terug
def _stroom_terug(oud, nieuw, laatst_op_batterij):
    conds = A["ups_stroom_terug"]["conditions"]
    trig = {"from_state": _State(oud) if oud is not None else None, "to_state": _State(nieuw)}
    attrs = {("automation.ups_op_batterij", "last_triggered"): laatst_op_batterij}
    return all(render(c["value_template"], attrs=attrs, trigger=trig) == "True" for c in conds)


def test_stroom_terug_alleen_na_echte_uitval():
    net_gemeld = NU - timedelta(minutes=20)
    assert _stroom_terug("OB DISCHRG", "OL CHRG", net_gemeld)
    # Zelftest: wel OB -> OL, maar nooit een "op batterij"-melding.
    assert not _stroom_terug("OB DISCHRG", "OL CHRG", None)
    # Oude melding van vorige week telt niet.
    assert not _stroom_terug("OB DISCHRG", "OL CHRG", NU - timedelta(days=7))
    # Geen overgang van batterij naar net.
    assert not _stroom_terug("OL", "OL CHRG", net_gemeld)
    assert not _stroom_terug("OB DISCHRG", "OB LB DISCHRG", net_gemeld)
    assert not _stroom_terug("OB DISCHRG", "unavailable", net_gemeld)
    assert not _stroom_terug(None, "OL CHRG", net_gemeld)


# ------------------------------------------------- opgestart na stroomuitval
def test_opgestart_na_uitval_alleen_als_bijna_leeg_kort_geleden():
    acties = A["ups_opgestart_na_uitval"]["actions"]
    cond = next(x for x in acties if x.get("condition") == "template")["value_template"]
    sleutel = ("automation.ups_batterij_bijna_leeg", "last_triggered")
    assert render(cond, attrs={sleutel: NU - timedelta(minutes=40)}) == "True"
    assert render(cond, attrs={sleutel: NU - timedelta(days=2)}) == "False"
    assert render(cond, attrs={sleutel: None}) == "False"
    assert A["ups_opgestart_na_uitval"]["triggers"][0] == {"trigger": "homeassistant", "event": "start"}


# --------------------------------------------------------------- onbereikbaar
def _onbereikbaar(staat, sinds_min, laatst=None):
    c1, c2 = (c["value_template"] for c in A["ups_onbereikbaar"]["conditions"])
    obj = {STATUS: _State(staat, NU - timedelta(minutes=sinds_min))} if staat is not None else {}
    this = {"attributes": {"last_triggered": laatst}}
    return render(c1, objecten=obj) == "True" and render(c2, this=this) == "True"


def test_onbereikbaar():
    assert _onbereikbaar("unavailable", 11)
    assert _onbereikbaar("unknown", 30)
    assert _onbereikbaar(None, 0)  # entiteit bestaat niet (integratie weg)
    assert not _onbereikbaar("unavailable", 5)
    assert not _onbereikbaar("OL CHRG", 60)
    assert not _onbereikbaar("unavailable", 30, laatst=NU - timedelta(hours=1))
    assert _onbereikbaar("unavailable", 30, laatst=NU - timedelta(hours=7))


def test_onbereikbaar_ook_na_herstart_zonder_overgang():
    soorten = {t["trigger"] for t in A["ups_onbereikbaar"]["triggers"]}
    assert soorten == {"state", "time_pattern"}


# ----------------------------------------------------------- batterij vervangen
def test_batterij_vervangen():
    tpl = _trigger_tpl("ups_batterij_vervangen")
    assert render(tpl, {STATUS: "OL RB"}) == "True"
    assert render(tpl, {STATUS: "OL CHRG"}) == "False"
    assert render(tpl, {STATUS: "OL RBX"}) == "False"


# -------------------------------------------------------------------- algemeen
def test_alle_meldingen_naar_volwassenen_en_unieke_ids():
    assert len(A) == len(PKG["automation"]) == 6
    for aid, a in A.items():
        assert a["mode"] == "single" and a["max_exceeded"] == "silent", aid
        acties = [x for x in a["actions"] if "action" in x]
        assert acties, aid
        for x in acties:
            doel = x["action"] if x["action"].startswith("notify.") else x["data"]["doelgroep"]
            assert doel == "notify.mobile_devices_adults", aid


def test_alleen_bestaande_entiteiten():
    """De entity-id's van de NUT-integratie zijn ongelijk (met en zonder 'garage_'). Deze lijst
    komt uit de entity registry van 14-12-2026; een typfout zou een melding stil laten zwijgen."""
    bekend = {
        STATUS, BATT, REST_NUT, REST_UNIFI,
        "sensor.garage_ups2ugarage_status",
        "sensor.ups2ugarage_resultaat_zelftest",
    }
    import re
    gebruikt = set(re.findall(r"sensor\.[a-z0-9_]+", yaml.dump(PKG["automation"], width=10_000)))
    assert gebruikt <= bekend, gebruikt - bekend


def _slug(tekst):
    """Zoals HA een entity-id uit een naam maakt (slugify): kleine letters, rest wordt '_'."""
    import re
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]", "_", tekst.lower())).strip("_")


def test_verwijzingen_naar_automatiseringen_bestaan():
    """HA maakt de entity-id van een automatisering uit de ALIAS, niet uit het id. Op 14-12-2026
    verwees "weer opgestart" naar automation.ups_bijna_leeg, terwijl die in HA
    automation.ups_batterij_bijna_leeg heet: de melding zou nooit zijn gekomen."""
    import re
    bestaand = {"automation." + _slug(a["alias"]) for a in PKG["automation"]}
    assert "automation.ups_batterij_bijna_leeg" in bestaand  # zoals het in HA staat
    gebruikt = set(re.findall(r"automation\.[a-z0-9_]+", yaml.dump(PKG["automation"], width=10_000)))
    assert gebruikt and gebruikt <= bestaand, gebruikt - bestaand


def test_live_sensoren_bestaan():
    """Op 30-12-2026 kregen de UniFi-sensoren andere namen (sensor.ups_2u_* werd
    sensor.garage_ups_2u_garage_*); de reserve voor de resttijd viel daardoor stil weg."""
    import json
    import re
    with open(PAKKET, encoding="utf-8") as fh:
        tekst = fh.read()
    assert "sensor.ups_2u_" not in tekst
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        return
    with open(pad, encoding="utf-8") as fh:
        live = {e["entity_id"] for e in json.load(fh)}
    gebruikt = set(re.findall(r"sensor\.[a-z0-9_]*ups_?2u[a-z0-9_]*", tekst))
    assert {STATUS, REST_NUT, REST_UNIFI, BATT} <= gebruikt
    assert gebruikt <= live, gebruikt - live
