# Proxmox-hosts

Twee Intel NUC's met Proxmox VE. Sinds 03-12-2026 samen het cluster
**`kroon18`** (2 nodes + een QDevice voor het quorum). Op het dashboard
*Server* (`dashboards/server.yaml`, kolom 2) heeft elke node een eigen paneel,
met daaronder één gedeelde temperatuurgrafiek.

| Node | Adres | Hardware | In HA sinds | Prefixen |
| ---- | ----- | -------- | ----------- | -------- |
| `intel` | 192.168.2.200 | NUC11TNKi5, 4 kernen / 8 threads | 2024 | `sensor.node_intel_*`, `sensor.proxmox_nuc_intel_*` |
| `intel02` | 192.168.2.220 | NUC12WSKi7 (i7-1260P), 12 kernen / 16 threads, 64 GB, 512 GB NVMe | 2026-12-03 | `sensor.node_intel02_*`, `sensor.proxmox_nuc_intel02_*` |

Home Assistant zelf draait als VM 106 op intel.

**De entity-id's volgen de nodenaam.** intel02 is op 03-12-2026 eerst als losse
host `proxmox02` toegevoegd en dezelfde dag hernoemd en in het cluster gezet;
alle `*_proxmox02_*`-entiteiten werden toen `*_intel02_*`. Hernoem je een node,
pas dan `dashboards/server.yaml` aan (variabelen `t`/`n`, `triggers_update`, de
grafiek en de pop-up) en draai de tests.

## Twee bronnen per host

### 1. Proxmox VE-integratie (`sensor.node_<node>_*`)

De HACS-integratie *Proxmox VE Custom* (`proxmoxve_custom`), Instellingen →
Apparaten & diensten. Die levert status, CPU, geheugen, schijf, swap,
IO-wachttijd, aantal VM's/containers, versie en de gasten zelf.

- Gebruiker: `homeassistant@pve` (realm *Proxmox VE authentication server*),
  lid van de groep `HomeAssistant`, die op `/` de rol **PVEAuditor** heeft:
  alleen lezen. Daarnaast heeft hij beheerrechten op een paar losse VM's
  (`/vms/100`, `/vms/108`, `/vms/112`, `/vms/113`). In een cluster gelden
  gebruikers en rechten voor alle nodes (`/etc/pve` is gedeeld); bij het
  aansluiten nam intel02 die van intel over.
- Wachtwoord: 1Password, item *Proxmox*, veld **homeassistant wachtwoord**.
- **Een deel van de node-sensoren staat standaard uit.** Zet voor een nieuwe
  node dezelfde aan als bij intel (o.a. `disk_used`, `disk_total`,
  `memory_total`, `swap_used`); `test_live_states` faalt als er een ontbreekt.
- **Eén integratie-item per cluster, niet per node.** Via één node ziet de API
  het hele cluster. Een tweede item (zoals het losse item voor 192.168.2.220
  van vóór het cluster) maakt van alles een dubbele `_2`-entiteit en meldt
  gasten onder een tweede naam. Het gastenpaneel ontdubbelt op VMID, dus het
  dashboard blijft kloppen, maar ruim zo'n item op: zie *Stand van zaken*
  onderaan.

Gebruiker aanmaken op een nieuwe losse host (in het cluster bestaat hij al; als root):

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

`NODE_NAME` bepaalt de entity-id's: `"Proxmox NUC (intel02)"` geeft
`sensor.proxmox_nuc_intel02_cpu_temperatuur` enz. (`NODE_ID=intel02`).

**intel draait nog de oudere versie** met vaste waarden (topic
`pve/nuc/thermal/state`, unique_id's `pve_nuc_*`, NVMe via `sensors`). Die is
bewust niet aangeraakt. Zet je hem over, gebruik dan `NODE_ID=nuc` en
`NODE_NAME="Proxmox NUC (intel)"`, anders veranderen zijn entity-id's en
breken de meldingen in `packages/9 - Other/Proxmox NUC.yaml`.

Beide hosts hebben een vermogensgrens, elk om een andere reden:

| Host | Dienst | Wat | Waarom |
| ---- | ------ | --- | ------ |
| intel (NUC11) | `cpu-thermal-cap.service` | CPU op 70%, PL1 15 W | thermal trips (uitval) |
| intel02 (NUC12) | `cpu-power-cap.service` (sinds 07-12-2026, via Ansible) | alleen RAPL: PL1 28 W, PL2 40 W | terugklokken op 100 °C |

intel02 leek dat eerst niet nodig te hebben, maar haalde onder zware belasting
(40-52 W) 97-100 °C en klokte terug: ~68.000 throttle-events op 5-12. Met
PL1 28 W / PL2 40 W bleef hij in een belastingtest (150 s alle 16 threads) op
max 73 °C, zonder throttling.

**Bron is Ansible** (sinds 07-12-2026): host-variabele `proxmox_rapl_limits`
in `inventory/hosts.yml`, uitgerold door `proxmox/host.yml`, getest met
`bash tests/proxmox-host.sh --live`. Testtabel, controle en terugdraaien staan
in `proxmox/README.md` van de Ansible-repo. Niet op de host zelf aanpassen: de
volgende run zet het terug.

### Throttle-teller op het dashboard

`throttle_events` is `package_throttle_count` van de kernel: hij telt sinds
het opstarten en wordt alleen bij een herstart weer 0. Eén hete middag bleef
daardoor dagenlang als "74.348× sinds opstart" in het oranje staan. Sinds
07-12-2026 tonen het hostpaneel en de warmtemeldingen het aantal **van
vandaag** (`sensor.proxmox_nuc_<host>_throttle_vandaag`, een `utility_meter` in
`packages/9 - Other/Proxmox NUC.yaml`): "N× vandaag" (oranje), anders
"gisteren N×" of "niet sinds gisteren". De utility_meter telt een herstart van
de host gewoon door.

Valkuil: een nieuwe utility_meter blijft `unknown` tot de bron verandert of
tot de reset om middernacht, en zonder throttling verandert de teller niet.
Het paneel laat de regel dan weg. Bij het invoeren (07-12-2026) zijn beide
meters daarom eenmalig op 0 gezet met Ontwikkelaarshulpmiddelen → Acties →
`utility_meter.calibrate` (waarde `0`).

Installeren op een nieuwe host (vanaf een machine met SSH-toegang tot beide):

```bash
H=root@192.168.2.xxx
ssh $H 'apt-get install -y mosquitto-clients'
scp docs/proxmox/nuc-thermal-log $H:/usr/local/bin/ && ssh $H chmod 755 /usr/local/bin/nuc-thermal-log
# MQTT-login overnemen van intel zonder hem te tonen, daarna de host-regels:
ssh root@192.168.2.200 'grep ^MQTT_ /etc/nuc-thermal-mqtt.env' | ssh $H 'umask 077; cat > /etc/nuc-thermal-mqtt.env'
ssh $H 'cat >> /etc/nuc-thermal-mqtt.env' <<'EOF'
NODE_ID=proxmoxNN
NODE_NAME="Proxmox NUC (proxmoxNN)"
NODE_MODEL=...
NODE_URL=https://192.168.2.xxx:8006
EOF
# service, timer en logrotate: kopieer ze van intel02 (zie de tabel hierboven)
ssh $H 'systemctl daemon-reload && systemctl enable --now nuc-thermal-log.timer'
```

## Op het dashboard

De JS van de twee NUC-kaarten (tegels en details) staat één keer in
`server.yaml` en wordt met de YAML-ankers `&nuc_js` / `&nuc_details_js`
hergebruikt. Per host verschillen alleen de variabelen `t` (MQTT-prefix),
`n` (prefix van de integratie), `titel`, `threads` en `update` (de
update-entiteit van de integratie zelf, alleen bij intel).

Onder de twee hostpanelen staat één grafiek voor beide hosts: CPU en NVMe over
24 uur, kleur per host (01 blauw, 02 paars), CPU getrokken en NVMe gestreept,
met een streeplijn op 85 °C. De hostpanelen zelf hebben geen grafiek (dat houdt
kolom 2 op één scherm). Een tik op de CPU- of NVMe-tegel van een host opent
diens pop-up (`#temp-nuc` / `#temp-intel02`) met 4 en 24 uur.

Drempels (beide hosts): CPU 85 / 92 °C, NVMe 60 / 70 °C, belasting 70 / 90 %,
geheugen 85 / 95 %, schijf 80 / 90 %.

## Stand van zaken / wat (nog) niet

- **Eén integratie-item voor het cluster (sinds 03-12-2026).** Het item van
  192.168.2.200 volgt beide nodes (`intel`, `intel02`), hun storage en de
  gasten (VM's 103-107, 110-115; containers 100, 102, 105, 108, 10443).
  *Track everything automatically* (`auto_discovery`) staat sinds 05-12-2026
  aan: een nieuwe VM of container verschijnt vanzelf in HA en op het
  dashboard, ook een test-VM. Daarvoor ontbrak de PBS (VM 115), omdat die na
  het instellen was aangemaakt. Tegelijk zijn de oude VM-nummers 100, 101,
  102 en 105 uit de selectie gehaald (dat zijn nu containers of ze bestaan
  niet meer). Daarbij verdwenen vier uitgeschakelde knoppen van het apparaat
  "QEMU scrypted (102)". De selectie wijzig je via Proxmox VE Custom →
  Configureren → change_expose. Let op: de unique_id's van gasten bevatten
  geen type (`<entry>_100_status_raw`), daarom heet container 100 nog
  `sensor.qemu_mqtt_100_*`. Het losse item voor 192.168.2.220 van vóór het cluster is
  verwijderd (gaf ~345 dubbele `_2`-entiteiten); reservekopie van de registers:
  `/config/.storage/*.bak-20261203-proxmox` op de HA-host.
- **Meldingen voor intel02 (sinds 04-12-2026).** `packages/9 - Other/Proxmox NUC.yaml`
  heeft de drie meldingen (te heet, kritiek, host weg) nu voor beide hosts,
  met "intel02" in de titel. `tests/test_proxmox_nuc.py` bewaakt dat de sets
  gelijk blijven en dat elke melding alleen de eigen sensoren leest.
- **De watchdog** (`packages/9 - Other/Watchdog.yaml`) kent intel02 niet.

## Backups (sinds 04-12-2026)

De cluster maakt elke nacht om 02:30 een versleutelde backup van alle VM's en
containers naar de Proxmox Backup Server (VM 115, 192.168.2.221, datastore op
de NAS). Opzet en beheer: `~/ansible/pbs` op tools (README daar).

`packages/9 - Other/Proxmox Backup.yaml` ontvangt de webhook van de cluster
(elke backupjob, geslaagd of niet) en van de PBS (fouten en waarschuwingen):

| Entiteit | Wat |
| -------- | --- |
| `sensor.proxmox_backup_laatste_melding` | ernst van de laatste melding (`info`/`warning`/`error`), attributen `bron`, `type`, `titel`, `ontvangen` |
| `sensor.proxmox_backup_laatst_geslaagd` | tijd van de laatste geslaagde backupjob (timestamp) |

Meldingen gaan sinds 28-12-2026 naar de inbox (zie hieronder): meteen bij een
fout of waarschuwing, en om 09:00 als de laatste geslaagde backup ouder is dan
30 uur. Outline en de backup van spiderman gebruiken dezelfde webhook.
Het webhook-id staat in `secrets.yaml` (`proxmox_backup_webhook`), niet in deze
repo.

Sinds 03-12-2026 draaien op intel02 immich, paperless, scrypted, de labelprinter
en de PBS; de warmte- en uitvalmeldingen gelden daarom voor beide hosts (zie
hierboven).

## Inbox

`packages/9 - Other/Meldingen Inbox.yaml`: `script.inbox_melding` zet de
meldingen van backups, wekelijkse updates en de NUC's in de inbox
(https://meldingen.kroon18.slimhuys.nl, VM 118; `~/ansible/meldingen` op tools)
in plaats van in de HA-app. Die inbox draait op intel02. Lukt inleveren niet,
dan stuurt het script een gewone melding naar `notify.mobile_devices_robin`. De
sleutel (`meldingen_inbox_sleutel` in `secrets.yaml`) komt er met
`bash meldingen/geheimen.sh ha` uit de Ansible-repo.

Na een wijziging: `rest_command.reload`, `script.reload`, `automation.reload`.

## Tests

`tests/test_meldingen_inbox.py`: de terugval, de sleutel in een header, geldige
JSON, en dat de omgezette packages niet meer rechtstreeks melden.

`tests/test_proxmox_nuc.py`: intel en intel02 hebben dezelfde drie meldingen
(drempels, wachttijden, ontvanger) en elke melding leest alleen de eigen sensoren.

`tests/test_proxmox_backup.py`: de webhook (alleen POST, alleen lokaal, id uit
secrets), welke ernst een melding geeft, de sensor "laatst geslaagd" (alleen een
geslaagde vzdump zet de tijd) en de controle om 09:00.

`tests/test_server_dashboard.py`:
- `test_nuc_js_gedeeld_en_generiek`: beide hosts gebruiken dezelfde JS, er staat
  geen entity-id van intel in, en elke kaart volgt alleen sensoren van de
  eigen host;
- `test_intel02`, `test_intel02_details`: de kaarten lezen de eigen
  sensoren (ook als die van intel andere waarden hebben), offline en een
  gestopt script geven een rode pil, de integratie-update staat niet bij
  intel02;
- `test_temperatuur_beide_hosts`: één gedeelde grafiek met CPU en NVMe van
  beide hosts, max per 10 minuten; de hostpanelen hebben er zelf geen;
- `test_gasten_op_nummer_ontdubbeld`: een gast die onder twee prefixen bestaat
  (twee integratie-items, of een nieuwe naam) staat één keer in de lijst;
- `test_live_states` (met `/tmp/states.json`): alle panelen renderen tegen de
  echte states, en elke sensor die een intel02-kaart volgt bestaat.
