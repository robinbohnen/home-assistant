"""Offline test van `packages/9 - Other/Proxmox NUC.yaml`.

Beide NUC's (intel en intel02) hebben dezelfde drie meldingen: te warm, kritiek
heet en geen levensteken. Getest wordt dat de sets gelijk blijven (drempels,
wachttijden, afknijpen, ontvanger) en dat elke melding alleen naar de sensoren
van zijn EIGEN host kijkt: een intel02-melding die per ongeluk een sensor van
intel leest, zwijgt precies wanneer het misgaat.

Draaien:  .venv/bin/python -m pytest tests/test_proxmox_nuc.py
"""

import copy
import os
import re

import yaml

PAKKET = os.path.join(
    os.path.dirname(__file__), "..", "packages", "9 - Other", "Proxmox NUC.yaml"
)


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)

with open(PAKKET, encoding="utf-8") as fh:
    _PAKKET = yaml.load(fh, Loader=_Loader)["proxmox_nuc_package"]
AUTOMATIONS = {a["id"]: a for a in _PAKKET["automation"]}
METERS = _PAKKET["utility_meter"]

PAREN = [
    ("proxmox_nuc_cpu_heet", "proxmox_nuc_intel02_cpu_heet"),
    ("proxmox_nuc_cpu_kritiek", "proxmox_nuc_intel02_cpu_kritiek"),
    ("proxmox_nuc_host_weg", "proxmox_nuc_intel02_host_weg"),
]
SENSOR = re.compile(r"sensor\.proxmox_nuc_([a-z0-9]+?)_(cpu|nvme|load|throttle|uptime)")


def _sensoren_hosts(automatisering):
    return set(m.group(1) for m in SENSOR.finditer(yaml.dump(automatisering, allow_unicode=True)))


def _zonder_teksten(a):
    """Alles behalve id, naam, beschrijving, titel en berichttekst: de logica."""
    a = copy.deepcopy(a)
    for k in ("id", "alias", "description"):
        a.pop(k, None)
    for actie in a.get("actions", []):
        actie.get("data", {}).pop("title", None)
        actie.get("data", {}).pop("message", None)
    return _normaliseer(a)


def _normaliseer(o):
    """Hostnaam in entity-id's gelijk trekken, recursief (niet via yaml.dump: dat breekt lange regels
    op een andere plek af zodra de naam langer is)."""
    if isinstance(o, dict):
        return {k: _normaliseer(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_normaliseer(v) for v in o]
    if isinstance(o, str):
        return o.replace("proxmox_nuc_intel02_", "proxmox_nuc_X_").replace("proxmox_nuc_intel_", "proxmox_nuc_X_")
    return o


def test_beide_hosts_hebben_alle_drie_de_meldingen():
    for intel, intel02 in PAREN:
        assert intel in AUTOMATIONS and intel02 in AUTOMATIONS


def test_elke_melding_kijkt_alleen_naar_de_eigen_host():
    for intel, intel02 in PAREN:
        assert _sensoren_hosts(AUTOMATIONS[intel]) == {"intel"}, intel
        assert _sensoren_hosts(AUTOMATIONS[intel02]) == {"intel02"}, intel02


def test_zelfde_drempels_wachttijden_en_ontvanger():
    for intel, intel02 in PAREN:
        assert _zonder_teksten(AUTOMATIONS[intel]) == _zonder_teksten(AUTOMATIONS[intel02]), intel


def test_titel_zegt_welke_nuc():
    for _, intel02 in PAREN:
        titel = AUTOMATIONS[intel02]["actions"][0]["data"]["title"]
        assert "intel02" in titel, titel


def test_throttle_per_dag_voor_beide_hosts():
    """De kale throttle-teller loopt sinds het opstarten op; dashboard en meldingen
    lezen daarom een dagmeter (07-12-2026). Elke host zijn eigen bron, dagelijks."""
    for host in ("intel", "intel02"):
        m = METERS[f"proxmox_nuc_{host}_throttle_vandaag"]
        assert m["source"] == f"sensor.proxmox_nuc_{host}_throttle_events"
        assert m["cycle"] == "daily"
        assert m["unique_id"] == f"proxmox_nuc_{host}_throttle_vandaag"


def test_melding_noemt_aantal_van_vandaag():
    for intel, intel02 in PAREN[:1]:
        for aid, host in ((intel, "intel"), (intel02, "intel02")):
            tekst = AUTOMATIONS[aid]["actions"][0]["data"]["message"]
            assert f"proxmox_nuc_{host}_throttle_vandaag" in tekst, aid
            assert "throttle_events" not in tekst, aid


DIENST = os.path.join(os.path.dirname(__file__), "..", "docs", "proxmox", "cpu-power-cap.service")


def test_vermogensgrens_intel02():
    """Kopie van /etc/systemd/system/cpu-power-cap.service op intel02 (07-12-2026).
    Getest: PL1 28 W / PL2 40 W hield de CPU onder volle belasting op max 73 °C
    zonder throttling; fabriek (43/64 W) haalde 97-100 °C."""
    with open(DIENST, encoding="utf-8") as fh:
        tekst = fh.read()
    grenzen = dict(
        (int(m.group(2)), int(m.group(1)))
        for m in re.finditer(r"echo (\d+) > /sys/class/powercap/intel-rapl:0/constraint_(\d)_power_limit_uw", tekst)
    )
    assert grenzen == {0: 28_000_000, 1: 40_000_000}, grenzen
    assert grenzen[0] < grenzen[1]  # PL1 (lang) onder PL2 (kort)
    # Alleen RAPL: de prestatie-cap van intel (NUC11) hoort hier niet.
    assert "max_perf_pct" not in tekst.split("[Service]")[1]
    assert "Type=oneshot" in tekst and "RemainAfterExit=yes" in tekst
    assert "WantedBy=multi-user.target" in tekst
