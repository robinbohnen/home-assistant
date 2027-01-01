"""Offline test van het Server-dashboard (dashboards/server.yaml), 6 november 2026.

Draaien:  .venv/bin/python tests/test_server_dashboard.py      (nodig: pyyaml, jinja2 en node)

Bewaakt wordt:
1. het dashboard is ingehaakt in configuration.yaml (YAML-modus, url met
   streepje, alleen beheerders) en het bestand bestaat;
2. de ventileerknoppen roepen het handbedieningsscript aan met `stand: aan`
   en een aantal uren dat het script accepteert, en "Auto" het script dat
   de automatisering terugzet; alle helpers die het dashboard leest bestaan;
3. het script kiest de juiste kant: `aan`/`uit` expliciet, zonder `stand`
   omklappen zoals de knop op het overzicht altijd deed (Jinja gerenderd);
4. het script begrenst `uren` zelf (0,5-12): de selector geldt alleen in de UI;
5. de JS van elk paneel, in node gedraaid met nagebootste `states`: kleuren
   en oordelen bij normaal, warm, kritiek en weggevallen sensoren, en tekst
   uit een state wordt ge-escaped voor hij de HTML in gaat;
6. (7 november 2026) het NAS-paneel op de UNAS-integratie: opslag in TB ongeacht
   de eenheid, RAID-, schijf- en temperatuurproblemen in de badge, probleemregels
   alleen bij een probleem, en de back-uptaken van de NAS als chips;
7. het hele dashboard tegen een live /api/states-dump als die in
   /tmp/states.json staat (overgeslagen als het bestand er niet is);
8. (7 november 2026) de compacte opbouw die het dashboard op één scherm houdt:
   Ventileren in het rackpaneel, lage grafieken, detailregels in twee kolommen;
9. (7 november 2026) elke temperatuur opent een pop-up met grafieken over 4 en
   24 uur: elke gebruikte hash heeft een pop-up, elke pop-up dezelfde reeksen
   in beide grafieken, en (live) elke schijf van de NAS staat erin.
10. (14 november 2026) het gastenpaneel vindt zelf elke Proxmox-gast: een
   nieuwe VM of container verschijnt met naam (apparaat, friendly_name of
   entity-id) en VM/CT-nummer, achter de handlijst en op nummer; een gast uit
   de handlijst die niet meer bestaat valt weg in plaats van "uit" te tellen;
   `negeren` werkt, de host zelf telt niet mee, en ontdekte namen worden
   ge-escaped.
11. (14 december 2026) het UPS-paneel: oordeel uit de NUT-statuscodes (op net,
   op batterij, bijna leeg, vervangen, overbelast), kleur van het batterij-
   niveau, restduur en batterij via UniFi als NUT ze niet heeft, een alarm
   alleen als er een is, en tekst uit NUT wordt ge-escaped.
"""
import json
import os
import re
import subprocess
import tempfile
import time

import jinja2
import yaml

# Lokale werkmap voor node: vanaf de SMB-share duurt het opstarten 8-15 s (zie sv_render.py).
NODE_CWD = tempfile.gettempdir()

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DASHBOARD = os.path.join(CONFIG, "dashboards", "server.yaml")
CONFIGURATION = os.path.join(CONFIG, "configuration.yaml")
VENTILATIE = os.path.join(CONFIG, "packages", "9 - Other", "Ventilation.yaml")


class HALoader(yaml.SafeLoader):
    """SafeLoader die HA-tags als !include en !secret negeert."""


HALoader.add_multi_constructor("!", lambda loader, suffix, node: None)


def laad(pad):
    with open(pad, encoding="utf-8") as f:
        return yaml.load(f, Loader=HALoader)


DOC = laad(DASHBOARD)
PAKKET = laad(VENTILATIE)["ventilation_cooling_package"]


def kaarten(knoop):
    """Alle kaarten in de boom, ook die in stacks, mod-cards en grids."""
    if isinstance(knoop, dict):
        if "type" in knoop:
            yield knoop
        for waarde in knoop.values():
            yield from kaarten(waarde)
    elif isinstance(knoop, list):
        for item in knoop:
            yield from kaarten(item)


ALLE = list(kaarten(DOC["views"]))


def kaart(naam):
    for k in ALLE:
        if (k.get("variables") or {}).get("kaart") == naam:
            return k
    raise AssertionError(f"kaart {naam} niet gevonden")


# ------------------------------------------------------------------ 1. inhaken
def test_dashboard_ingehaakt():
    with open(DASHBOARD, encoding="utf-8") as f:
        assert f.read().count("button_card_templates: !include home/overzicht_templates.yaml") == 1
    db = laad(CONFIGURATION)["lovelace"]["dashboards"]
    assert "server-dashboard" in db
    d = db["server-dashboard"]
    assert d["mode"] == "yaml"
    assert d["filename"] == "dashboards/server.yaml"
    assert d["require_admin"] is True
    for url in db:
        # `lovelace` is de enige uitzondering: dat is het hoofd-dashboard.
        assert url == "lovelace" or "-" in url, f"HA eist een streepje in de url van een dashboard: {url}"


def test_lovelace_yaml_modus_2026_12():
    """Sinds HA 2026.12 is `lovelace: mode: yaml` geschrapt. Staat het er nog,
    dan valt HA stil terug op storage-modus en laden de custom kaarten niet."""
    lv = laad(CONFIGURATION)["lovelace"]
    assert "mode" not in lv, "lovelace: mode is weg sinds 2026.12; gebruik resource_mode + dashboards.lovelace"
    assert lv["resource_mode"] == "yaml"
    # De loader hier maakt van `!include` None; check de verwijzing en het bestand zelf.
    with open(CONFIGURATION, encoding="utf-8") as f:
        assert "  resources: !include dashboards/resources.yaml\n" in f.read()
    assert laad(os.path.join(CONFIG, "dashboards/resources.yaml")), "resources.yaml is leeg"
    hoofd = lv["dashboards"]["lovelace"]
    assert hoofd["mode"] == "yaml"
    assert hoofd["filename"] == "ui-lovelace.yaml"
    assert hoofd.get("title"), "HA eist een title per YAML-dashboard"
    for url, d in lv["dashboards"].items():
        assert d.get("title"), f"dashboard {url} mist een title"
        assert os.path.isfile(os.path.join(CONFIG, d["filename"])), f"{d['filename']} bestaat niet"


# ------------------------------------------------------- 2. knoppen en helpers
def knoppen():
    return [k for k in ALLE if (k.get("tap_action") or {}).get("action") == "perform-action"]


def test_ventileerknoppen():
    script = PAKKET["script"]["ventilation_serverrack_handbediening"]
    veld = script["fields"]["uren"]["selector"]["number"]
    uren = []
    for k in knoppen():
        actie = k["tap_action"]
        naam = actie["perform_action"].split(".", 1)[1]
        assert naam in PAKKET["script"], f"onbekend script {naam}"
        if naam == "ventilation_serverrack_handbediening":
            assert actie["data"]["stand"] == "aan", "een tweede tik mag de ventilatoren niet uitzetten"
            u = actie["data"]["uren"]
            assert veld["min"] <= u <= veld["max"], f"{u} uur valt buiten het script"
            uren.append(u)
    assert uren == [1, 2, 4, 8]
    assert any(k["tap_action"]["perform_action"] == "script.ventilation_serverrack_automatisch" for k in knoppen())
    # restart: een nieuwe keuze terwijl het script nog loopt mag niet stil wegvallen.
    assert script["mode"] == "restart"
    assert script["fields"]["stand"]["default"] == "wissel"


def test_helpers_bestaan():
    with open(DASHBOARD, encoding="utf-8") as f:
        tekst = f.read()
    for domein in ("input_number", "input_datetime"):
        for naam in set(re.findall(rf"{domein}\.([a-z0-9_]+)", tekst)):
            assert naam in PAKKET[domein], f"{domein}.{naam} bestaat niet in Ventilation.yaml"


# --------------------------------------------------------------- 3. het script
def nieuwe_stand(stand, schakelaar):
    script = PAKKET["script"]["ventilation_serverrack_handbediening"]
    sjabloon = next(s for s in script["sequence"] if "variables" in s)["variables"]["nieuw"]
    env = jinja2.Environment()
    ctx = {"is_state": lambda e, s: schakelaar == s}
    if stand is not None:
        ctx["stand"] = stand
    return env.from_string(sjabloon).render(**ctx)


def test_script_stand():
    for schakelaar in ("on", "off"):
        assert nieuwe_stand("aan", schakelaar) == "on"
        assert nieuwe_stand("uit", schakelaar) == "off"
        assert nieuwe_stand("AAN", schakelaar) == "on"
    # Zonder stand (de knop op het overzicht) en met `wissel`: omklappen.
    assert nieuwe_stand(None, "on") == "off"
    assert nieuwe_stand(None, "off") == "on"
    assert nieuwe_stand("wissel", "on") == "off"


def duur(uren):
    script = PAKKET["script"]["ventilation_serverrack_handbediening"]
    sjabloon = next(s for s in script["sequence"] if "variables" in s)["variables"]["duur"]
    ctx = {} if uren is None else {"uren": uren}
    return float(jinja2.Environment().from_string(sjabloon).render(**ctx))


def test_script_duur_begrensd():
    # Via de API gelden de selectorgrenzen niet: het script klemt zelf.
    assert duur(None) == 2
    assert duur(4) == 4
    assert duur(1000) == 12
    assert duur(0) == 0.5
    assert duur("onzin") == 2


# ------------------------------------------------------------ 4. JS in node
def js(naam):
    x = kaart(naam)["custom_fields"]["x"].strip()
    assert x.startswith("[[[") and x.endswith("]]]")
    return x[3:-3]


def render(naam, states, entity_id=None, hass=None):
    k = kaart(naam)
    entity_id = entity_id or k.get("entity")
    # De states gaan via stdin: met een volledige /api/states-dump als invoer
    # wordt een opdrachtregel te lang.
    prog = (
        "const states = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "const variables = %s; const entity = states[%s];"
        "%s"
        "const out = (function(){ %s })(); process.stdout.write(out);"
        % (json.dumps(k.get("variables") or {}), json.dumps(entity_id),
           "" if hass is None else "const hass = %s;" % json.dumps(hass), js(naam))
    )
    r = subprocess.run(["node", "-e", prog], cwd=NODE_CWD, input=json.dumps(states),
                       capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    return r.stdout


def st(state, **attrs):
    return {"state": str(state), "attributes": attrs}


ZIGBEE = "sensor.garage_serverrack_temperatuur_temperature"
SUPERLINK = "sensor.garage_usl_environmental_serverrack_temperatuur"
RACK = {
    "sensor.serverrack_temperatuur": st(27.3),
    ZIGBEE: st(27.3),
    SUPERLINK: st(26.14),
    "sensor.garage_serverrack_temperatuur_humidity": st(35),
    "sensor.garage_garage_temperatuur_temperatuur": st(20.2),
    "sensor.ventilatie_serverrack_temp_verandering_1u": st(-0.6),
    "switch.garage_garage_stopcontact_serverrack_ventilatoren": st("off"),
    "input_number.ventilation_serverrack_warm_threshold": st(28),
    "input_number.ventilation_serverrack_critical_threshold": st(35),
}


def test_rack():
    h = render("rack", RACK)
    assert "koel genoeg" in h and "27,3°" in h and "var(--ov-ok)" in h
    assert "−0,6 °C" in h and "20,2 °C" in h
    h = render("rack", {**RACK, "sensor.serverrack_temperatuur": st(29.1)})
    assert ">warm<" in h and "var(--ov-warn)" in h
    h = render("rack", {**RACK, "sensor.serverrack_temperatuur": st(36)})
    assert "kritiek</span>" in h
    h = render("rack", {**RACK, "sensor.serverrack_temperatuur": st("unavailable")})
    assert "geen meting" in h
    # Helper even weg (reload): terugvallen op de standaarddrempels.
    h = render("rack", {**RACK, "input_number.ventilation_serverrack_warm_threshold": st("unavailable")})
    assert "warm 32°" in h
    h = render("rack", {**RACK, "switch.garage_garage_stopcontact_serverrack_ventilatoren": st("on")})
    assert "draaien" in h


def test_rack_toont_beide_sensoren():
    # 01-01-2027: beide los zichtbaar; het grote getal blijft de warmste.
    h = render("rack", RACK)
    regel = h[h.index("Zigbee · SuperLink"):h.index(">Garage<")]
    assert "27,3°" in regel and "26,1°" in regel and regel.index("27,3°") < regel.index("26,1°")
    assert "weg" not in regel
    for sensor, blijft in ((ZIGBEE, "26,1°"), (SUPERLINK, "27,3°")):
        h = render("rack", {**RACK, sensor: st("unavailable")})
        regel = h[h.index("Zigbee · SuperLink"):h.index(">Garage<")]
        assert regel.count(">weg<") == 1 and blijft in regel and "NaN" not in h
        assert "koel genoeg" in h
    zonder = {k: v for k, v in RACK.items() if k not in (ZIGBEE, SUPERLINK)}
    assert render("rack", zonder).count(">weg<") == 2
    assert {ZIGBEE, SUPERLINK} <= set(kaart("rack")["triggers_update"])
    # De stip heeft de kleur van de lijn, in het paneel en in de pop-up.
    grafiek = next(k for k in ALLE if k.get("type") == "custom:apexcharts-card"
                   and any(s["entity"] == ZIGBEE for s in k["series"]) and k["graph_span"] == "24h")
    for series in (grafiek["series"], popups()["#temp-rack"]["cards"][0]["series"]):
        kleur = {s["entity"]: s["color"] for s in series}
        assert kleur[ZIGBEE] == "var(--ov-warn)" and kleur[SUPERLINK] == "var(--ov-accent)"
        assert len(set(kleur.values())) == len(kleur)


def test_ventileren():
    nu = time.time()
    basis = {
        "switch.garage_garage_stopcontact_serverrack_ventilatoren": st("on"),
        "input_datetime.ventilation_serverrack_handbediening_tot": st("x", timestamp=nu + 80 * 60),
        "input_datetime.ventilation_serverrack_lockout_until": st("x", timestamp=nu - 60),
    }
    h = render("ventileren", basis)
    assert "Handmatig aan tot" in h and "nog 1 u 20 min" in h and ">aan<" in h
    h = render("ventileren", {**basis,
        "switch.garage_garage_stopcontact_serverrack_ventilatoren": st("off"),
        "input_datetime.ventilation_serverrack_handbediening_tot": st("x", timestamp=nu - 60),
        "input_datetime.ventilation_serverrack_lockout_until": st("x", timestamp=nu + 3600)})
    assert "Blazen hielp niet meer" in h and ">uit<" in h
    h = render("ventileren", {**basis, "input_datetime.ventilation_serverrack_handbediening_tot": st("x", timestamp=nu - 60)})
    assert h.count("Automatisch:") == 1
    h = render("ventileren", {**basis, "switch.garage_garage_stopcontact_serverrack_ventilatoren": st("unavailable")})
    assert "geen verbinding" in h


NUC = {
    "sensor.proxmox_nuc_intel_cpu_temperatuur": st(62),
    "sensor.proxmox_nuc_intel_nvme_temperatuur": st(48),
    "sensor.proxmox_nuc_intel_cpu_verbruik": st(9),
    "sensor.node_intel_cpu_used": st(23.4),
    "sensor.node_intel_memory_used_percentage": st(71.3),
    "sensor.node_intel_status": st("online"),
}


def test_nuc():
    h = render("nuc", NUC)
    assert "in orde" in h and "62°" in h and "9 W" in h and "71%" in h
    h = render("nuc", {**NUC, "sensor.proxmox_nuc_intel_cpu_temperatuur": st(90)})
    assert ">warm<" in h
    h = render("nuc", {**NUC, "sensor.proxmox_nuc_intel_cpu_temperatuur": st(93)})
    assert "kritiek heet" in h
    # expire_after: na vijf minuten stilte is de sensor unavailable.
    h = render("nuc", {**NUC, "sensor.proxmox_nuc_intel_cpu_temperatuur": st("unavailable")})
    assert "stuurt niets" in h
    h = render("nuc", {**NUC, "sensor.node_intel_status": st("offline")})
    assert "Proxmox offline" in h


def test_nuc_details():
    s = {
        "sensor.node_intel_disk_used": st(33.0), "sensor.node_intel_disk_total": st(100.9),
        "sensor.node_intel_memory_used": st(47.8), "sensor.node_intel_memory_total": st(67.1),
        "sensor.proxmox_nuc_intel_load_average": st(6.9),
        "sensor.proxmox_nuc_intel_throttle_vandaag": st(10, last_period="0"),
        "sensor.node_intel_io_delay": st(0.5), "sensor.node_intel_swap_used": st(49.5),
        "sensor.node_intel_virtual_machines_running": st(8), "sensor.node_intel_containers_running": st(6),
        "sensor.proxmox_nuc_intel_uptime": st(188155),
        "sensor.node_intel_failed_tasks": st(0),
        "binary_sensor.node_intel_backup_running": st("off"),
        "sensor.node_intel_version": st("9.2.26"), "update.proxmox_ve_update": st("off"),
    }
    h = render("nuc_details", s)
    assert "33 van 101 GB" in h and "6,9 op 8 threads" in h
    assert "10× vandaag" in h and "2 d 4 u" in h and "8 VM's · 6 containers" in h
    assert "Mislukte taken" not in h and "update klaar" not in h
    h = render("nuc_details", {**s, "sensor.node_intel_failed_tasks": st(2), "update.proxmox_ve_update": st("on"),
                                "sensor.proxmox_nuc_intel_throttle_vandaag": st(0, last_period="0")})
    assert "Mislukte taken" in h and "update klaar" in h and "niet sinds gisteren" in h



def test_nuc_details_throttle_per_dag():
    """07-12-2026: de kaart toonde de kale kernelteller ("74.348× sinds opstart",
    dagen oranje na één hete middag). Nu per dag uit de utility_meter."""
    T = "sensor.proxmox_nuc_intel02_throttle_"
    def regel(**states):
        h = render("nuc_details_intel02", states)
        i = h.find("Teruggeklokt")
        return h[i:i + 400] if i >= 0 else None
    # Vandaag teruggeklokt: aantal, oranje.
    r = regel(**{T + "vandaag": st(4599, last_period="804")})
    assert "4.599× vandaag" in r and "var(--ov-warn)" in r
    # Vandaag niets, gisteren wel: gisteren tonen, niet oranje.
    r = regel(**{T + "vandaag": st(0, last_period="804")})
    assert "gisteren 804×" in r and "var(--ov-warn)" not in r
    # Net na een HA-herstart heeft de meter nog geen last_period.
    r = regel(**{T + "vandaag": st(0)})
    assert "niet sinds gisteren" in r
    # De kale teller sinds opstart telt niet meer mee, hoe hoog ook.
    assert regel(**{T + "events": st(74348)}) is None
    # Meter (nog) zonder waarde: geen regel, geen "NaN".
    assert regel(**{T + "vandaag": st("unavailable")}) is None


# ------------------------------------------------- intel02 (03-12-2026)
# De tweede Proxmox-host gebruikt dezelfde JS als de eerste (YAML-ankers
# &nuc_js / &nuc_details_js); alleen de variabelen verschillen. Bewaakt hier:
# dat de JS echt gedeeld is, dat er geen entity-id van de eerste host in de
# gedeelde JS staat (dan zou intel02 stil de cijfers van intel tonen), en
# dat de tweede kaart werkelijk zijn eigen sensoren leest.
P2 = {
    "sensor.proxmox_nuc_intel02_cpu_temperatuur": st(41),
    "sensor.proxmox_nuc_intel02_nvme_temperatuur": st(29),
    "sensor.proxmox_nuc_intel02_cpu_verbruik": st(6),
    "sensor.node_intel02_cpu_used": st(3.2),
    "sensor.node_intel02_memory_used_percentage": st(12.6),
    "sensor.node_intel02_status": st("online"),
}


def test_nuc_js_gedeeld_en_generiek():
    for een, twee in (("nuc", "nuc_intel02"), ("nuc_details", "nuc_details_intel02")):
        assert js(een) == js(twee), f"{twee} heeft eigen JS; hoort het anker van {een} te gebruiken"
        assert "intel" not in js(een), f"{een}: entity-id van een host in de gedeelde JS"
        v1, v2 = kaart(een)["variables"], kaart(twee)["variables"]
        assert v1["n"] != v2["n"] and v1["t"] != v2["t"]
    # Elke sensor in triggers_update hoort bij de eigen host van de kaart.
    # Ook andersom: de prefixen lijken op elkaar (node_intel_ / node_intel02_).
    for naam in ("nuc", "nuc_details", "nuc_intel02", "nuc_details_intel02"):
        k = kaart(naam)
        t, n = k["variables"]["t"], k["variables"]["n"]
        for e in k["triggers_update"]:
            eigen = (e.startswith((t, n)) or e == "binary_sensor." + n[len("sensor."):] + "backup_running"
                     or e == k["variables"].get("update"))
            assert eigen, f"{naam}: {e} hoort niet bij deze host"


def test_intel02():
    # Alle intel-sensoren ook aanwezig, met andere waarden: de kaart moet die negeren.
    andere = {k.replace("intel02", "intel"): st(99) for k in P2}
    h = render("nuc_intel02", {**andere, **P2})
    assert "NUC 12 · INTEL02" in h and "41°" in h and "29°" in h and "6 W" in h and "13%" in h
    assert "99" not in h and "kritiek heet" not in h and "in orde" in h
    h = render("nuc_intel02", {**P2, "sensor.node_intel02_status": st("offline")})
    assert "Proxmox offline" in h
    # Script op de host gestopt -> na expire_after (300 s) unavailable.
    h = render("nuc_intel02", {**P2, "sensor.proxmox_nuc_intel02_cpu_temperatuur": st("unavailable")})
    assert "stuurt niets" in h


def test_intel02_details():
    s = {
        "sensor.node_intel02_disk_used": st(4.5), "sensor.node_intel02_disk_total": st(100.9),
        "sensor.node_intel02_memory_used": st(2.5), "sensor.node_intel02_memory_total": st(67.0),
        "sensor.proxmox_nuc_intel02_load_average": st(17.2),
        "sensor.proxmox_nuc_intel02_throttle_vandaag": st(0, last_period="0"),
        "sensor.node_intel02_virtual_machines_running": st(0), "sensor.node_intel02_containers_running": st(0),
        "sensor.node_intel02_version": st("9.3.1"),
        "binary_sensor.node_intel02_backup_running": st("on"),
        # De update van de HACS-integratie hoort bij intel en niet hier.
        "update.proxmox_ve_update": st("on"),
    }
    h = render("nuc_details_intel02", s)
    assert "5 van 101 GB" in h and "17,2 op 16 threads" in h and "0 VM's · 0 containers" in h
    assert "9.3.1" in h and "update klaar" not in h and "loopt nu" in h and "niet sinds gisteren" in h


U = "sensor.garage_unas_garage_"


def nas_states():
    """De UNAS zoals hij op 7 november 2026 live stond (UNAS-integratie)."""
    s = {
        "device_tracker.unas_pro_8": st("home"),
        U + "storage_pool_1_size": st(23.983, unit_of_measurement="TB"),
        U + "storage_pool_1_used": st(1.116, unit_of_measurement="TB"),
        U + "storage_pool_1_available": st(22.867, unit_of_measurement="TB"),
        U + "storage_pool_1_usage": st(5),
        U + "storage_pool_1_status": st("fullyOperational"),
        U + "storage_pool_1_raid_level": st("raid6"),
        U + "cpu_temperature": st(68), U + "cpu_usage": st(11),
        U + "memory_usage": st(14.5), U + "memory_used": st(2.296875), U + "memory_total": st(15.861328125),
        U + "fan_speed_percent": st(24), "select.garage_unas_garage_fan_mode": st("UNAS Managed"),
        U + "disk_read": st(9.09, unit_of_measurement="MB/s"), U + "disk_write": st(29.22, unit_of_measurement="MB/s"),
        U + "smb_connections": st(14), U + "nfs_mounts": st(2),
        U + "uptime": st(time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - (1 * 86400 + 5 * 3600 + 60)))),
        U + "unifi_os_version": st("6.0.11"), U + "unifi_drive_version": st("4.4.30"),
        "update.unifi_unas": st("off"),
        "binary_sensor.immich_nas": st("on"),
        "binary_sensor.garage_unas_garage_monitor_service": st("on"),
        "binary_sensor.garage_unas_garage_fan_control_service": st("on"),
        U + "share_media_usage": st(0.49296, unit_of_measurement="TB", friendly_name="UNAS Garage Share: Media Usage"),
        U + "share_media_quota": st(5000, unit_of_measurement="GB"),
        U + "share_data_usage": st(0.0187, unit_of_measurement="TB", friendly_name="UNAS Garage Share: Data Usage"),
        U + "share_data_quota": st("Unlimited"),
    }
    for i in range(1, 5):
        s[U + f"hdd_{i}_temperature"] = st(38 + i % 2)
        s[U + f"hdd_{i}_status"] = st("Optimal")
        s[U + f"hdd_{i}_bad_sectors"] = st(0)
        s[U + f"hdd_{i}_total_size"] = st(12.0, unit_of_measurement="TB")
    return s


def test_nas():
    s = nas_states()
    h = render("nas", s)
    assert ">in orde<" in h and "23" in h and "TB vrij" in h
    assert "RAID 6" in h and "gezond" in h and "1,1 TB gebruikt · 5%" in h and "van 24,0 TB" in h
    assert "68°" in h and "11% belast" in h and "2,3 van 16 GB" in h and "automatisch" in h
    assert "4 van 8 vakken" in h and h.count("12 TB") == 4 and h.count("border:1px dashed") == 4
    assert "↓ 9,1 · ↑ 29 MB/s" in h and "14 SMB · 2 NFS" in h and "1 d 5 u" in h and "6.0.11 · Drive 4.4.30" in h
    # Probleemregels staan er alleen als er een probleem is.
    for niet in ("Gekoppeld aan Immich", "Monitorscript", "Share ", "UNAS-integratie"):
        assert niet not in h, niet


def test_nas_problemen():
    s = nas_states()
    h = render("nas", {**s, "device_tracker.unas_pro_8": st("not_home")})
    assert ">onbereikbaar<" in h
    h = render("nas", {**s, U + "storage_pool_1_status": st("degraded")})
    assert ">RAID degraded<" in h and "var(--ov-bad)\">degraded" in h
    h = render("nas", {**s, U + "storage_pool_1_status": st("rebuilding")})
    assert "var(--ov-warn)" in h and "RAID rebuilding" in h
    h = render("nas", {**s, U + "hdd_3_status": st("Failed")})
    assert "schijf 3 Failed" in h
    h = render("nas", {**s, U + "hdd_2_bad_sectors": st(8)})
    assert "schijf 2: 8 slechte sectoren" in h
    h = render("nas", {**s, U + "hdd_1_temperature": st(51), U + "cpu_temperature": st(85)})
    assert "2 meldingen" in h and "var(--ov-bad)\">51°" in h and "var(--ov-warn)\">85°" in h
    # Bijna vol: 92% kleurt de balk en het getal rood.
    h = render("nas", {**s, U + "storage_pool_1_used": st(22.1), U + "storage_pool_1_available": st(1.88)})
    assert "92% vol" in h and "1,9" in h
    # Share boven 90% van zijn quota: regel erbij. Unlimited telt nooit.
    h = render("nas", {**s, U + "share_media_usage": st(4.7, unit_of_measurement="TB", friendly_name="UNAS Garage Share: Media Usage")})
    assert "Share Media" in h and "94% van quota" in h and "share vol" in h
    h = render("nas", {**s, "binary_sensor.immich_nas": st("off"), "binary_sensor.garage_unas_garage_monitor_service": st("off")})
    assert "Gekoppeld aan Immich" in h and "Monitorscript" in h and "2 meldingen" in h
    h = render("nas", {**s, "update.unifi_unas": st("on")})
    assert "UNAS-integratie" in h and ">in orde<" in h, "een integratie-update is geen probleem van de NAS"


def test_nas_zonder_integratie():
    # Integratie weg of nog aan het opstarten: geen exceptions, wel een melding.
    h = render("nas", {"device_tracker.unas_pro_8": st("home")})
    assert "geen data" in h and "SCHIJVEN" not in h and "—" in h
    s = {k: st("unavailable") for k in nas_states()}
    s["device_tracker.unas_pro_8"] = st("home")
    h = render("nas", s)
    assert "geen data" in h


def test_nas_eenheden():
    # Kiest de integratie GB of TiB, dan blijft het paneel in TB rekenen.
    s = {**nas_states(),
         U + "storage_pool_1_size": st(23983, unit_of_measurement="GB"),
         U + "storage_pool_1_used": st(1116, unit_of_measurement="GB"),
         U + "storage_pool_1_available": st(20.8, unit_of_measurement="TiB")}
    h = render("nas", s)
    assert "van 24,0 TB" in h and "1,1 TB gebruikt" in h and ">23<" in h


def test_gasten():
    s = {}
    for g in kaart("gasten")["variables"]["gasten"]:
        s[f"sensor.{g['p']}_status"] = st("running")
        s[f"sensor.{g['p']}_cpu_used"] = st(3.2)
        s[f"sensor.{g['p']}_memory_used_percentage"] = st(96)
        s[f"sensor.{g['p']}_disk_used_percentage"] = st(40)
    h = render("gasten", s)
    assert "alles draait" in h and h.count("var(--ov-ok)\"></span>") == len(kaart("gasten")["variables"]["gasten"])
    # Geheugen kleurt nooit (paginacache, zie de kop van het dashboard).
    assert "96%" in h and "var(--ov-warn)\">96%" not in h and "var(--ov-bad)\">96%" not in h
    h = render("gasten", {**s, "sensor.qemu_windows_107_status": st("stopped"),
                          "sensor.qemu_tools_110_disk_used_percentage": st(97)})
    assert "1 uit" in h and "· stopped" in h and "var(--ov-bad)\">97%" in h


def _gast(p, status="running", **attrs):
    return {f"sensor.{p}_status": st(status, **attrs), f"sensor.{p}_cpu_used": st(2),
            f"sensor.{p}_memory_used_percentage": st(50), f"sensor.{p}_disk_used_percentage": st(30)}


def _bekend():
    s = {}
    for g in kaart("gasten")["variables"]["gasten"]:
        s.update(_gast(g["p"]))
    return s


def test_gasten_nieuwe_gast_verschijnt_vanzelf():
    s = {**_bekend(),
         **_gast("lxc_immich_112", friendly_name="immich Status"),
         **_gast("qemu_docker_host_109"),
         "sensor.node_intel_status": st("online")}
    h = render("gasten", s)
    assert ">immich<" in h and "CT 112" in h, h
    # Zonder friendly_name: naam uit de entity-id, underscores als streepje.
    assert ">docker-host<" in h and "VM 109" in h, h
    # De host zelf (sensor.node_intel_status) is geen gast: het aantal
    # groene stippen hieronder is precies handlijst + 2.
    # Achter de handlijst (laatste: windows), en onderling op nummer.
    assert h.index("VM 107") < h.index("VM 109") < h.index("CT 112"), h
    n = len(kaart("gasten")["variables"]["gasten"]) + 2
    assert "alles draait" in h and h.count("var(--ov-ok)\"></span>") == n


def test_gasten_naam_van_het_apparaat():
    s = {**_bekend(), **_gast("qemu_oud_115", friendly_name="oud Status")}
    hass = {"entities": {"sensor.qemu_oud_115_status": {"device_id": "d1"}},
            "devices": {"d1": {"name": "home-assistant-dev", "name_by_user": None}}}
    h = render("gasten", s, hass=hass)
    assert ">home-assistant-dev<" in h and ">oud<" not in h, h
    hass["devices"]["d1"]["name_by_user"] = "HA test"
    assert ">HA test<" in render("gasten", s, hass=hass)


def test_gasten_proxmox_apparaatnaam_opgeschoond():
    # Zo heet het apparaat echt (dashboard, 14-11-2026): "QEMU media (112)".
    s = {**_bekend(), **_gast("qemu_media_112", friendly_name="QEMU media (112) Status")}
    hass = {"entities": {"sensor.qemu_media_112_status": {"device_id": "d"}},
            "devices": {"d": {"name": "QEMU media (112)"}}}
    for h in (render("gasten", s, hass=hass), render("gasten", s)):
        assert ">media<" in h and "VM 112" in h and "QEMU" not in h and "(112)" not in h, h
    # LXC in de apparaatnaam wint van een `qemu_`-entity-id (zoals CT 100).
    s = {**_bekend(), **_gast("qemu_oude_naam_121")}
    hass = {"entities": {"sensor.qemu_oude_naam_121_status": {"device_id": "d"}},
            "devices": {"d": {"name": "LXC grafana (121)"}}}
    h = render("gasten", s, hass=hass)
    assert ">grafana<" in h and "CT 121" in h and "VM 121" not in h, h


def test_gasten_ontdekte_gast_die_uit_staat_telt():
    h = render("gasten", {**_bekend(), **_gast("lxc_test_120", status="stopped")})
    assert "1 uit" in h and "CT 120" in h and "· stopped" in h


def test_gasten_weggehaalde_gast_valt_weg():
    weg = kaart("gasten")["variables"]["gasten"][-1]
    s = {k: v for k, v in _bekend().items() if not k.startswith(f"sensor.{weg['p']}_")}
    h = render("gasten", s)
    assert weg["naam"] not in h and "alles draait" in h, h


def test_gasten_negeren():
    k = kaart("gasten")
    assert k["variables"].get("negeren") == [] or isinstance(k["variables"].get("negeren"), list)
    # Met een prefix in `negeren` verschijnt die gast niet.
    p = "lxc_template_9000"
    k["variables"]["negeren"] = [p]
    try:
        h = render("gasten", {**_bekend(), **_gast(p, status="stopped")})
    finally:
        k["variables"]["negeren"] = []
    assert "9000" not in h and "alles draait" in h, h


def test_gasten_op_nummer_ontdubbeld():
    # 03-12-2026, cluster intel + intel02: het tweede integratie-item meldde
    # dezelfde gasten onder een andere prefix. Zo stonden ze echt in HA.
    s = {**_bekend(),
         **_gast("lxc_zigbee2mqtt_kroon18_slimhuys_nl_100"),       # = qemu_mqtt_100
         **_gast("lxc_npm_kroon18_slimhuys_nl_102"),               # = qemu_scrypted_102
         **_gast("qemu_scanalyse_scanner_kroon18_slimhuys_nl_111"),  # = qemu_nginx_proxy_manager_111
         **_gast("qemu_immich_113"), **_gast("qemu_immich_kopie_113"),
         **_gast("qemu_p2000_103_status_2".replace("_status_2", "")),
         "sensor.qemu_p2000_103_status_2": st("running")}
    h = render("gasten", s)
    for nr in ("CT 100", "CT 102", "VM 111", "VM 113", "VM 103"):
        assert h.count(nr + "<") + h.count(nr + " ·") == 1, (nr, h)
    assert "kroon18-slimhuys" not in h   # namen uit de dubbele prefixen
    n = len(kaart("gasten")["variables"]["gasten"]) + 1   # + immich
    assert h.count("var(--ov-ok)\"></span>") == n, h
    # Bestaat de prefix uit de lijst niet meer, dan verschijnt de gast onder de nieuwe.
    s = {k: v for k, v in s.items() if not k.startswith("sensor.qemu_mqtt_100_")}
    h = render("gasten", s)
    assert "CT 100" in h and ">zigbee2mqtt<" not in h, h
    # Een genegeerd nummer blijft weg, onder welke prefix ook.
    k = kaart("gasten")
    k["variables"]["negeren"] = ["qemu_immich_113"]
    try:
        h = render("gasten", s)
    finally:
        k["variables"]["negeren"] = []
    assert "VM 113" not in h, h


def test_gasten_ontdekte_naam_wordt_ge_escaped():
    kwaad = "<img src=x onerror=alert(1)>"
    h = render("gasten", {**_gast("qemu_x_130", friendly_name=kwaad + " Status")})
    assert "<img" not in h and "&lt;img" in h, h
    hass = {"entities": {"sensor.qemu_x_130_status": {"device_id": "d"}}, "devices": {"d": {"name": kwaad}}}
    h = render("gasten", {**_gast("qemu_x_130")}, hass=hass)
    assert "<img" not in h and "&lt;img" in h, h


def test_gasten_uniek():
    lijst = kaart("gasten")["variables"]["gasten"]
    for veld in ("naam", "id", "p"):
        waarden = [g[veld] for g in lijst]
        assert len(waarden) == len(set(waarden)), f"dubbele {veld}"


def test_backups():
    nu = time.time()
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(t))
    s = {
        "sensor.backup_last_successful_automatic_backup": st(iso(nu - 10 * 3600)),
        "sensor.backup_last_successful_automatic_backup_size": st(6653.2),
        "sensor.backup_next_scheduled_automatic_backup": st(iso(nu + 14 * 3600)),
        "sensor.immich_backup": st("ok"),
        "sensor.immich_backup_leeftijd": st(10.5),
    }
    h = render("backups", s)
    assert ">bij<" in h and "10 uur geleden" in h and "6,5 GB" in h and "Volgende HA-back-up" in h
    h = render("backups", {**s, "sensor.backup_last_successful_automatic_backup": st(iso(nu - 50 * 3600)),
                           "sensor.immich_backup": st("mislukt")})
    assert "2 problemen" in h and "mislukt" in h


def nas_taak(naam, status="succeeded", uur_geleden=10, duur=52, schema="on"):
    b = "sensor.garage_unas_garage_backup_" + naam.lower().replace(" ", "_")
    t = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - uur_geleden * 3600))
    return {
        b + "_status": st(status), b + "_last_run": st(t), b + "_last_run_duration": st(duur),
        b + "_task_name": st(naam),
        "switch." + b[len("sensor."):] + "_schedule_enabled": st(schema),
    }


def test_backups_nas():
    nu = time.time()
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(t))
    basis = {"sensor.backup_last_successful_automatic_backup": st(iso(nu - 3600))}
    taken = {**nas_taak("Data backup"), **nas_taak("Robin backup", duur=3528), **nas_taak("Development Backup", duur=12275, uur_geleden=9)}
    h = render("backups", {**basis, **taken})
    assert ">bij<" in h and "alle 3 gelukt · 9 uur geleden" in h
    assert ">Data<" in h and ">Robin<" in h and ">Development<" in h and "backup<" not in h.lower().replace("back-up", "")
    assert "52 s" in h and "59 min" in h and "3,4 u" in h
    # Mislukt, te oud en schema uit tellen alle drie als probleem.
    h = render("backups", {**basis, **taken, **nas_taak("Data backup", status="failed")})
    assert "1 probleem" in h and "1 van 3 niet gelukt" in h and "failed" in h
    h = render("backups", {**basis, **taken, **nas_taak("Robin backup", uur_geleden=50)})
    assert "1 probleem" in h and "2 dagen geleden" in h
    h = render("backups", {**basis, **taken, **nas_taak("Development Backup", schema="off")})
    assert "1 probleem" in h and "schema uit" in h and "var(--ov-warn)" in h
    h = render("backups", {**basis, **taken, **nas_taak("Data backup", status="running")})
    assert ">bij<" in h and "loopt nu" in h
    # Geen UNAS-taken: geen NAS-regel.
    assert "NAS" not in render("backups", basis)


def test_state_tekst_wordt_ge_escaped():
    kwaad = "<img src=x onerror=alert(1)>"
    h = render("backups", {"sensor.immich_backup": st(kwaad)})
    assert "<img" not in h and "&lt;img" in h
    h = render("nuc_details", {"sensor.node_intel_version": st(kwaad)})
    assert "<img" not in h
    h = render("nuc", {**NUC, "sensor.node_intel_status": st(kwaad)})
    assert "<img" not in h
    h = render("nas", {**nas_states(), U + "storage_pool_1_status": st(kwaad), U + "hdd_1_status": st(kwaad),
                       U + "unifi_os_version": st(kwaad), "select.garage_unas_garage_fan_mode": st(kwaad),
                       U + "share_media_usage": st(4.9, unit_of_measurement="TB", friendly_name="UNAS Garage Share: " + kwaad + " Usage")})
    assert "<img" not in h and "&lt;img" in h
    h = render("backups", {**nas_taak("Data backup", status=kwaad), "sensor.garage_unas_garage_backup_data_backup_task_name": st(kwaad)})
    assert "<img" not in h
    g = kaart("gasten")["variables"]["gasten"][0]["p"]
    h = render("gasten", {f"sensor.{g}_status": st(kwaad)})
    assert "<img" not in h


# ------------------------------------------------------------------ 11. UPS
UP = "sensor.garage_ups2ugarage_"
UPS = {
    UP + "statusgegevens": st("OL CHRG", ),
    UP + "status": st("Online, Battery Charging"),
    UP + "laadniveau_batterij": st(95, unit_of_measurement="%"),
    UP + "ingangsspanning": st(233.6),
    UP + "uitgangsspanning": st(235.6),
    UP + "belasting": st(12),
    UP + "alarmen": st("unknown"),
    "sensor.ups2ugarage_batterijduur": st("unavailable"),
    "sensor.garage_ups_2u_garage_batterijniveau": st(95),
    "sensor.garage_ups_2u_garage_batterijduur": st(4340),
    "sensor.garage_ups_2u_garage_uitgangsvermogen": st(118),
    "sensor.garage_ups_2u_garage_uitgangsspanning": st(235.600006103516),
    "device_tracker.garage_ups_2u_garage": st("home"),
}


def test_ups_normaal():
    h = render("ups", UPS)
    assert ">op net<" in h and "95%" in h and "var(--ov-ok)" in h and "laadt" in h
    # Restduur van UniFi (NUT staat op unavailable): 4340 s = 1 u 12 min.
    assert "1 u 12 min" in h
    assert "12% · 118 W" in h and "234 / 236 V" in h
    assert "Alarm" not in h and "niet op het netwerk" not in h


def test_ups_op_batterij():
    s = {**UPS, UP + "statusgegevens": {"state": "OB DISCHRG", "attributes": {},
                                       "last_changed": "2026-12-14T13:05:00+00:00"},
         UP + "laadniveau_batterij": st(40), "sensor.garage_ups_2u_garage_batterijduur": st(420)}
    h = render("ups", s)
    assert ">op batterij<" in h and "batterij sinds" in h and "ontlaadt" in h
    assert "7 min" in h and "var(--ov-bad)" in h
    # 40% en ontladen = oranje getal; onder 25% rood.
    assert "color:var(--ov-warn)\">40%" in h
    h = render("ups", {**s, UP + "laadniveau_batterij": st(20)})
    assert "color:var(--ov-bad)\">20%" in h
    h = render("ups", {**s, UP + "statusgegevens": st("OB DISCHRG LB")})
    assert "batterij bijna leeg" in h


def test_ups_codes():
    for codes, tekst in (("OL RB", "batterij vervangen"), ("OL OVER", "overbelast"),
                         ("OFF", "uitgang uit"), ("OL BYPASS", "bypass")):
        assert ">" + tekst + "<" in render("ups", {**UPS, UP + "statusgegevens": st(codes)}), codes
    # Laag maar aan het laden = nog geen waarschuwing; laag zonder laden wel.
    assert ">op net<" in render("ups", {**UPS, UP + "laadniveau_batterij": st(30)})
    assert "batterij laag" in render("ups", {**UPS, UP + "statusgegevens": st("OL"), UP + "laadniveau_batterij": st(30)})
    # Netspanning buiten 230 V ±10%: oranje.
    assert "var(--ov-warn)\">200 / " in render("ups", {**UPS, UP + "ingangsspanning": st(200)})


def test_ups_bronnen_vallen_weg():
    # NUT weg: batterij van UniFi, badge "NUT weg".
    zonder_nut = {k: v for k, v in UPS.items() if not k.startswith(UP)}
    h = render("ups", zonder_nut)
    assert "NUT weg" in h and "95%" in h and "undefined" not in h and "NaN" not in h
    # Alles weg.
    h = render("ups", {})
    assert "geen verbinding" in h and "undefined" not in h and "NaN" not in h
    # UniFi ziet hem niet, NUT nog wel.
    assert "niet op het netwerk" in render("ups", {**UPS, "device_tracker.garage_ups_2u_garage": st("not_home")})


def test_ups_alarm_en_escapen():
    kwaad = "<img src=x onerror=alert(1)>"
    h = render("ups", {**UPS, UP + "alarmen": st("Replace battery")})
    assert "Alarm: Replace battery" in h
    h = render("ups", {**UPS, UP + "alarmen": st(kwaad), UP + "statusgegevens": st("OL " + kwaad)})
    assert "<img" not in h and "&lt;img" in h
    h = render("ups", {**UPS, UP + "statusgegevens": st(kwaad)})
    assert "<img" not in h


def test_past_op_een_scherm():
    # Ventileren staat in hetzelfde paneel als het rack, niet in een eigen paneel.
    panelen = [k for k in ALLE if k.get("type") == "custom:mod-card"]
    def namen(p):
        return {(k.get("variables") or {}).get("kaart") for k in kaarten(p["card"])}
    rackpaneel = next(p for p in panelen if "rack" in namen(p))
    assert "ventileren" in namen(rackpaneel)
    assert len(panelen) == 8, "rack+ventileren, NAS, intel, intel02, temperatuur, gasten, back-ups, UPS"
    # De UPS staat in kolom 3: kolom 1 en 2 zitten aan hun hoogte.
    kolom3 = DOC["views"][0]["cards"][0]["cards"][0]["cards"][2]
    assert "ups" in {(k.get("variables") or {}).get("kaart") for k in kaarten(kolom3)}
    # Kolom 2 heeft sinds 03-12-2026 twee hosts. Dat past alleen doordat de
    # hosts geen eigen grafiek hebben: één gedeelde grafiek eronder.
    for naam in ("nuc", "nuc_intel02"):
        p = next(p for p in panelen if naam in namen(p))
        assert not [k for k in kaarten(p["card"]) if k.get("type") == "custom:apexcharts-card"], \
            f"{naam} heeft een eigen grafiek: kolom 2 past dan niet meer op één scherm"
    # Grafieken op de panelen laag genoeg (die in de pop-ups mogen hoger).
    for g in (k for k in kaarten(DOC["views"][0]["cards"][0]["cards"][0]) if k.get("type") == "custom:apexcharts-card"):
        assert g["apex_config"]["chart"]["height"] <= 140
    # Detailregels in twee kolommen; balken van de NUC over de volle breedte.
    for naam in ("nas", "nuc_details"):
        assert "grid-template-columns:repeat(2,minmax(0,1fr))" in js(naam), naam
    h = render("nuc_details", {"sensor.node_intel_disk_used": st(33), "sensor.node_intel_disk_total": st(101),
                               "sensor.node_intel_swap_used": st(53)})
    assert h.count("grid-column:1/-1") == 1


def temperatuurgrafiek():
    """De gedeelde 24-uursgrafiek van beide Proxmox-hosts (kolom 2)."""
    kolom2 = DOC["views"][0]["cards"][0]["cards"][0]["cards"][1]
    gr = [k for k in kaarten(kolom2) if k.get("type") == "custom:apexcharts-card"]
    assert len(gr) == 1, "kolom 2 hoort precies één grafiek te hebben (beide hosts samen)"
    return gr[0]


def test_temperatuur_beide_hosts():
    # 03-12-2026: één grafiek voor beide NUC's, als eigen paneel onder de hosts.
    g = temperatuurgrafiek()
    ids = [s["entity"] for s in g["series"]]
    verwacht = [f"sensor.proxmox_nuc_{h}_{t}_temperatuur" for t in ("cpu", "nvme") for h in ("intel", "intel02")]
    assert sorted(ids) == sorted(verwacht), ids
    assert g["graph_span"] == "24h"
    # Max per tien minuten: een piek mag niet wegmiddelen.
    assert g["all_series_config"]["group_by"] == {"duration": "10min", "func": "max"}
    assert g["apex_config"]["chart"]["height"] <= 140
    assert 85 in [a["y"] for a in g["apex_config"]["annotations"]["yaxis"]], "meldingsgrens 85° ontbreekt"
    # Kleur = host, streep = NVMe: elke lijn is uniek te herkennen.
    per = {s["entity"]: s for s in g["series"]}
    for t in ("cpu", "nvme"):
        a, b = (per[f"sensor.proxmox_nuc_{h}_{t}_temperatuur"] for h in ("intel", "intel02"))
        assert a["color"] != b["color"], t
    for h in ("intel", "intel02"):
        cpu, nvme = (per[f"sensor.proxmox_nuc_{h}_{t}_temperatuur"] for t in ("cpu", "nvme"))
        assert cpu["color"] == nvme["color"], h
        assert "stroke_dash" not in cpu and nvme.get("stroke_dash"), h
    assert len({s["name"] for s in g["series"]}) == 4, "legenda heeft dubbele namen"


# ------------------------------------------------- 9. temperatuur-pop-ups
def popups():
    return {k["hash"]: k for k in ALLE if k.get("type") == "custom:bubble-card" and k.get("card_type") == "pop-up"}


def reeksen(popup):
    return [s["entity"] for s in popup["cards"][0]["series"]]


def test_popups_bestaan():
    pp = popups()
    assert set(pp) == {"#temp-rack", "#temp-nuc", "#temp-intel02", "#temp-nas"}
    for h, p in pp.items():
        # De hash gaat letterlijk een onclick in: alleen veilige tekens.
        assert re.fullmatch(r"#[a-z0-9-]+", h), h
        spans = [c["graph_span"] for c in p["cards"]]
        assert spans == ["4h", "24h"], h
        assert p["cards"][0]["series"] == p["cards"][1]["series"], f"{h}: 4 en 24 uur tonen verschillende reeksen"
        assert all("temperat" in e for e in reeksen(p)), h
        # 24 uur: max per 10 min, een piek mag niet wegmiddelen.
        assert p["cards"][1]["all_series_config"]["group_by"]["func"] == "max"
    # Elke verwijzing vanaf een paneel heeft een pop-up.
    assert kaart("rack")["tap_action"] == {"action": "navigate", "navigation_path": "#temp-rack"}
    assert kaart("nuc")["variables"]["grafiek"] in pp
    assert kaart("nuc_intel02")["variables"]["grafiek"] == "#temp-intel02"
    assert kaart("nas")["variables"]["grafiek"] in pp
    assert {ZIGBEE, SUPERLINK} <= set(reeksen(pp["#temp-rack"]))
    assert "sensor.proxmox_nuc_intel_nvme_temperatuur" in reeksen(pp["#temp-nuc"])
    assert reeksen(pp["#temp-intel02"]) == [e.replace("_intel_", "_intel02_") for e in reeksen(pp["#temp-nuc"])]


def test_klikken_komt_aan():
    # button-card: kaart zonder eigen actie = class `disabled` = pointer-events: none,
    # en dan doet geen enkele onclick in de HTML iets. Elke HTML-kaart met onclicks
    # moet dat dus zelf weer aanzetten.
    for k in ALLE:
        x = (k.get("custom_fields") or {}).get("x", "")
        if "onclick" not in x:
            continue
        stijl = {kk: v for d in (k.get("styles") or {}).get("card", []) for kk, v in d.items()}
        assert stijl.get("pointer-events") == "auto", (k.get("variables") or {}).get("kaart")


N = "sensor.unas_garage_nvme_"   # eigen prefix, niet U (7-11-2026)


def test_nas_nvme():
    # NVMe-sloten (7-11-2026): naast de vakken, zelf gevonden, met eigen grenzen.
    s = nas_states()
    h = render("nas", s)
    assert "NVMe" not in h and "M.2" not in h   # zonder NVMe-sensoren niets extra
    for n in (0, 1):
        s[N + f"{n}_available_spare"] = st(100)
        s[N + f"{n}_available_spare_threshold"] = st(10)
        s[N + f"{n}_percentage_used"] = st(1)
    s[N + "0_temperature"] = st(41)
    s[N + "1_temperature"] = st(44)
    s[N + "1_total_size"] = st(500, unit_of_measurement="GB")
    h = render("nas", s)
    assert "4 van 8 vakken · 2× NVMe" in h and ">in orde<" in h
    assert "41°" in h and "44°" in h and "500 GB" in h and "M.2 0" in h and "reserve 100%" in h
    assert h.count("'#temp-nas'") == 1 + 4 + 2
    h = render("nas", {**s, N + "0_temperature": st(65)})
    assert ">NVMe 0 65°<" in h and "var(--ov-warn)" in h
    assert ">NVMe 1 72°<" in render("nas", {**s, N + "1_temperature": st(72)})
    assert ">NVMe 0 reserve 5%<" in render("nas", {**s, N + "0_available_spare": st(5)})
    assert ">NVMe 1 85% versleten<" in render("nas", {**s, N + "1_percentage_used": st(85)})
    h = render("nas", {**s, N + "0_status": st("<b>Failed</b>")})
    assert "NVMe 0 &lt;b&gt;Failed&lt;/b&gt;" in h and "<b>" not in h
    # Zonder temperatuur: slot blijft, tik = more-info van de reserve.
    zonder = {k: v for k, v in s.items() if k != N + "0_temperature"}
    h = render("nas", zonder)
    assert "2× NVMe" in h and "entityId:'" + N + "0_available_spare'" in h
    assert "undefined" not in h and "NaN" not in h
    h = render("nas", {**s, N + "0_temperature": st("unavailable")})
    assert "undefined" not in h and "NaN" not in h and "—" in h
    # Ook in de pop-up, 4 en 24 uur.
    assert {N + "0_temperature", N + "1_temperature"} <= set(reeksen(popups()["#temp-nas"]))


def test_temperaturen_klikbaar():
    # NUC: CPU- en NVMe-tegel openen de pop-up, belasting en geheugen nog more-info.
    h = render("nuc", NUC)
    assert h.count("'#temp-nuc'") == 2 and "hass-action" in h and "action:'navigate'" in h
    assert "entityId:'sensor.node_intel_memory_used_percentage'" in h
    # NAS: CPU-tegel en elk gevuld schijfvak (4), lege vakken niet.
    h = render("nas", nas_states())
    assert h.count("'#temp-nas'") == 1 + 4
    assert "entityId:'" + U + "memory_usage'" in h


def test_live_states():
    """Alle panelen tegen een echte dump (curl .../api/states > /tmp/states.json)."""
    pad = "/tmp/states.json"
    if not os.path.exists(pad):
        return
    with open(pad, encoding="utf-8") as f:
        states = {e["entity_id"]: e for e in json.load(f)}
    for naam in ("rack", "ventileren", "nas", "nuc", "nuc_details", "nuc_intel02",
                 "nuc_details_intel02", "gasten", "backups", "ups"):
        h = render(naam, states)
        assert h and "undefined" not in h and "NaN" not in h, naam
    # De UPS: elke sensor die het paneel volgt bestaat, en met de echte
    # UPS erachter staat er een batterijniveau (geen "geen verbinding").
    for e in kaart("ups")["triggers_update"]:
        assert e in states, f"ups: {e} bestaat niet (of staat uit)"
    h = render("ups", states)
    assert "geen verbinding" not in h and re.search(r"\d+%</div>", h), "ups: geen batterijniveau"
    # Elke gast die HA kent (op VMID) staat in het gastenpaneel. Of HA zelf
    # alle gasten van het cluster kent, hangt af van auto_discovery in de
    # integratie (aan sinds 05-12-2026; daarvoor ontbrak de PBS, VM 115).
    h = render("gasten", states)
    nummers = {m.group(1) for e in states
               if (m := re.fullmatch(r"sensor\.(?:qemu|lxc)_\w+?_(\d+)_status", e))}
    negeren = {re.search(r"_(\d+)$", p).group(1)
               for p in kaart("gasten")["variables"].get("negeren", []) if re.search(r"_(\d+)$", p)}
    for nr in sorted(nummers - negeren):
        assert re.search(rf"(VM|CT) {nr}\b", h), f"gast {nr} ontbreekt in het gastenpaneel"
    # Elke sensor die een intel02-kaart volgt bestaat (de integratie zet
    # een deel standaard uit; dat moet met de hand aan, zie docs/proxmox.md).
    for naam in ("nuc_intel02", "nuc_details_intel02"):
        for e in kaart(naam)["triggers_update"]:
            assert e in states, f"{naam}: {e} bestaat niet (of staat uit)"
    # Pop-ups: elke reeks bestaat, en elke schijf van de NAS staat erin.
    pp = popups()
    nvme_re = re.escape(N) + r"\d+_temperature"
    nvme_live = {e for e in states if re.fullmatch(nvme_re, e)}
    for h, p in pp.items():
        for e in reeksen(p):
            # Een dump van vóór de NVMe-sloten (7-11-2026) kent ze nog niet.
            if not nvme_live and re.fullmatch(nvme_re, e):
                print(f"let op: {e} niet te controleren, de dump heeft nog geen NVMe")
                continue
            assert e in states, f"{h}: {e} bestaat niet"
    for s in temperatuurgrafiek()["series"]:
        assert s["entity"] in states, f"temperatuurgrafiek: {s['entity']} bestaat niet"
    schijven = {e for e in states if re.fullmatch(re.escape(U) + r"hdd_\d+_temperature", e)}
    assert schijven and schijven <= set(reeksen(pp["#temp-nas"])), "nieuwe schijf: zet hem bij #temp-nas"
    assert nvme_live <= set(reeksen(pp["#temp-nas"])), "nieuwe NVMe: zet hem bij #temp-nas"
    # De NVMe-temperaturen bestaan als er NVMe-sensoren zijn (anders lege lijnen in de pop-up).
    if any(e.startswith(N) for e in states):
        assert nvme_live, "geen " + N + "<n>_temperature: pas de reeksen van #temp-nas aan"


if __name__ == "__main__":
    for naam, fn in list(globals().items()):
        if naam.startswith("test_"):
            fn()
            print(f"ok  {naam}")
