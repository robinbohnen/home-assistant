"""Offline test van de rackventilatoren zonder rack-meting (14 november 2026).

Draaien:  python3 tests/test_rackventilatie.py      (nodig: jinja2, pyyaml)
          of: python3 -m pytest tests/test_rackventilatie.py

Leest `binary_sensor.serverrack_apparaten_warm` en de automatisering
`ventilation_cooling_server_rack` letterlijk uit packages/9 - Other/
Ventilation.yaml. Bewaakt wordt:

1. de apparatensensor: aan zodra één apparaat zijn aan-grens haalt, uit pas
   als álles onder de uit-grens zit, daartussen blijft de stand staan; een
   apparaat zonder meting telt niet mee, en zonder één enkele meting is hij
   `unavailable`. Een half uur `delay_off` (stabiel) en vijf minuten
   `delay_on` (geen CPU-piekjes);
2. de aan-grenzen liggen onder de oranje grenzen van het Server-dashboard;
3. de automatisering, tak voor tak doorgerekend: zonder rack-meting gaan de
   ventilatoren alleen aan als de apparaten warm zijn of niets meten, en uit
   als ze stabiel koel zijn - niet binnen het eerste half uur na het wegvallen
   van de rack-sensor, en nooit tijdens handbediening;
4. sinds 17 december 2026 ook mét rack-meting: rackgrens aan 32 / uit 29, en
   lopen de apparaten op, dan aan (ook in een lockout, zonder
   garage-voorwaarde) en geen uit op "rack koel" of stagnatie zolang ze warm
   zijn. Zonder apparatenmeting beslist het rack zoals voorheen;
5. sinds 30 december 2026 telt de NUC niet mee (de ventilatoren koelen hem
   niet) en ligt de schijfgrens op aan 44 / uit 42.
"""
import os
import re
from datetime import datetime, timedelta

import yaml
from jinja2 import Environment

CONFIG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAKKET = f"{CONFIG}/packages/9 - Other/Ventilation.yaml"

RACK = "sensor.serverrack_temperatuur"
GARAGE = "sensor.garage_garage_temperatuur_temperatuur"
FAN = "switch.garage_garage_stopcontact_serverrack_ventilatoren"
WARM = "binary_sensor.serverrack_apparaten_warm"
HAND = "input_datetime.ventilation_serverrack_handbediening_tot"
LOCK = "input_datetime.ventilation_serverrack_lockout_until"
NU = datetime(2026, 11, 14, 12, 0)

NUC_CPU = "sensor.proxmox_nuc_intel_cpu_temperatuur"
NUC_NVME = "sensor.proxmox_nuc_intel_nvme_temperatuur"
HDD = [f"sensor.garage_unas_garage_hdd_{i}_temperature" for i in range(1, 5)]
NAS_NVME = [f"sensor.unas_garage_nvme_{i}_temperature" for i in range(2)]
APPARATEN = [*HDD, *NAS_NVME]


def _zoek(knoop, sleutel, waarde):
    knopen = [knoop]
    while knopen:
        k = knopen.pop()
        if isinstance(k, dict):
            if k.get(sleutel) == waarde:
                return k
            knopen.extend(k.values())
        elif isinstance(k, list):
            knopen.extend(k)
    raise AssertionError(f"{sleutel}={waarde} niet gevonden")


with open(PAKKET, encoding="utf-8") as f:
    YAML = yaml.safe_load(f)
SENSOR = _zoek(YAML, "unique_id", "serverrack_apparaten_warm")
AUTO = _zoek(YAML, "id", "ventilation_cooling_server_rack")
TAKKEN = AUTO["actions"][0]["choose"]


# --- Nagebootste HA-omgeving -------------------------------------------------

class St:
    def __init__(self, state, minuten_geleden=0, **attrs):
        self.state = str(state)
        self.last_changed = NU - timedelta(minutes=minuten_geleden)
        self.attributes = attrs


WERELD = {}


class Domein:
    def __init__(self, domein):
        self.domein = domein

    def __getattr__(self, naam):
        return WERELD.get(f"{self.domein}.{naam}")


class States:
    def __call__(self, eid):
        s = WERELD.get(eid)
        return s.state if s else "unknown"

    def __getattr__(self, domein):
        return Domein(domein)


def is_number(v):
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def is_state(eid, st):
    s = WERELD.get(eid)
    return s is not None and (s.state in st if isinstance(st, list) else s.state == st)


def state_attr(eid, a):
    s = WERELD.get(eid)
    return s.attributes.get(a) if s else None


env = Environment()
env.tests["is_number"] = is_number
env.filters["states"] = lambda e: States()(e)
env.globals.update(states=States(), is_number=is_number, is_state=is_state,
                   state_attr=state_attr, now=lambda: NU, timedelta=timedelta)


def render(tpl, **kw):
    return env.from_string(tpl).render(**kw).strip()


# --- 1. De apparatensensor ----------------------------------------------------

class This:
    def __init__(self, state):
        self.state = state


def apparaten(temps, vorige="off"):
    """temps: {entity: waarde}; wat ontbreekt is `unavailable`."""
    WERELD.clear()
    for e in [*APPARATEN, NUC_CPU, NUC_NVME]:
        WERELD[e] = St(temps.get(e, "unavailable"))
    if render(SENSOR["availability"]) != "True":
        return "unavailable"
    uit = render(SENSOR["state"], this=This(vorige)).lower()
    assert uit in ("true", "false"), repr(uit)
    return "on" if uit == "true" else "off"


KOEL = {**{h: 34 for h in HDD}, **{n: 40 for n in NAS_NVME}}


def test_alles_koel_is_uit():
    assert apparaten(KOEL) == "off"
    assert apparaten(KOEL, vorige="on") == "off"


def test_een_apparaat_boven_aangrens_is_aan():
    for e, grens in [(HDD[2], 46), (NAS_NVME[1], 55)]:
        assert apparaten({**KOEL, e: grens}) == "on", e
        assert apparaten({**KOEL, e: grens - 0.1}) == "off", e


def test_hysterese_tussen_de_grenzen():
    tussen = {**KOEL, HDD[0]: 44}  # tussen uit 43 en aan 46
    assert apparaten(tussen, vorige="on") == "on"
    assert apparaten(tussen, vorige="off") == "off"
    assert apparaten({**KOEL, HDD[0]: 42.9}, vorige="on") == "off"
    assert apparaten({**KOEL, NAS_NVME[0]: 52}, vorige="on") == "on"
    assert apparaten({**KOEL, NAS_NVME[0]: 49}, vorige="on") == "off"


def test_nuc_telt_niet_mee():
    # 28-30 december: rack 22 graden, NUC NVMe 50-63, ventilatoren bleven aan.
    heet = {**KOEL, NUC_CPU: 95, NUC_NVME: 63}
    assert apparaten(heet) == "off"
    assert apparaten(heet, vorige="on") == "off"
    assert "proxmox_nuc" not in SENSOR["state"] + SENSOR["availability"]
    # Alleen de NUC meet nog: geen oordeel, dus het oude vangnet (blind aan).
    assert apparaten({NUC_CPU: 60, NUC_NVME: 45}) == "unavailable"


def test_nuc_houdt_eigen_warmtemelding():
    with open(f"{CONFIG}/packages/9 - Other/Proxmox NUC.yaml", encoding="utf-8") as f:
        tekst = f.read()
    for grens in (85, 92):
        assert f"entity_id: {NUC_CPU}\n          above: {grens}" in tekst, grens


def test_apparaat_zonder_meting_telt_niet_mee():
    zonder = {k: v for k, v in KOEL.items() if k != HDD[0]}
    assert apparaten(zonder) == "off"
    assert apparaten({**zonder, HDD[3]: 46}) == "on"


def test_niets_gemeten_is_unavailable():
    assert apparaten({}) == "unavailable"
    assert apparaten({HDD[0]: "unknown"}) == "unavailable"
    assert apparaten({HDD[0]: 33}) == "off"


def test_vertragingen_en_lijsten_gelijk():
    assert SENSOR["delay_on"] == "00:05:00"
    assert SENSOR["delay_off"] == "00:30:00"
    for e in APPARATEN:
        assert e in SENSOR["availability"], e
        assert e in SENSOR["state"], e
    # De NAS-CPU heeft geen geijkte grens en hoort er dus niet in.
    assert "unas_garage_cpu_temperature" not in SENSOR["state"]


def test_normale_schijftemperatuur_zet_niets_aan():
    # 31-12/1-1: zonder ventilatoren 43, met uitschieters naar 44, en dat is prima.
    assert apparaten({**KOEL, **{h: 44 for h in HDD}}) == "off"


def test_aangrenzen_onder_oranje_van_dashboard():
    # De oranje schijfgrens staat op drie plekken; die moeten gelijk zijn.
    with open(f"{CONFIG}/dashboards/server.yaml", encoding="utf-8") as f:
        server = f.read()
    with open(f"{CONFIG}/dashboards/home/overzicht/kolom_rechts.yaml", encoding="utf-8") as f:
        mini = f.read()
    warm = int(re.search(r"hdd_warm: (\d+)", server).group(1))
    assert f"- y: {warm}\n" in server[server.index('hash: "#temp-nas"'):]
    assert f"t >= {warm}) p.push({{k: t >= 50" in mini
    oranje = {**{h: warm for h in HDD}, **{n: 60 for n in NAS_NVME}}
    for e, o in oranje.items():
        assert apparaten({**KOEL, e: o - 0.5}) == "on", f"{e} pas aan na oranje"


# --- 3. De automatisering, tak voor tak --------------------------------------

def evalueer(c, trigger_id="eval", fan_aan_minuten=0):
    t = c["condition"]
    if t == "template":
        return render(c["value_template"], trigger=None) == "True"
    if t == "state":
        ids = c["entity_id"] if isinstance(c["entity_id"], list) else [c["entity_id"]]
        ok = all(is_state(e, c["state"]) for e in ids)
        if ok and "for" in c:
            ok = fan_aan_minuten >= c["for"].get("hours", 0) * 60 + c["for"].get("minutes", 0)
        return ok
    if t == "trigger":
        return trigger_id in (c["id"] if isinstance(c["id"], list) else [c["id"]])
    raise ValueError(f"conditie {t} niet nagebootst")


def beslis(fan="off", rack="unavailable", rack_weg_min=60, garage="15",
           warm="off", hand_tot=None, lock_tot=None, fan_aan_min=10,
           verandering=-1, warm_grens=32, koel_grens=29):
    WERELD.clear()
    WERELD.update({
        RACK: St(rack, rack_weg_min),
        GARAGE: St(garage),
        FAN: St(fan, fan_aan_min),
        WARM: St(warm),
        HAND: St("x", timestamp=(hand_tot or NU - timedelta(hours=1)).timestamp()),
        LOCK: St("x", timestamp=(lock_tot or NU - timedelta(hours=1)).timestamp()),
        "input_number.ventilation_serverrack_critical_threshold": St(35),
        "input_number.ventilation_serverrack_warm_threshold": St(warm_grens),
        "input_number.ventilation_serverrack_cool_threshold": St(koel_grens),
        "input_number.ventilation_serverrack_delta_on": St(2),
        "input_number.ventilation_serverrack_delta_off": St(0.5),
        "input_number.ventilation_serverrack_stagnation_delta": St(0.2),
        "sensor.ventilatie_serverrack_temp_verandering_1u": St(verandering),
    })
    for tak in TAKKEN:
        if all(evalueer(c, fan_aan_minuten=fan_aan_min) for c in tak["conditions"]):
            return tak["sequence"][0]["action"]
    return None


def test_blind_en_apparaten_koel_blijft_uit():
    assert beslis(fan="off", warm="off") is None


def test_blind_en_apparaten_warm_gaat_aan():
    assert beslis(fan="off", warm="on") == "switch.turn_on"


def test_blind_en_apparaten_meten_niets_gaat_aan_zoals_vroeger():
    assert beslis(fan="off", warm="unavailable") == "switch.turn_on"
    assert beslis(fan="off", warm="unknown") == "switch.turn_on"


def test_blind_en_apparaten_stabiel_koel_gaat_uit():
    assert beslis(fan="on", warm="off") == "switch.turn_off"


def test_blind_en_apparaten_nog_warm_blijft_aan():
    assert beslis(fan="on", warm="on") is None
    assert beslis(fan="on", warm="unavailable") is None


def test_eerste_half_uur_na_wegvallen_niets():
    assert beslis(fan="on", warm="off", rack_weg_min=10) is None
    assert beslis(fan="off", warm="on", rack_weg_min=10) is None


def test_handbediening_wint():
    later = NU + timedelta(hours=1)
    assert beslis(fan="on", warm="off", hand_tot=later) is None
    assert beslis(fan="off", warm="on", hand_tot=later) is None


def test_met_rack_meting_en_apparaten_koel_beslist_het_rack():
    assert beslis(fan="off", rack="32", garage="20", warm="off") == "switch.turn_on"
    assert beslis(fan="on", rack="24", garage="20", warm="off") == "switch.turn_off"
    assert beslis(fan="off", rack="36", garage="40", warm="off") == "switch.turn_on"


# --- 4. Hogere rackgrens met de apparaten als vangnet (17-12-2026) ----------

def test_oude_schommelzone_blijft_uit():
    # 15-16 december: aan bij 28,1, uit bij 24,9, elk uur. Nu niets.
    for rack in ("28.1", "29", "31.9"):
        assert beslis(fan="off", rack=rack, garage="20.2", warm="off") is None, rack
    # Draait hij (bijv. na de oude grens) en zakt het rack onder 29: uit.
    assert beslis(fan="on", rack="28.9", garage="20.2", warm="off") == "switch.turn_off"
    # Tussen 29 en 32 blijft een draaiende ventilator aan (hysterese).
    assert beslis(fan="on", rack="30", garage="20.2", warm="off") is None


def test_standaarden_en_terugval_zijn_32_29():
    auto = _zoek(YAML, "id", "ventilation_standaardwaarden")
    std = auto["actions"][0]["variables"]["standaard"]
    assert std["input_number.ventilation_serverrack_warm_threshold"] == 32
    assert std["input_number.ventilation_serverrack_cool_threshold"] == 29
    tekst = open(PAKKET, encoding="utf-8").read()
    assert "warm_threshold') | float(28)" not in tekst
    assert "cool_threshold') | float(25)" not in tekst
    # Helpers even weg (reload): de terugval is ook 32/29.
    assert beslis(fan="off", rack="31", garage="20", warm_grens="unavailable") is None
    assert beslis(fan="off", rack="32", garage="20", warm_grens="unavailable") == "switch.turn_on"
    assert beslis(fan="on", rack="29", garage="20", koel_grens="unavailable") == "switch.turn_off"


def test_apparaten_warm_zet_aan_ook_als_rack_koel():
    assert beslis(fan="off", rack="26", garage="20", warm="on") == "switch.turn_on"
    # Ook als de garage niet koeler is en tijdens een stagnatie-lockout.
    later = NU + timedelta(hours=1)
    assert beslis(fan="off", rack="26", garage="27", warm="on", lock_tot=later) == "switch.turn_on"
    # Maar niet tijdens handbediening.
    assert beslis(fan="off", rack="26", garage="20", warm="on", hand_tot=later) is None


def test_apparaten_warm_houdt_hem_aan():
    # Rack koel genoeg: niet uit zolang de apparaten warm zijn.
    assert beslis(fan="on", rack="24", garage="20", warm="on") is None
    # Ventileren koelt niet meer (garage even warm): ook niet uit.
    assert beslis(fan="on", rack="30", garage="30", warm="on") is None
    # Een uur gedraaid zonder daling: geen stagnatie-uit.
    assert beslis(fan="on", rack="30", garage="20", warm="on",
                  fan_aan_min=90, verandering=0) is None
    # Zodra de apparaten weer koel zijn, mag het wel.
    assert beslis(fan="on", rack="24", garage="20", warm="off") == "switch.turn_off"
    assert beslis(fan="on", rack="30", garage="20", warm="off",
                  fan_aan_min=90, verandering=0) == "switch.turn_off"


def test_kritiek_wint_altijd():
    later = NU + timedelta(hours=1)
    assert beslis(fan="off", rack="35", garage="40", warm="off", lock_tot=later) == "switch.turn_on"
    assert beslis(fan="on", rack="36", garage="20", warm="off",
                  fan_aan_min=90, verandering=0) is None


def test_apparaten_zonder_meting_laten_het_rack_beslissen():
    # Met rack-meting telt een `unavailable` apparatensensor niet als warm.
    assert beslis(fan="off", rack="30", garage="20", warm="unavailable") is None
    assert beslis(fan="on", rack="24", garage="20", warm="unavailable") == "switch.turn_off"


def test_trigger_op_apparatensensor():
    trig = [t for t in AUTO["triggers"] if WARM in (t.get("entity_id") or [])]
    assert len(trig) == 1 and trig[0]["id"] == "eval"



# --- De racktemperatuur: warmste van twee sensoren (1-1-2027) -----------------

ZIGBEE = "sensor.garage_serverrack_temperatuur_temperature"
SUPERLINK = "sensor.garage_usl_environmental_serverrack_temperatuur"
RACKSENSOR = _zoek(YAML, "unique_id", "serverrack_temperatuur_warmste")


def racktemperatuur(zigbee, superlink):
    WERELD.clear()
    WERELD.update({ZIGBEE: St(zigbee), SUPERLINK: St(superlink)})
    if render(RACKSENSOR["availability"]) != "True":
        return None
    return float(render(RACKSENSOR["state"]))


def test_warmste_van_twee_telt():
    assert racktemperatuur("29.5", "27.64") == 29.5
    assert racktemperatuur("22.7", "23.11") == 23.11
    # Als getal vergelijken, niet als tekst: "9.5" > "28" zou anders waar zijn.
    assert racktemperatuur("9.5", "28") == 28


def test_een_sensor_weg_dan_neemt_de_ander_over():
    for weg in ("unavailable", "unknown"):
        assert racktemperatuur(weg, "27.6") == 27.6
        assert racktemperatuur("29.5", weg) == 29.5
        assert racktemperatuur(weg, weg) is None


def test_regeling_en_dashboards_gebruiken_de_nieuwe_sensor():
    assert RACKSENSOR["default_entity_id"] == RACK
    assert any(RACK in t.get("entity_id", []) for t in AUTO["triggers"])
    assert ZIGBEE not in str(AUTO)
    assert _zoek(YAML, "unique_id", "ventilation_serverrack_temp_change_1h")["entity_id"] == RACK
    for pad in ("server.yaml", "home/overzicht.yaml", "home/overzicht/kolom_rechts.yaml"):
        with open(f"{CONFIG}/dashboards/{pad}", encoding="utf-8") as f:
            tekst = f.read()
        assert RACK in tekst, pad
        # Het Server-dashboard toont beide sensoren ook los (test_server_dashboard.py).
        assert pad == "server.yaml" or ZIGBEE not in tekst, pad


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for naam, f in tests:
        f()
        print(f"ok  {naam}")
    print(f"{len(tests)} tests geslaagd")
