# Proxmox-hosts

Twee Intel NUC's met Proxmox VE, los van elkaar (geen cluster). Op het
dashboard *Server* (`dashboards/server.yaml`, kolom 2) heeft elk een eigen paneel.

| Host | Adres | Hardware | In HA sinds | Prefixen |
| ---- | ----- | -------- | ----------- | -------- |
| proxmox01 (node `intel`) | 192.168.2.200 | NUC11TNKi5, 4 kernen / 8 threads | 2024 | `sensor.node_intel_*`, `sensor.proxmox_nuc_intel_*` |
| proxmox02 | 192.168.2.220 | NUC12WSKi7 (i7-1260P), 12 kernen / 16 threads, 64 GB, 512 GB NVMe | 2026-12-03 | `sensor.node_proxmox02_*`, `sensor.proxmox_nuc_proxmox02_*` |

Home Assistant zelf draait als VM 106 op proxmox01.

## Twee bronnen per host

### 1. Proxmox VE-integratie (`sensor.node_<node>_*`)

De HACS-integratie *Proxmox VE Custom* (`proxmoxve_custom`), één item per host
(Instellingen → Apparaten & diensten). Die levert status, CPU, geheugen, schijf,
swap, IO-wachttijd, aantal VM's/containers, versie en de gasten zelf.

- Gebruiker: `homeassistant@pve` (realm *Proxmox VE authentication server*),
  lid van de groep `HomeAssistant`, die op `/` de rol **PVEAuditor** heeft:
  alleen lezen. Op proxmox01 heeft dezelfde gebruiker daarnaast beheerrechten
  op een paar losse VM's (`/vms/100`, `/vms/108`, `/vms/112`, `/vms/113`);
  op proxmox02 niet.
- Wachtwoord: 1Password, item van de host (*Proxmox* / *Proxmox02*), veld
  **homeassistant wachtwoord**.
- proxmox02: *Track everything automatically* staat aan, dus een nieuwe VM of
  container verschijnt vanzelf (en daarmee ook in het paneel *VM's en
  containers*, dat gasten op hun `_status`-sensor vindt).
- **Een deel van de node-sensoren staat standaard uit.** Voor proxmox02 zijn
  dezelfde aangezet als bij proxmox01 (o.a. `disk_used`, `disk_total`,
  `memory_total`, `swap_used`); de test hieronder faalt als er een ontbreekt.

Gebruiker op een nieuwe host aanmaken (als root):

```bash
pveum group add HomeAssistant --comment "Home Assistant (alleen lezen)"
pveum acl modify / --groups HomeAssistant --roles PVEAuditor
pveum user add homeassistant@pve --groups HomeAssistant
pveum passwd homeassistant@pve        # wachtwoord uit 1Password
```

### 2. `nuc-thermal-log` over MQTT (`sensor.proxmox_nuc_<host>_*`)

CPU- en NVMe-temperatuur, CPU-verbruik (RAPL), load, throttle-teller en uptime.
Die kent de Proxmox-API niet. Een script op de host meet elke minuut, schrijft
naar `/var/log/nuc-thermal/thermal.csv` (logrotate: 8 weken) en publiceert via
MQTT-discovery; de sensoren staan dus niet in deze repo. Alle zes hebben
`expire_after: 300`: stopt het script of valt de host weg, dan worden ze na
vijf minuten `unavailable` en toont het paneel **stuurt niets**.

| Op de host | Wat |
| ---------- | --- |
| `/usr/local/bin/nuc-thermal-log` | het script; kopie in deze repo: [`docs/proxmox/nuc-thermal-log`](proxmox/nuc-thermal-log) |
| `/etc/nuc-thermal-mqtt.env` (600) | broker + login (`pve-thermal`) en de host-gegevens (`NODE_ID`, `NODE_NAME`, `NODE_MODEL`, `NODE_URL`) |
| `nuc-thermal-log.service` / `.timer` | elke minuut, eerste keer 2 min na het opstarten |
| `/etc/logrotate.d/nuc-thermal` | wekelijks, 8 bewaren |

`NODE_NAME` bepaalt de entity-id's: `"Proxmox NUC (proxmox02)"` geeft
`sensor.proxmox_nuc_proxmox02_cpu_temperatuur` enz.

**proxmox01 draait nog de oudere versie** met vaste waarden (topic
`pve/nuc/thermal/state`, unique_id's `pve_nuc_*`, NVMe via `sensors`). Die is
bewust niet aangeraakt. Zet je hem over, gebruik dan `NODE_ID=nuc` en
`NODE_NAME="Proxmox NUC (intel)"`, anders veranderen zijn entity-id's en
breken de meldingen in `packages/9 - Other/Proxmox NUC.yaml`.

Alleen op proxmox01 staat ook `cpu-thermal-cap.service` (CPU op 70% en een
PL1 van 15 W), tegen de thermal trips van die NUC11. proxmox02 heeft dat niet
nodig en heeft het niet.

Installeren op een nieuwe host (vanaf een machine met SSH-toegang tot beide):

```bash
H=root@192.168.2.xxx
ssh $H 'apt-get install -y mosquitto-clients'
scp docs/proxmox/nuc-thermal-log $H:/usr/local/bin/ && ssh $H chmod 755 /usr/local/bin/nuc-thermal-log
# MQTT-login overnemen van proxmox01 zonder hem te tonen, daarna de host-regels:
ssh root@192.168.2.200 'grep ^MQTT_ /etc/nuc-thermal-mqtt.env' | ssh $H 'umask 077; cat > /etc/nuc-thermal-mqtt.env'
ssh $H 'cat >> /etc/nuc-thermal-mqtt.env' <<'EOF'
NODE_ID=proxmoxNN
NODE_NAME="Proxmox NUC (proxmoxNN)"
NODE_MODEL=...
NODE_URL=https://192.168.2.xxx:8006
EOF
# service, timer en logrotate: kopieer ze van proxmox02 (zie de tabel hierboven)
ssh $H 'systemctl daemon-reload && systemctl enable --now nuc-thermal-log.timer'
```

## Op het dashboard

De JS van de twee NUC-kaarten (tegels en details) staat één keer in
`server.yaml` en wordt met de YAML-ankers `&nuc_js` / `&nuc_details_js`
hergebruikt. Per host verschillen alleen de variabelen `t` (MQTT-prefix),
`n` (prefix van de integratie), `titel`, `threads` en `update` (de
update-entiteit van de integratie zelf, alleen bij proxmox01).

Onder de twee hostpanelen staat één grafiek voor beide hosts: CPU en NVMe over
24 uur, kleur per host (01 blauw, 02 paars), CPU getrokken en NVMe gestreept,
met een streeplijn op 85 °C. De hostpanelen zelf hebben geen grafiek (dat houdt
kolom 2 op één scherm). Een tik op de CPU- of NVMe-tegel van een host opent
diens pop-up (`#temp-nuc` / `#temp-proxmox02`) met 4 en 24 uur.

Drempels (beide hosts): CPU 85 / 92 °C, NVMe 60 / 70 °C, belasting 70 / 90 %,
geheugen 85 / 95 %, schijf 80 / 90 %.

## Wat (nog) niet

- **Meldingen voor proxmox02.** `packages/9 - Other/Proxmox NUC.yaml` (te heet,
  kritiek, host weg) geldt alleen voor proxmox01. Zolang er niets op proxmox02
  draait is dat bewust; zet er iets belangrijks op, kopieer dan die drie
  automatiseringen met de proxmox02-sensoren.
- **De watchdog** (`packages/9 - Other/Watchdog.yaml`) kent proxmox02 niet.

## Tests

`tests/test_server_dashboard.py`:
- `test_nuc_js_gedeeld_en_generiek`: beide hosts gebruiken dezelfde JS, er staat
  geen entity-id van proxmox01 in, en elke kaart volgt alleen sensoren van de
  eigen host;
- `test_proxmox02`, `test_proxmox02_details`: de kaarten lezen de eigen
  sensoren (ook als die van proxmox01 andere waarden hebben), offline en een
  gestopt script geven een rode pil, de integratie-update staat niet bij
  proxmox02;
- `test_temperatuur_beide_hosts`: één gedeelde grafiek met CPU en NVMe van
  beide hosts, max per 10 minuten; de hostpanelen hebben er zelf geen;
- `test_live_states` (met `/tmp/states.json`): alle panelen renderen tegen de
  echte states, en elke sensor die een proxmox02-kaart volgt bestaat.
