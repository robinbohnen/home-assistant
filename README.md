[![GitHub stars](https://img.shields.io/github/stars/robinbohnen/home-assistant.svg?style=plasticr)](https://github.com/robinbohnen/home-assistant/stargazers)
[![GitHub last commit](https://img.shields.io/github/last-commit/robinbohnen/home-assistant.svg?style=plasticr)](https://github.com/robinbohnen/home-assistant/commits/master)
[![HA Version](https://img.shields.io/github/v/release/home-assistant/core?logo=github&label=Running%20Home-Assistant&color=darkblue)](https://github.com/home-assistant/home-assistant/releases/latest)
[![HA Community](https://img.shields.io/badge/HA%20community-forum-orange)](https://community.home-assistant.io/u/robinbohnen/summary)


# Overview
My personal [Home Assistant OS](https://home-assistant.io) configurations (VM on Proxmox) with a lot of automations. These are my active automations and configurations that I use every day. Updated frequently as I add more devices and come up with more and more complicated ways to do simple tasks.

# <a name="menu">Menu</a>
 | Menu |
 | ------------- |
 | [Repository layout](#layout) |
 | [Hubs](#hubs) |
 | [Lights](#lights) |
 | [Locks](#locks) |
 | [Media](#media) |
 | [Network](#network) |
 | [Cameras](#cameras) |
 | [Climate](#climate) |
 | [Other Hardware](#other) |
 | [Virtual Machines](#vms) |
 | [Home Assistant Integrations](#haintegrations) |
 | [HACS Integrations](#hacsintegrations) |

## <a name="layout">Repository layout</a>

| [Menu](#menu) |

Nothing lives in `automations.yaml` or `scripts.yaml`; those exist only to keep the
UI editors happy. Everything is YAML, split per room.

| Path | What lives there |
| ------------- | ------------- |
| `configuration.yaml` | Core config only. All entities and automations come in via `packages/`. |
| `packages/` | Grouped per floor and room, e.g. `0 - Ground Floor/Livingroom/Lights.yaml`. `9 - Other/` holds the house-wide packages: climate, energy, presence, alarm, ventilation, watchdog. |
| `blueprints/automation/robin/` | Own blueprints. `motion_light.yaml` drives the motion lighting in nine rooms; a room package only supplies the sensor, the lamp and its exceptions. |
| `custom_templates/` | Jinja macro libraries. `klimaat.jinja` is the single decision table for all sun shading — the one place to change behaviour; `brandweer.jinja` is the single place where the quirks of the PreCom staffing webhook are handled. Note: edits here need a **full restart**, a YAML reload is not enough. |
| `dashboards/` | Lovelace in YAML mode. `overzicht/` is the wall panel (split per column), plus separate views for Kamers, School, Klimaat, Accu, Omvormer, Systeem, Camera's, Kalender and a Nest Hub cast target. Since 7-11-2026 Kamers, School, Klimaat, Accu, Omvormer and Systeem share the look of the Server dashboard (see `docs/dashboard-stijl.md`). `server.yaml` is a dashboard of its own (*Server*: NUC, server rack, NAS, VMs, backups, UPS). |
| `custom_sentences/nl/` | The sentences behind the house's own Assist intents. Matched literally — what isn't in there isn't understood. Needs a **full restart** as well. |
| `docs/` | Design notes. `klimaatregie.md` explains the five layers of the climate control and why each rule exists; `spraak.md` does the same for the voice satellite; `dashboard-stijl.md` is the style guide of the dashboards in Server style; `proxmox.md` describes the two Proxmox hosts, how they feed Home Assistant and how to add one. |
| `export/keba-p40/` | Portable copy of the KEBA P40 Pro smart-charging logic (Modbus, price-based charge plan, the "when must it be ready?" question on plug-in) for another Home Assistant with the same wallbox. Everything house-specific sits in one adapter block marked `VERVANG`; see its `README.md` (Dutch). The original stays `packages/3 - Outside/Carport/KEBA P40 Pro.yaml` — port improvements across. |
| `tests/` | Offline tests that run without Home Assistant. |

Run the tests before restarting after a climate change:

```bash
python3 -m venv .venv && .venv/bin/pip install jinja2 pyyaml pytest
.venv/bin/python -m pytest tests/          # all of them
.venv/bin/python tests/test_klimaat.py     # or one on its own, with its full output
```

On the Mac the repo lives on an SMB share, which does not support symlinks, so keep the venv outside the repo.
The pre-push check (Kwaliteit/repos.json) runs the whole suite on every `git push` with this one:

```bash
V=~/.local/share/kwaliteit/venvs/HomeAssistant
uv venv --python 3.13 "$V" && uv pip install --python "$V/bin/python" jinja2==3.1.6 pyyaml==6.0.4 pytest==9.2.0
"$V/bin/python" -m pytest -q -p no:cacheprovider tests/
```

The tests that render a card start `node` from a local working directory (`NODE_CWD` in `tests/sv_render.py`):
with the working directory on the share, merely starting node took 8–15 s (measured 14-12-2026), which made a
full run last over an hour.

It puts the decision table through 80+ scenarios (summer, winter, night, storm, rain,
absent, manual override, and the anti-cycling rules of the air conditioners) and checks
that every zone and every AC unit has its helpers, its sensors, its entry in the
executor's trigger lists and a row on the Klimaat view.

`tests/test_brandweer.py` does the same for the fire brigade staffing webhook: it runs
the real payload from the API spec through `custom_templates/brandweer.jinja` and checks
the notification text, the shortfall counting and the edge cases (a team missing because
PreCom was unreachable, names with double spaces, "reserve A" not being a person).
That webhook now fires on every PreCom change, not just on a status switch, so the
sensors and dashboards follow every change while the phone is only pushed when the
status itself flips — `status_veranderd` in the payload is what makes that distinction.

`tests/test_brandweer_webhook.py` reads the `variables:` block of the
`brandweer_webhook_main` automation straight out of the YAML (no copies that can
drift) and checks what the webhook derives from a P2000 payload: which body gets
stored, which text is spoken, and whether a call is a follow-up alarm — that last
one decides whether the yearly call counter ticks.

`tests/test_brandweer_auto_voorverwarmen.py` (20-12-2026) reads the `variables:`,
condition and actions of `brandweer_start_car_hvac` out of the YAML and checks what
happens on a call. Backup roster: A → B, B → C, C → A; the third crew is "free". On
duty: always preheat. Backup crew: only when the duty crew is short. Free crew: only when
both the duty crew and the backup crew are short. "Short" means fewer than 8 available or
PreCom status `krap`/`onderbezet`. Unknown data (status.php down, crew unreadable) counts
as "probably called". When not on duty but probably called, a time-sensitive push
("mogelijk moet jij ook", with the reason) goes out too, regardless of whether the car is
home; the car conditions (home, battery > 30%, cold or damp) only gate the preheating.

`tests/test_keba_export.py` (15-11-2026) guards the portable wallbox package in
`export/keba-p40/`: nothing of this house may leak into it (car, price sensors, notify
group, wallbox IP), every `VERVANG` placeholder sits in an adapter line, every entity it
references is created by the package itself, the Modbus registers match the original,
and the charge plan, stop rule and deadline buttons behave as they do here.

`tests/test_veelgebruikers.py` (9-12-2026) renders the real `sensor.veelgebruikers`
template from `packages/9 - Other/Veelgebruikers.yaml`. Only Shelly Pro 4PM group meters with a
single appliance on them may be in that list (server cabinet, heat pump outdoor unit, attic air
conditioner, oven since 21-12-2026), and each replaces the plug or VR940 reading of that same appliance, so nothing is
counted twice. Since 2-1-2027 the washing machine and dryer are also read from their group
meters. The four Powercalc groups (outdoor lights, indoor lights, Sonos, the plugs' own use)
are estimates and leave out whatever sits behind a metered plug; see `docs/powercalc.md`. With
a fresh `/tmp/states.json` a row whose sensor no longer exists fails the test.
Groups with several appliances must stay out. It also checks that a group
meter's negative idle noise (-1.3 W) counts as 0 W instead of "not reporting", and that every
row has its own name.

`tests/test_laundry.py` (2-1-2027) replays the washing machine and dryer "running" sensors from
`packages/0 - Ground Floor/Garage/Laundry.yaml` on power series as the group meters measured
them: a dip inside a program must not split a wash, two washes five minutes apart must give two
notifications, and a lost meter is not a finished wash.

`tests/test_groepen.py` (9-12-2026) does the same for `sensor.groepen`
(`packages/9 - Other/Groepen.yaml`): every group meter side by side, with `ongemeten_w` =
house consumption minus the groups (the three-phase groups plus measurement error), never
below 0 and `none` when the house figure is missing. It also guards that only the
single-appliance groups appear in both packages. A new group meter goes into Groepen.yaml;
take its switch out of Assist too, because a new 4PM is exposed by default and that switch
cuts the whole group. Since 21-12-2026 there are sixteen (four 4PMs; the fourth covers groups
9-12: technische ruimte zolder, keuken aanrecht, oven, quooker/vaatwasser). With a fresh
`/tmp/states.json` the live test also fails when HA has a group meter (a `_overstroom`
sensor in garage or meterkast) that is missing from Groepen.yaml, so a fifth 4PM is noticed.

`tests/test_groepen_popup.py` (10-12-2026) runs the button-card JS of the GROEPEN block in
the energy popup (`dashboards/home/overzicht.yaml`, right under VEELGEBRUIKERS) in node: one
row per group that draws power, highest first, groups at 0 W together on one line, and
"3-fase en niet gemeten" as the last row, all scaled on the house like VEELGEBRUIKERS.
`tests/test_veelgebruikers.py` also covers `sensor.warmtepomp_binnen_vermogen`: the VR940
reading minus the outdoor-unit group meter, so the indoor part of the heat pump (mostly its
electric element, on a three-phase group without a meter) stays visible without counting
the compressor twice.

`tests/test_kamers.py` does the same for `custom_templates/kamers.jinja`: it runs
the room measurement table against the real entity ids listed in that table, so a
renamed thermometer or a room that silently falls back to "any sensor in the area"
shows up here instead of on the dashboard.

`tests/test_spraak.py` renders every spoken answer of the voice satellite against
stubbed sensors — including the cases you would otherwise only hear when they go wrong
(a staffing webhook that has been silent since the restart, `very_low` as a tariff
level, the reverse-wired sun screen) — and checks that every sentence still has an
intent and every intent still has a sentence. This one needs `pyyaml` too.

`tests/test_frontend_resources.py` guards the dashboard resources. Since 5-11-2026
they load from `/local/community/` instead of the old HACS path `/hacsfiles/` (the
Marketplace only serves that for compatibility and raises a repair issue for it). The
test fails on any `/hacsfiles/` URL, and on a module in `frontend.extra_module_url`
whose URL differs from its entry in `dashboards/resources.yaml` by even one character,
because then the browser runs card-mod or kiosk-mode twice. It also fails on an own module
in `www/` that `.gitignore` ignores (everything is ignored except an allowlist): such a
file never reaches the server, which is how `sv-kit.js` left every Server-style panel
empty on 7-11-2026.

`tests/test_button_card_klikbaar.py` (7-11-2026) walks every dashboard, with the templates
of `overzicht_templates.yaml` resolved. button-card puts `pointer-events: none` on a card
whose tap, hold and double-tap actions are all `none`, and then every `onclick` in its
HTML (more-info, opening a pop-up) silently does nothing. That broke the Server
dashboard, the Omvormer page and the old `ov_uitlegtabel` template (now `sv_uitlegtabel`). The test fails on such a
card unless it sets `- pointer-events: auto` under `styles: card:` (inline wins over the
class), or every clickable element sets `pointer-events:auto` itself, as
`dashboards/home/systeem.yaml` does.

`tests/test_langzame_covers.py` guards the slow roller shutters. Overkiz drops its
`cover.*_low_speed` entities in HA 2027.5 in favour of `speed: slow` on the normal cover.
A cover group and the dashboard cards cannot pass that option, so
`packages/9 - Other/Covers.yaml` defines six template covers `cover.*_langzaam` that
mirror the normal cover and always drive it with `speed: slow`. The test fails on any
leftover `_low_speed`, on a `_langzaam` id that is used but not defined, on a
template cover that drives the wrong entity or forgets `speed: slow` on open, close or
position, and on a slow cover group with a fast member.

`tests/test_deurbel.py` guards the doorbell. UniFi Protect drops
`binary_sensor.g4_doorbell_voortuin_doorbell` in HA 2027.1, so the Sonos chime, the
bedroom lights and `binary_sensor.deurbel_recent` now trigger on
`event.voortuin_g4_doorbell_voortuin_deurbel` with the `event.received` trigger
(`event_type: ring`). Unlike a plain state trigger on an event entity, that one does
not fire when the entity comes back from `unavailable` after a restart. The test fails
on any leftover use of the binary sensor and on a doorbell trigger that is not exactly
that.

`tests/test_protect_entiteiten.py` (30-12-2026) guards the UniFi Protect entities after
the integration was added again from the UNVR. Entity ids are now
`<area>_<device>_<entity>`, and the test fails on any leftover old id, on a camera from
the wrong room, and (with `/tmp/states.json`) on an id that does not exist live. It also
renders the condition of the fingerprint automation: the front door only opens on a
fresh, identified scan (state is a timestamp less than 60 seconds old that differs from
the previous one), never on old attributes that come back after a reload.

`tests/test_superlink.py` (31-12-2026) guards the switch from Zigbee and Matter to UniFi SuperLink: 12 doors and
windows (`binary_sensor.<area>_usl_entry_<spot>_contact`) and 12 motion sensors
(`binary_sensor.<area>_usl_motion_<spot>_beweging`). The old ids must not come back, nothing may be listed twice,
and the new ids must exist live. These sensors belong to the alarm of UniFi Protect, not to Alarmo.

`tests/test_protect_alarm.py` (31-12-2026) guards the link from Alarmo to the alarm of UniFi Protect
(`alarm_protect_follows_alarmo` in `packages/0 - Ground Floor/Hallway/Alarm.yaml`): away arms the profile "Away", home
or night arms "Night", off disarms both. A restart of HA switches nothing. It tries twice; if Protect still does not
follow, the adults get a critical push. The link is one way: arming in the Protect app does not change Alarmo. Which
sensors a profile watches, the entry delay and the siren are set in Protect; HA cannot read them. To stop the link,
turn off the automation "Hallway Alarm - Protect volgt Alarmo".

**Moved a sensor?** HA keeps the entity id of the old spot. Rename it in Protect, reload the Protect integration in
HA, give the entities the id of the new spot and the device its short name (Protect "USL Entry Entree Voordeur" is
"Entree Voordeur" in HA). `sensor.watchdog_superlink_plek` compares both names and sends a message when they differ.
HA only sees a new Protect name after reloading the integration or a restart.

**Deploying a dashboard change:** HA keeps a YAML dashboard in memory and only looks at the date of the main file, not
at the files it includes. After `git pull` on HA also run `touch ui-lovelace.yaml dashboards/server.yaml` and refresh
the browser; without it the old dashboard stays (31-12-2026: doors and windows missing from the pop-up).

`tests/test_presence.py` (30-12-2026) guards `Presence.yaml`: GPS decides who is home (Wi-Fi alone
never does), and the Wi-Fi trackers it uses must exist in HA. A new phone gets a new tracker name, and
HA may add it disabled: enable it and update `Presence.yaml`.

`tests/test_rookvermoeden.py` (30-12-2026) guards the early smoke warning for the garage
and the meter cupboard (`packages/9 - Other/Rookvermoeden.yaml`). The UP Air Quality
sensors moved to the UNVR and are now called `sensor.<room>_up_air_quality_<room>_*`. A
wrong id does not raise an error, the template just says "no smoke", so the test renders
the thresholds per room and checks (with `/tmp/states.json`) that every sensor is live.

`tests/test_luchtreiniger.py` reads the air purifier blueprint for the kids' rooms
and works out which branch wins when someone switches the purifier on: during the
evening wind-down or bedtime it has to go straight back off with a notification,
except when nobody is home (then the switch-on came from the blueprint itself), and
in daytime nothing happens. It also checks that both rooms pass a notification.

`tests/test_slaapkamer_luchtreiniger.py` (10-12-2026) covers the master bedroom, which got
the same air purifier rule and the same Alpstuga multisensor as Maxi's room. The purifier
uses the same blueprint with the bedroom's own bedtime helpers
(`packages/1 - First Floor/Bedroom/Bedtime.yaml`), only `input_boolean.klimaat_wakker` as the
wake-up flag and no notification. The display automation must stay identical to Maxi's apart
from the entity ids. The bedtime sensor is rendered for weekdays, the weekend, the morning
until the house reports awake, and helpers that are not set yet (00:00 falls back to 22:30).
It also checks that climate control, the room tiles, the attic air conditioner average and the
dashboards all read the multisensor, with the old Timmerflotte only left as a fallback.

`tests/test_mini_multisensor.py` (10-12-2026) does the same for the Alpstuga in Mini's room,
connected the same day: its display automation must equal Maxi's apart from the entity ids
(it uses Mini's existing `binary_sensor.slaapkamer_mini_slaaptijd`), and climate control, room
tiles, the attic average and the dashboards read the multisensor instead of the Timmerflotte.

`tests/test_achtertuin_stekkerdozen.py` (22-11-2026) covers the power strips under the
backyard canopy (`switch.achtertuin_achtertuin_overkapping_stopcontact_stekkerdozen`): they
follow `light.achtertuin_lampen` on and off through one follower automation in
`packages/3 - Outside/Backyard/Lights.yaml`, so every place that switches the garden lights
(blueprint, alarm, buttons, routines, dashboard) takes them along. `unavailable` changes
nothing, and they do not switch on while a child's door attention signal is breathing the
canopy spot (`timer.kinderdeur_attentie_bezig` active).

`tests/test_woonkamer_kerstboom.py` (28-11-2026) covers the Christmas tree socket in the
living room (`switch.woonkamer_woonkamer_stopcontact_kerstboom`): it follows the living room
lights through one follower automation in `packages/0 - Ground Floor/Livingroom/Lights.yaml`.
On as soon as either group (`light.woonkamer_lampen` or `light.woonkamer_spots`) is on, off
only when both are off. `unavailable` of a group changes nothing, and an unreachable socket
(unplugged after Christmas) gets no command.

`tests/test_slaapkamer_mini_draaiknop.py` (01-12-2026) covers the IKEA BILRESA scroll wheel
in Mini's bedroom (Matter, nine `event.slaapkamer_emma_slaapkamer_mini_draaiknop_knop_*`
entities: per channel clockwise, counter-clockwise, press). The automation
`bedroom_mini_draaiknop` in `packages/2 - Second Floor/Bedroom Mini/Lights.yaml` makes all
three channels do the same: clockwise brightens `light.slaapkamer_mini_lampen` by 5% per
detent (and switches it on when off), counter-clockwise dims it but never below 1% and never
off, pressing toggles. `long_press`/`long_release`, an unreachable lamp group and
`unknown`/`unavailable` of the wheel do nothing.

`tests/test_deursensoren_matter.py` (16-11-2026) guards the switch of the bathroom door
and Maxi's door from Zigbee (zigbee2mqtt) to Matter: `binary_sensor.badkamer_deur_contact`
became `binary_sensor.badkamer_badkamer_deur_deur` (since 31-12-2026 SuperLink) and `binary_sensor.slaapkamer_maxi_deur_contact`
became `binary_sensor.slaapkamer_logan_slaapkamer_maxi_deur_deur`. An automation on an entity
id that no longer exists breaks silently, so the test fails on any leftover reference to the
old ids in packages, blueprints, dashboards and templates (comments may still mention them),
and checks that every place that relies on these doors uses the new ones.

`tests/test_rackventilatie.py` (14-11-2026) covers the server rack fans when the rack's
own temperature sensor has been silent for half an hour. They used to switch on blindly
and could not switch off again; now `binary_sensor.serverrack_apparaten_warm` (in
`packages/9 - Other/Ventilation.yaml`) decides from the NAS temperatures: on
when one device reaches its on-limit (just below the orange limits of the Server
dashboard), off once everything has been below its off-limit for half an hour. Only if
those devices report nothing either do the fans still run blind. The test runs the
sensor's hysteresis and every branch of the automation, including manual override and
the behaviour when the rack sensor does report. Since 30-12-2026 the NUC no longer counts:
its temperature does not respond to the rack fans, yet its NVMe kept them running most
of the day in a 22 °C rack. It keeps its own heat alerts (`Proxmox NUC.yaml`). The disk
limits went from 42/40 to 44/42 °C, and on 1-1-2027 to 46/43: without fans the disks settle around 43 °C, so 44 switched
the fans on about 30% of the time for nothing (orange on the dashboards moved from 45 to 47). Since 1-1-2027 the rack temperature is `sensor.serverrack_temperatuur`: the warmest
of the Zigbee and the SuperLink sensor, or the one that still reports. With the fans off Zigbee reads about 1.5 °C
higher, so the limits stay valid. The Server dashboard also shows both sensors separately (rack panel, 24-hour graph
and pop-up), so they can be compared; a sensor that drops out reads *weg* there.

`tests/test_motion_light_vangnet.py` (13-11-2026) covers the optional safety net
(`vangnet_na`) in `blueprints/automation/robin/motion_light.yaml`. Normally a motion
light only goes off after a clean `on` → `off` of its motion sensor, so a lamp switched
on some other way (Mini's door, the dashboard, voice) or a sensor that drops out while
`on` left the light burning. With `vangnet_na` set, a template trigger switches it off
once the lamp has been on and the sensor quiet (or unavailable) for that long. It is
off by default. Since 1-1-2027 every room on this blueprint uses it (toilet, hallway and
closet 5 minutes; landings, bathroom and garage 10; playroom 15): a door switches the lamp
on, but a short visit the sensor missed left the toilet light on for almost four hours.
The office does not, so a dead sensor cannot leave someone at the desk in the dark. The test renders the trigger template from the blueprint through 16 scenarios and
checks that only the off branch handles it and that the attic enables it.

`tests/test_zon_filter.py` runs the read-error filters on the solar feed. Since
4-11-2026 the sun comes from Solarman again, per string (`sensor.zon_vermogen_zw` from
PV1, `sensor.zon_vermogen_o` from PV2, `sensor.zon_vermogen_nu` is their sum). It
checks: zero below -3° sun elevation, the previous value above 1.3 × the string's peak
power or below zero, a fresh 0 W after more than 150 W held as a read error for up to
90 seconds (about 11% of the samples on 4-11 were such zeros), and that the kWh
counters `sensor.zon_energie_totaal` and `sensor.accu_geladen_totaal` never go down and
never swallow a jump the panels or the battery could not have made. Since 5-12-2026 it
also pins the peak power of each string to the panel list (PV1 = carport + rear attic
roof, 10,420 Wp; PV2 = front attic roof, 3,540 Wp).

`tests/test_zonverwachting.py` (5-12-2026) checks that the three solar forecast totals
(`sensor.forecast_solar_production_today`, `_today_remaining`, `_tomorrow`) add up all
three Forecast.Solar arrays (carport 10°/243°/5,920 W, front attic 45°/81°/3,540 W, rear
attic 45°/261°/4,500 W), each with the right period, and go unavailable when one array
has no value.

`tests/test_huis_verbruik.py` checks `sensor.huis_verbruik` (since 4-11-2026 one
snapshot from one Solarman round): grid (the Deye's own CT) + sun − battery, with those
three as attributes on the sensor so the energy cards always show them from the same
moment and they always add up; the fallback to the P1 meter when Solarman is silent
(then a new value only every 5 s, state and attributes held in between), the battery
hiccup hold, the one-second trigger, and that the 120 s average is gone.

`tests/test_solarman_watchdog.py` (8-11-2026) covers the Solarman watchdog in
`packages/9 - Other/Solarman.yaml`. When ha-solarman gets stuck, only reloading the
integration brings it back; the watchdog does that itself. `binary_sensor.solarman_storing_ruw`
(recomputed every minute by the macro in `custom_templates/solarman.jinja`) is on when
`binary_sensor.inverter_connection` is not `on`, or when none of four always-moving
sensors (grid voltage, grid frequency, battery voltage and power) has reported for five
minutes. After ten minutes (short drops of up to ~9 minutes heal on their own) the
automation reloads the config entry through the entity, at most twice per round, one round
per hour, for at most six hours. It notifies only when reloading does not help, or when a
later round does bring it back. The test runs the macro against fake states and checks the
automation's structure, including that this package never writes to the inverter's
`number.`/`select.`/`switch.`/`time.inverter_*` registers (those belong to MarkeDroid).

### Dashboards in Server style (7-11-2026)

Kamers, School, Klimaat, Accu, Omvormer and Systeem look like the Server dashboard: a
panel view with three columns of panels, each with a small uppercase title and a status
badge, one large coloured number, tiles and compact two-column rows; temperatures and
power open a Bubble Card pop-up with the last 4 and 24 hours. The building blocks live in
`www/sv-kit.js` (loaded through `frontend.extra_module_url` *and* `resources.yaml`, same
URL; bump `?v=` after a change) and the button-card templates `sv_html` / `sv_paneel`;
the style guide is `docs/dashboard-stijl.md`. Overzicht, Nest Hub, Kalender and Camera's
are deliberately left as they were. `tests/test_sv_kit.py` covers the kit (only an entity
id, `#hash` or `/path` ever becomes an `onclick`; escaping; same markup as server.yaml),
and `tests/sv_render.py` is the shared helper that runs a panel's JavaScript in node with
the kit and the templates loaded. Per page:

`tests/test_kamers_pagina.py` covers Kamers: one panel per floor (template
`kamer_verdieping`, rooms taken from `verdieping` in the KAMERS table of
`custom_templates/kamers.jinja`, so a new room appears by itself) with a badge per floor
and three compact lines per room, plus a maintenance panel for unlinked sensors. Tapping
a room opens its pop-up `#kamer-<slug>` (underscores become hyphens) with every reading
and the entity that supplied it. Room temperatures deliberately get no 4/24-hour graph
pop-ups: seventeen hidden graphs would fire history queries on every page load. The test
checks that every floor has a panel and every room a pop-up, the badge and colouring
rules, the behaviour without `sensor.kamers`, and escaping.

`tests/test_klimaat_pagina.py` and `tests/test_school_pagina.py` cover Klimaat and School.
Klimaat: regime and switches, the zones (advice, reason, blocking, actual position), one
panel per air conditioner, Maxi's room air, and sun and outside; pop-ups hold the 4/24-hour
graphs, every `input_number` (`#klimaat-instellingen`) and the per-zone manual flags
(`#klimaat-uitzonderingen`). The test checks that every entity of the old view is still
shown and still controllable. School keeps one block per child (`school/logan.yaml`)
next to a shared column; rosters, homework, grades and absences are still rendered by the
macros in `custom_templates/school.jinja` (tested by `tests/test_school.py`), now inside
Server-style panels, and the page test checks that every macro, entity, calendar and
visibility condition survived. Since 25-11-2026 (magister_school v2.4.0) the shared column
has a *Berichten van school* panel that only appears when there are unread messages or
announcements (`sensor.magister_data_ongelezen_berichten` / `_mededelingen`); it lists the
five newest with subject, sender and time. Subject and sender live only in attributes the
recorder does not keep.

`tests/test_accu_pagina.py` and `tests/test_omvormer_pagina.py` cover Accu and Omvormer
(both read-only). Accu shows the charge large in the colour of its direction, the state of
the cells, today's charge over the quarter-hour prices and the backup-power estimate.
Omvormer shows NU and IN ORDE? in one panel (both strings on the solar tile, grid voltage,
frequency and inverter temperature from the Deye, the alarm line, which source went
silent), MarkeDroid's decisions, the phases, and the raw Solarman values in two-column
tables (template `sv_uitlegtabel`). No MarkeDroid measurement is left on the page. The
tests check every pop-up hash exists with matching 4 h and 24 h series and, with
`/tmp/states.json` present, that every entity used exists.

`tests/test_systeem_pagina.py` covers Systeem: STORINGEN (unavailable entities in four
buckets; only faults count in the badge, grouped per device, "since restart" correction via
`sensor.home_assistant_gestart`), BATTERIJEN (nearly empty and silent per device),
WAAKHOND (critical sensors and backup age) and MATTER (oldest report first). Device rows
link to the device page, loose entities to more-info; names from the registry are escaped.

`tests/test_accu_stroommeting.py` checks `binary_sensor.accu_stroommeting_verdacht`
and the notification behind it (since 29-10-2026): MarkeDroid is on `eigen_verbruik`,
the house draws more than 200 W from the grid and the battery stays within ±100 W for
ten minutes, so the current measurement is not working. It covers every other control
mode, the car charger (on the grid side, so it doesn't count), a nearly empty battery,
a silent source, the twelve-hour brake and the message text, which since 4-11-2026 also
says what the Deye's own CT measures at the connection. Since 14-11-2026 it also covers
`binary_sensor.omvormer_meter_storing`, the direct meter status: the Deye itself reports
"Meter communication failure" in `sensor.inverter_device_alarm` (otherwise "OK"). When
that is on, the inferred sensor above stays off (the cause is known and the inverter
notification already explains it), so it only remains as a safety net for what the
Deye does not report: a meter that talks but misses the load, or a control mode that
does nothing.

`tests/test_warmtepomp_rem.py` checks the heat pump brake in
`packages/9 - Other/Warmtepomp.yaml` (since 29-10-2026): while MarkeDroid holds the
battery (`vasthouden`) and the tariff is `high`, `very_high` or `peak`, the Vaillant is
limited to 250 W over EEBUS; any other known mode or a cheaper tariff lifts it. A silent
MarkeDroid or a missing tariff leaves the limit as it is. It also checks the order of
the service calls (the 250 W value before the switch, which the add-on requires), that
the ten-minute check restores a limit the add-on dropped after 240 minutes, and that it
never removes a limit someone set by hand.

`tests/test_nest_hub_markedroid.py` runs the price strip of the ENERGIE · NU card on the
Nest Hub and checks the MarkeDroid line underneath: the same words and colours as on the
Overzicht, red when silent, hidden without a mode field, and still shown when there are
no prices. It also checks the battery tile next to it: the battery power in kW as the big
number (without a sign — the label says charging or discharging) with the charge level
small behind it.

`tests/test_nest_hub_entity.py` guards the Nest Hub's entity id: since 13-12-2026 it is
`media_player.woonkamer_woonkamer_google_nest_hub` (was `media_player.woonkamer`). The old
id may not appear in any package, blueprint or dashboard, the always-cast automation in
`packages/0 - Ground Floor/Livingroom/Cast.yaml` must use the new one (everything else
goes through its `hub` variable), and with `/tmp/states.json` present it checks that the
new id exists live and the old one is gone.

`tests/test_slzb_adres.py` guards the address of the SLZB-MR3 (Zigbee + Thread): since
13-12-2026 it is `192.168.30.175` on the IoT VLAN (was `192.168.2.207`). The old address
may only appear as history; the ZNP ping in `Zigbee.yaml` and the OTBR notes and SLZB log
URL in `Thread.yaml` must use the new one. The address itself is configured outside this
repo (SMLIGHT integration, OTBR add-on, Zigbee2MQTT on .203); the header of
`packages/9 - Other/Zigbee.yaml` lists those places.

`tests/test_klok_net.py` renders the clock app `net` from `custom_templates/klok.jinja`:
what goes over the P1 meter right now, import or export. It checks the arrow and colour
per direction, that the label never runs into the pylon icon or the indicator dots up
to 99 kW, that a silent meter removes the app, and that the once-a-second refresh loop
in `packages/9 - Other/Klokken.yaml` knows all three clocks and stops when the app
leaves the screen.

`tests/test_klok_indicatoren.py` covers indicator 3 on the clocks: what MarkeDroid is
doing with the battery (`sensor.markedroid_regie`), in the colours of the MarkeDroid
app. It checks every mode's colour, that "stop managing" and a silent MarkeDroid turn
the dot off, that all three clocks get it, and that the solar and battery bars now end
at x=29 so they no longer run under the dot.

`tests/test_server_dashboard.py` covers the Server dashboard (`dashboards/server.yaml`,
sidebar entry *Server*, admins only, hooked in under `lovelace: dashboards:` in
`configuration.yaml`). That page shows both Proxmox NUCs, nodes `intel` and `intel02` of the
cluster `kroon18` since 3-12-2026 (temperatures, CPU, memory, system disk, throttling, and one
shared 24-hour temperature graph for both; see `docs/proxmox.md`), the server rack in the garage (temperature
at a glance plus a 24-hour graph of rack, garage and fan run time), the NAS, every VM and
container, and the backups. Since 7-11-2026 the NAS panel (column 1, it sits in the same
rack) reads the UniFi UNAS Pro 8 through the HACS integration
[unifi_unas](https://github.com/cardouken/homeassistant-unifi-unas): free space and RAID
health, CPU, memory and fan, the eight drive bays with temperature and status, and a few
rows; rows that only report a problem (Immich mount, monitor scripts, a share above 80% of
its quota) appear only when there is one. The UNAS backup tasks show up as chips under
*Back-ups* and are found by prefix, so a new task appears by itself. Since 14-12-2026 a *UPS* panel
(bottom of column 3) shows the rack UPS (Ubiquiti UPS 2U, "Ups2Ugarage"): battery level, mains or
battery (with the time it switched), runtime left, load and in/out voltage. It reads NUT
(`sensor.garage_ups2ugarage_*`) first and falls back to the UniFi entities (`sensor.garage_ups_2u_garage_*`); the
badge comes from the NUT status codes (OB, LB, RB, OVER, OFF, BYPASS). The notifications for the same
UPS live in `packages/9 - Other/UPS.yaml` (since 14-12-2026, tests in `tests/test_ups.py`): *on battery*
(after one minute of OB, so the weekly self-test stays quiet), a critical *almost empty* (LB or 10 min
runtime or less; the Proxmox hosts, and Home Assistant with them, shut down at 5 min via upsmon,
Ansible `proxmox/nut.yml`), *power back*, *restarted after a power cut* (on HA start), *UPS unreachable*
(then the hosts cannot shut down cleanly either) and *replace battery* (RB). Note the NUT entity ids are
uneven: some carry `garage_` (area), some do not (`sensor.ups2ugarage_batterijduur`). Since 14-11-2026 the
same goes for VMs and containers: the panel finds every Proxmox guest by its
`sensor.qemu_*_<nr>_status` / `sensor.lxc_*_<nr>_status` and takes its name from the
device, the friendly name or the entity id. The hand-kept `gasten` list in the dashboard
only corrects names that are wrong (the Proxmox integration kept old entity ids when
guests were replaced) and sets the order; a listed guest that no longer exists drops
off instead of counting as "off", and `negeren` hides guests on purpose. Its *Ventileren* block (since 7-11-2026 at the bottom of the rack panel, so the whole
page fits on one 1080p screen without scrolling) runs the rack fans for 1, 2, 4 or 8
hours through `script.ventilation_serverrack_handbediening`, which since 6-11-2026 takes
`stand: aan|uit` next to `uren` (without `stand` it still toggles, as the button on the
overview always did). The test checks the hook-up, that every fan button passes
`stand: aan` and an hour count the script accepts, renders the script's choice with
Jinja, and runs the JavaScript of each panel in node against normal, hot, critical and
missing sensors, and guards the compact layout (fans inside the rack panel, low graphs,
detail rows in two columns). Every temperature on the page (rack card, NUC CPU/NVMe tiles, NAS CPU tile,
each drive bay) opens a Bubble Card pop-up (`#temp-rack`, `#temp-nuc`, `#temp-nas`) with
that group over the last 4 hours (raw) and 24 hours (max per 10 min); the test checks that
every hash has a pop-up and, against a live dump, that every NAS drive is in it. Since
7-11-2026 the NAS has two NVMe slots: the panel finds every `sensor.unas_garage_nvme_<n>_*`
by itself (note: a different prefix than the other UNAS sensors) and shows them right of the
eight bays (temperature warn at 60°, critical at 70°, like the NUC's NVMe; red when
`available_spare` drops to its threshold, orange/red at 80/90% `percentage_used`); their
pop-up series (`nvme_0_temperature`, `nvme_1_temperature`) are checked against the next dump.
Note: button-card sets `pointer-events: none` on a card without an action of its own
(`tap_action: none`), which silently kills every `onclick` in its HTML; the HTML panels
therefore set `pointer-events: auto` on the card, and a test guards that. It needs `node` next to `pyyaml` and `jinja2`.

On the wall panel (KLIMAAT, right column) the row *Server* (was *Serverrack*, since
7-11-2026) sums up rack, NUC and NAS in one line: rack temperature, NUC CPU and free space
on the NAS, with a badge that says `in orde` or the worst problem (`NAS RAID`,
`schijf 3 +1`, `NUC heet`, …) using the same thresholds as the Server dashboard. A running
manual fan override still shows (`hand · aan`). Tap opens the Server dashboard, hold is the
fan override. `tests/test_server_mini.py` covers every problem and the empty case.

## <a name="hubs">Hubs</a>

| [Menu](#menu) |

| Device  | Quantity | Connection | Home Assistant | Notes |
| ------------- | :---: | ------------- | ------------- | ------------- |
| [SLZB-MR3](https://smlight.tech/product/slzb-mr3/) | 1 | Ethernet | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Used to control all Zigbee smart bulbs and Blinds. |
| [Somfy Tahoma](https://amzn.to/4fkzKee) | 1 | Ethernet | [Overkiz](https://www.home-assistant.io/integrations/overkiz/) | Used to control Somfy accessories like rollerblinds and sunscreens. |

## <a name="lights">Lights</a>
| [Menu](#menu) |

| Device  | Quantity | Connection | Home Assistant | Notes |
| ------------- | :---: | ------------- | ------------- | ------------- |
| [Ikea Tradfri bulb GU10](https://www.ikea.com/nl/en/p/tradfri-led-bulb-gu10-345-lumen-wireless-dimmable-colour-and-white-spectrum-70547474/) | 42 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Led spots GU10 with colour |
| [Ikea Tradfri bulb E27](https://www.ikea.com/nl/en/p/tradfri-led-bulb-e27-806-lumen-wireless-dimmable-colour-and-white-spectrum-globe-opal-white-30547471/) | 7 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Led bulb E27 with colour |
| Ikea Kajplats GU10 CWS 470lm | 4 | Matter | [Matter](https://www.home-assistant.io/integrations/matter/) | Living room ceiling spots, replaced the Tradfri GU10s. Cannot join a zigbee2mqtt group, see docs/matter-lampgroepen.md |
| Ikea Kajplats E27 CWS globe 1055lm | 3 | Matter | [Matter](https://www.home-assistant.io/integrations/matter/) | Two dining table pendants and the hallway cupboard lamp, all replacing Tradfri E27s |
| [Ikea Tradfri Driver with ledstrip](https://www.ikea.com/nl/en/p/tradfri-driver-for-wireless-control-smart-grey-60342656/) | 1 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Led driver for strip |
| [Humble One Smart](https://amzn.to/40JOj6z) | 1 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Wireless light |
| Ikea Leptiter downlight (discontinued) | 8 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Led spots |
| [Aqara T1 Led Strip](https://amzn.to/4esbV2R) | 2 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Color led strip with possible extensions |

## <a name="locks">Locks</a>

| [Menu](#menu) |

| Device  | Quantity | Connection | Home Assistant | Notes |
| ------------- | :---: | ------------- | ------------- | ------------- |
| [Loqed Smartlock](https://amzn.to/3NYma4e) | 1 | Gateway | [Loqed](https://www.home-assistant.io/integrations/loqed/) | Smart locks used in automations to auto lock / unlock doors |

Locks are used mostly as a way to lock / unlock doors based on locations or time

## <a name="media">Media</a>

| [Menu](#menu) |

| Device  | Quantity | Connection | Home Assistant | Notes |
| ------------- | :---: | ------------- | ------------- | ------------- |
| [Apple TV 4k](https://amzn.to/4hJRnWe) | 1 | Wi-Fi | [Apple TV](https://www.home-assistant.io/components/apple_tv/) | Used for media playback on 4k TVs |
| [Sonos Arc](https://amzn.to/4hL4uXx) | 1 | Ethernet |  [Sonos](https://www.home-assistant.io/components/media_player.sonos/) | TV Soundbar for audio playback and Home Assistant TTS. |
| [Sonos Sub](https://amzn.to/4hSzxke) | 1 | Ethernet | [Sonos](https://www.home-assistant.io/components/media_player.sonos/) | Audio playback and Home Assistant TTS |
| [Sonos One](https://amzn.to/4hAFClb) | 4 | Wi-Fi | [Sonos](https://www.home-assistant.io/components/media_player.sonos/) | Audio playback and Home Assistant TTS |
| [Sonos Move](https://amzn.to/48NwCVF) | 2 | Wi-Fi | [Sonos](https://www.home-assistant.io/components/media_player.sonos/) | Portable Audio playback and Home Assistant TTS |
| [Sonos Roam](https://amzn.to/48L7YVH) | 1 | Wi-Fi | [Sonos](https://www.home-assistant.io/components/media_player.sonos/) | Portable Audio playback and Home Assistant TTS |
| [Sonos Roam SL](https://amzn.to/48L7YVH) | 1 | Wi-Fi | [Sonos](https://www.home-assistant.io/components/media_player.sonos/) | Portable Audio playback and Home Assistant TTS |
| [SYMFONISK Bookshelf](https://amzn.to/3YKagzW) | 4 | Wi-Fi | [Sonos](https://www.home-assistant.io/components/media_player.sonos/) | Portable Audio playback and Home Assistant TTS |
| [SYMFONISK Floor lamp](https://www.ikea.com/nl/nl/p/symfonisk-vloerlamp-met-wifi-speaker-bamboe-smart-50528278/) | 1 | Wi-Fi | [Sonos](https://www.home-assistant.io/components/media_player.sonos/) | Portable Audio playback and Home Assistant TTS |
| [Samsung QE77S95C](https://amzn.to/3Z0CDuU) | 1 | Wi-Fi | [Samsung Smart TV](https://www.home-assistant.io/integrations/samsungtv/) | 4k OLED Samsung TV |
| [Samsung QE55Q74B](https://amzn.to/3AymSCa) | 1 | Wi-Fi | [Samsung Smart TV](https://www.home-assistant.io/integrations/samsungtv/) | 4k QLED Samsung TV |
| [Google Nest Hub](https://store.google.com/nl/product/nest_hub_2nd_gen?hl=nl) | 1 | Wi-Fi | [Google Cast](https://www.home-assistant.io/integrations/cast/) | Google Nest Hub to display Home Assistant Dashboards |

## <a name="network">Network</a>

| [Menu](#menu) |

| Device  | Quantity | Connection | Home Assistant | Notes |
| ------------- | :---: | ------------- | ------------- | ------------- |
| [Ubiquiti UniFi Dream Machine SE](https://amzn.to/4fFOTGD) | 1 | Ethernet | [UniFi Network](https://www.home-assistant.io/integrations/unifi/) | Dream Machine SE for controlling the network, also acts as primairy router |
| [Ubiquiti UniFi USW Flex Mini](https://amzn.to/48Jn2TI) | 4 | Ethernet | [UniFi Network](https://www.home-assistant.io/integrations/unifi/)  | Mini switches (5port) for linking wired networks |
| [Ubiquiti UniFi Switch Ultra](https://amzn.to/4emDIBJ) | 2 | Ethernet | [UniFi Network](https://www.home-assistant.io/integrations/unifi/)  | Switch for linking wired networks |
| [Ubiquiti UniFi Switch Flex](https://amzn.to/4fl1eQK) | 1 | Ethernet | [UniFi Network](https://www.home-assistant.io/integrations/unifi/)  | Switch for linking wired networks |
| [Ubiquiti UniFi U6+ Access Point](https://amzn.to/4ffxxka) | 3 | Ethernet | [UniFi Network](https://www.home-assistant.io/integrations/unifi/)  | Access point wireless networks |

## <a name="cameras">Cameras</a>

| [Menu](#menu) |

| Device  | Quantity | Connection | Home Assistant | Notes |
| ------------- | :---: | ------------- | ------------- | ------------- |
| [Ubiquiti UniFi G5 Ultra Turret](https://amzn.to/4hICDqL) | 2 | Ethernet | [UniFi Protect](https://www.home-assistant.io/integrations/unifiprotect/) | Turret camera for overviewing outside |
| [Ubiquiti UniFi G4 Instant](https://amzn.to/48I7EXK) | 2 | Ethernet | [UniFi Protect](https://www.home-assistant.io/integrations/unifiprotect/) | Indoor camera for overviewing inside |
| [Ubiquiti UniFi G6 180](https://store.ui.com/us/en/products/uvc-g6-180) | 1 | Ethernet | [UniFi Protect](https://www.home-assistant.io/integrations/unifiprotect/) | Wide-angle camera covering the front of the house |
| [Ubiquiti UniFi G4 Doorbell Pro](https://store.ui.com/us/en/products/uvc-g4-doorbell-pro) | 1 | Ethernet | [UniFi Protect](https://www.home-assistant.io/integrations/unifiprotect/) | Doorbell with package camera and fingerprint reader; the fingerprint unlocks the front door (see `packages/0 - Ground Floor/Hallway/Lock.yaml`) |

## <a name="climate">Climate</a>

| [Menu](#menu) |

| Device  | Quantity | Connection | Home Assistant | Notes |
| ------------- | :---: | ------------- | ------------- | ------------- |
| [Mitsubishi Electric MSZ-EF50VGKB](https://aircoplazazwolle.nl/airconditioners/msz-ef50vgkb-serie-black-50kw18000btu-r32-coolheat-wifi-a) | 1 | Wi-Fi | [Melcloud](https://www.home-assistant.io/integrations/melcloud) | Airconditioning Unit for the livingroom; cooling / heating downstairs |
| [Mitsubishi Heavy Indusries 80ZR-S](https://www.klimaatshop.nl/mitsubishi-srk80zr-singlesplit-airco-8-0kw.html) | 1 | Wi-Fi | [IntesisHome](https://www.home-assistant.io/integrations/intesishome/) | Airconditioning Unit on our Stairways to the Attic; cools upper floors |

## <a name="other">Other Hardware</a>
| [Menu](#menu) |

| Device  | Quantity | Connection | Home Assistant | Notes |
| ------------- | :---: | ------------- | ------------- | ------------- |
| [Home Assistant Voice Preview](https://www.home-assistant.io/voice-pe/) | 1 | ESPHome | [ESPHome](https://www.home-assistant.io/integrations/esphome) | Advanced local voice assistant |
| [HP Smart Tank 7300 series](https://amzn.to/3O3s9EK) | 1 | Ethernet | [Internet Printing Protocol (IPP)](https://www.home-assistant.io/integrations/ipp/) | HP Printer for printing all kinds of information |
| [Ulanzi Awtrix Smart Pixel Clock](https://amzn.to/4fnTLAK) | 3 | Wi-Fi | [MQTT](https://www.home-assistant.io/integrations/mqtt/)| 8x32 RGB LED panel used to display time and various notifications / status.  Using the [Awtrix Light](https://github.com/Blueforcer/awtrix-light) project to integrate with MQTT and Home Assistant.  It also looks super cool.  Kitchen (`clock_1`) runs the full app rotation, living room (`clock_2`) and garage (`clock_3`) only show solar and battery. |
| [Pixelwall](https://pixelwall.nl) | 2 | Wi-Fi | Pixelwall | LED pixel display with its own app rotation. The living room one (`light.pixelwall_woonkamer`) follows the living room clock, the garage one (`light.garage_pixelwall_garage`) follows the garage clock: on with motion, off after two minutes of quiet or when the alarm is armed (`packages/9 - Other/Klokken.yaml`). |
| [La Marzocco Linea Micra](https://www.lamarzocco.com/fr/en/home-products/home-espresso-machines/linea-micra/) | 1 | Wi-Fi | [La Marzocco](https://www.home-assistant.io/integrations/lamarzocco/) | Coffee machine controllable by HA |
| [Ikea INSPELNING Smart Plug](https://www.ikea.com/nl/nl/p/inspelning-stekker-smart-stroommonitor-00569836/) | 5 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Control outlet with metering to turn devices on/off |
| [Ikea Tradfri Control Outlet](https://www.ikea.com/nl/en/p/tradfri-control-outlet-kit-smart-40364748/) | 8 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Control outlet without metering to turn devices on/off |
| [Tuya Zigbee Smart Power Meter Socket](https://amzn.to/3O7eJYs) | 6 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Control outlet with metering to turn devices on/off and meter them |
| [Aqara Door and Window magnet sensor](https://amzn.to/3UNSCdd) | 24 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Magnetic sensor for doors and windows |
| [Aqara Motion Sensor P1](https://amzn.to/3AF04R9) | 15 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Motion sensor to control lighting and alarm |
| [Aqara Temperature Sensor](https://amzn.to/3CnNmqB) | 8 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Temperature and humidity sensor for indoor use |
| [Aqara Wireless Mini Switch](https://amzn.to/3AJqMYM) | 6 | Zigbee | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Mini button to control things that can't be automated (for now) |
| Ikea Alpstuga air quality monitor | 4 | Matter | [Matter](https://www.home-assistant.io/integrations/matter/) | Temperature, humidity, CO2 and PM2.5. One in the living room, one in Maxi's bedroom since 4 September 2026, and one each in the master bedroom and Mini's bedroom since 10 December 2026. In the three bedrooms it is the room's designated thermometer (see custom_templates/kamers.jinja) and its display is switched off during bedtime, see the `Multisensor.yaml` in each bedroom's package folder |
| Ikea Myggspray motion sensor | 3 | Matter | [Matter](https://www.home-assistant.io/integrations/matter/) | Occupancy and illuminance in Maxi's bedroom, the office and the meter cupboard. The meter cupboard one keeps the led strip on together with the door contact, see `packages/0 - Ground Floor/Meterkast/Lights.yaml` |
| Ikea Bilresa scroll wheel | 1 | Matter | [Matter](https://www.home-assistant.io/integrations/matter/) | Dimmer in Mini's bedroom since 1 December 2026: turn to dim or brighten, press for on/off, see `packages/2 - Second Floor/Bedroom Mini/Lights.yaml` |
| Ikea Timmerflotte temp/humidity sensor | 8 | Matter | [Matter](https://www.home-assistant.io/integrations/matter/) | Temperature and humidity per room |
| Deye LV three-phase hybrid inverter 20 kW + 51.2 kWh battery (1,000 Ah) | 1 | Solarman logger | [ha-solarman](https://github.com/davidrapan/ha-solarman) | Home battery since 20 September 2026, replacing the Marstek Venus E; since 14 October all panels hang on it too: 38 panels, 13.96 kWp since 4 December 2026 (PV1 = carport 16 x 370 Wp + rear attic roof 10 x 450 Wp on one MPPT, PV2 = front attic roof 12 x 295 Wp). Controlled by the MarkeDroid appliance (ModuSun), not by Home Assistant: HA only reads it (since 4 November 2026 via Solarman again, MarkeDroid's MQTT only for its control mode), through the `sensor.accu_*` and `sensor.zon_*` layers in `packages/9 - Other/Battery.yaml` and `packages/2 - Second Floor/Attic/Solarpanels.yaml`. When the integration gets stuck, `packages/9 - Other/Solarman.yaml` reloads it |
| [KEBA KeContact P40 Pro](https://www.keba.com/en/emobility/products/ac-charging-stations/p40/kecontact-p40-overview) | 1 | Ethernet | [Modbus](https://www.home-assistant.io/integrations/modbus/) + [KEBA P40](https://github.com/Ich-h4lt/keba-p40-home-assistant) | Wallbox at the carport, 16 A over three phases. Modbus TCP on port 502 gives the readings with readable names (`packages/3 - Outside/Carport/KEBA P40 Pro.yaml`), the HACS integration adds the controls over the local REST API. The wallbox answers only one Modbus session at a time, so nothing else may poll port 502 |

## <a name="vms">Virtual Machines</a>
| [Menu](#menu) |

| Device | Location | Home Assistant | Notes |
| ------------- | ------------- | ------------- | ------------- |
| Paperless | Proxmox VE | N/A | Paperless setup for storing documents |
| Scrypted | Proxmox VE | [Proxmox VE](https://www.home-assistant.io/integrations/proxmoxve/) | Hosts all Proxmox vitual machines (even the Home Assistant one) |
| Zigbee2MQTT | Proxmox VE | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Virtual Machine with Zigbee2MQTT seperated from Home Assistant |
| MQTT | Proxmox VE | [MQTT](https://www.home-assistant.io/integrations/mqtt/) | Virtual Machine with Mosquitto MQTT server seperated from Zigbee2MQTT |
| Nginx Proxy Manager | Proxmox VE | N/A | Proxy for ssl-ing Home-Assistant and other Proxmox Virtual Machines |


## <a name="haintegrations">Home Assistant Integrations</a>
| [Menu](#menu) |

| Integration | Home Assistant | Notes |
| ------------- | ------------- | ------------- |
| Acaia | [Link](https://www.home-assistant.io/integrations/acaia) | Integration with a scale for making coffee |
| Afvalinfo | [Link](https://github.com/heyajohnny/afvalinfo) | For dutchies to check when garbage is collected |
| Alarmo | [Link](https://github.com/nielsfaber/alarmo) | Create your own alarm |
| Apple TV | [Link](https://www.home-assistant.io/integrations/apple_tv) | Control your Apple TV Device |
| Backup | [Link](https://www.home-assistant.io/integrations/backup) | For making backups of the home assistant setup |
| Bitcoin | [Link](https://www.home-assistant.io/integrations/bitcoin/) | Fetch information about the Bitcoin price to display on dashboard |
| Bluetooth | [Link](https://www.home-assistant.io/integrations/bluetooth) | Locate local Bluetooth devices  |
| Buienradar | [Link](https://www.home-assistant.io/integrations/buienradar) | Monitor our dutch rainy weather |
| CalDAV | [Link](https://www.home-assistant.io/integrations/caldav) | Integrate calendars to add appointments |
| Chihiros | [Link](https://github.com/TheMicDiet/chihiros-led-control) | Integrate aquarium lights to ha |
| Command Line | [Link](https://www.home-assistant.io/integrations/command_line) | To check and operate thing in commandline |
| CPU-Snelheid | [Link](https://www.home-assistant.io/integrations/cpuspeed) | Add sensors for monitoring CPU speed |
| Cryptoinfo Advanced | [Link](https://github.com/TheHolyRoger/hass-cryptoinfo) | Crypto prices for the portfolio value on the dashboard |
| DLNA Digital Media Renderer | [Link](https://www.home-assistant.io/integrations/dlna_dmr) | Control DLNA enabled devices |
| Eheim digital | [Link](https://www.home-assistant.io/integrations/eheimdigital) | Aquarium heater integration |
| Electricity Maps | [Link](https://www.home-assistant.io/integrations/co2signal) | Add CO2 sensor |
| ENTSO-e Transparency Platform | [Link](https://github.com/JaccoR/hass-entso-e) | Check ultra flexibel energy prices |
| ESPHome | [Link](https://www.home-assistant.io/integrations/esphome) | For controlling ESPhome devices |
| Feestdag | [Link](https://www.home-assistant.io/integrations/holiday) | Add holiday sensors |
| Forecast.Solar | [Link](https://www.home-assistant.io/integrations/forecast_solar) | Create a forecast of solar power |
| GoodWe Inverter | [Link](https://www.home-assistant.io/integrations/goodwe) | Local communication with GoodWe inverter |
| GoodWe SEMS API | [Link](https://github.com/TimSoethout/goodwe-sems-home-assistant) | Cloud communication with GoodWe inverter |
| Google Cast | [Link](https://www.home-assistant.io/integrations/cast) | Cast dashboard to Google Nest Hub devices |
| Google Translate Text-to-Speech | [Link](https://www.home-assistant.io/integrations/google_translate) | Speak messages to media players |
| HACS | [Link](https://hacs.xyz/docs/use/) | Use non-official Home Assistant Plugins |
| Home Connect | [Link](https://www.home-assistant.io/integrations/home_connect) | Insights for Bosch washers and dryers |
| iBeacon Tracker | [Link](https://www.home-assistant.io/integrations/ibeacon) | Track devices with Bluetooth |
| Internet Printing Protocol (IPP) | [Link](https://www.home-assistant.io/integrations/ipp) | Monitor local printer |
| IntesisHome | [Link](https://www.home-assistant.io/integrations/intesishome) | Control Mitsubishi Airco |
| Intex Spa | [Link](https://github.com/mathieu-mp/homeassistant-intex-spa) | Control spa bubble bath |
| KNMI | [Link](https://github.com/golles/ha-knmi/blob/main/README.md) | Monitor Dutch Weather and alarms |
| La Marzocco | [Link](https://www.home-assistant.io/integrations/lamarzocco) | Control the delicious coffee machine |
| LOQED Touch Smart Lock | [Link](https://www.home-assistant.io/integrations/loqed) | Control the smartlock |
| Matter | [Link](https://www.home-assistant.io/integrations/matter) | Ikea Kajplats lights, replacing the Tradfri bulbs room by room |
| Melcloud | [Link](https://www.home-assistant.io/integrations/melcloud) | Integration for Mitsubushi Electric Airco |
| Meteorologisk institutt (Met.no) | [Link](https://www.home-assistant.io/integrations/met) | Check local weather |
| Microsoft 365 - Calendar | [Link](https://github.com/RogerSelwyn/MS365-Calendar) | Microsoft 365 plugin for calendar integration |
| Microsoft 365 - Mail | [Link](https://github.com/RogerSelwyn/MS365-Mail) | Microsoft 365 plugin for mail integration |
| Microsoft 365 - Teams | [Link](https://github.com/RogerSelwyn/MS365-Teams) | Microsoft 365 plugin for teams integration |
| Microsoft 365 - To Do | [Link](https://github.com/RogerSelwyn/MS365-ToDo) | Microsoft 365 plugin for ToDo integration |
| Microsoft TTS | [Link](https://www.home-assistant.io/integrations/microsoft) | Microsoft Text-To-Speech integration for local HA Voice |
| Miele | [Link](https://github.com/astrandb/miele) | Our oven and dishwasher are smart and can be monitored and controlled with this plugin |
| Mobiele app | [Link](https://www.home-assistant.io/integrations/mobile_app) | Check all sensors of your mobile device |
| Modbus | [Link](https://www.home-assistant.io/integrations/modbus) | Read the KEBA P40 Pro wallbox over TCP |
| Motionblinds | [Link](https://www.home-assistant.io/integrations/motion_blinds) | Smart blinds to stop sun |
| MQTT | [Link](https://www.home-assistant.io/integrations/mqtt) | Integrate Zigbee2MQTT with Home Assistant |
| Neerslag App (Buienalarm / Buienradar) | [Link](hhttps://github.com/aex351/home-assistant-neerslag-app) | Display rain forecast using Buienalarm and/or Buienradar sensor data |
| Nest Protect | [Link](https://github.com/imicknl/ha-nest-protect) | Check the status of smoke and CO sensors |
| OneDrive | [Link](https://www.home-assistant.io/integrations/onedrive) | Add Microsoft Onedrive as storage for backups |
| Open Exchange Rates | [Link](https://www.home-assistant.io/integrations/openexchangerates/) | Add currency convertor for USD to EUR |
| OpenAI Conversation | [Link](https://www.home-assistant.io/integrations/openai_conversation) | The OpenAI integration adds a conversation agent powered by OpenAI in Home Assistant |
| Overkiz | [Link](https://www.home-assistant.io/integrations/overkiz) | Control your Somfy devices |
| Parcel | [Link](https://github.com/jmdevita/parcel-ha/blob/main/README.md) | Status of Parcels to display on dashboards |
| Ping (ICMP) | [Link](https://www.home-assistant.io/integrations/ping) | Check the status of local network devices |
| Places | [Link](https://github.com/custom-components/places) | Check translated location of persons |
| Playstation Network | [Link](https://www.home-assistant.io/integrations/playstation_network/) | Fetch information about playstation profile to HomeAssistant |
| Powercalc | [Link](https://docs.powercalc.nl) | Powercalc is a custom component for Home Assistant to estimate the power consumption (as virtual meters) of lights, fans, smart speakers and other devices, which don't have a built-in power meter |
| Proxmox VE Custom (`proxmoxve_custom`, Marketplace) | [Link](https://github.com/dougiteixeira/proxmoxve) | Monitor status of Proxmox VM's. Domain was `proxmoxve` until 6.0 (migrated 25-11-2026); entity ids stayed the same. Cluster `kroon18` (nodes `intel`, `intel02`) since 3-12-2026; one entry per cluster is enough (`docs/proxmox.md`) |
| Pushover | [Link](https://www.home-assistant.io/integrations/pushover) | Send messages outside of HomeAssistant (to be able to mure sometimes) |
| Radio Browser | [Link](https://www.home-assistant.io/integrations/radio_browser) | Play music on Sonos or other devices |
| Renault | [Link](https://www.home-assistant.io/integrations/renault/) | Integrate the car (Renault Megane E-Tech Espirit Alpine) to Home Assistant |
| Joulo | [Link](https://joulo.nl/home-assistant) | Charging sessions, ERE certificates and the expected yearly payout for the KEBA wallbox, over their REST API (`packages/3 - Outside/Carport/Joulo.yaml`) |
| RESTful | [Link](https://www.home-assistant.io/integrations/rest) | The rest sensor platform is consuming a given endpoint which is exposed by a RESTful API of a device, an application, or a web service |
| RESTful command | [Link](https://www.home-assistant.io/integrations/rest_command) | Send commands to non-local stuff |
| Samsung Smart TV | [Link](https://www.home-assistant.io/integrations/samsungtv) | Check and interact with TVs |
| Scrape | [Link](https://www.home-assistant.io/integrations/scrape) | Get some information from the WWW |
| SlimHuys | [Link](https://github.com/SlimHuys/slimhuys-homeassistant) | Reads the P1 smart meter (power, gas, water) and the dynamic energy prices |
| SMLight SLZB | [Link](https://www.home-assistant.io/integrations/smlight/) | Integrate the SLZB-MR03 into Home Assistant and fetch information (firmware etc.) |
| Sonos | [Link](https://www.home-assistant.io/integrations/sonos) | Control media players of Sonos |
| Speedtest.net | [Link](https://www.home-assistant.io/integrations/speedtestdotnet) | Monitor local network |
| Spotify | [Link](https://www.home-assistant.io/integrations/spotify) | The Spotify media player integration lets you control your Spotify account playback and browse the Spotify media library |
| System Monitor | [Link](https://www.home-assistant.io/integrations/systemmonitor) | Check all sensors of the system |
| Thread | [Link](https://www.home-assistant.io/integrations/thread) | Network for the Matter devices, monitored by packages/9 - Other/Thread.yaml |
| UniFi Network | [Link](https://www.home-assistant.io/integrations/unifi) | Monitor network devices |
| UniFi Protect | [Link](https://www.home-assistant.io/integrations/unifiprotect) | Integrate cameras to Home Assistant |
| Waze Reistijd | [Link](https://www.home-assistant.io/integrations/waze_travel_time) | Calculate time to travel home or work |
| Werkdag | [Link](https://www.home-assistant.io/integrations/workday) | Check if I have to work today |
| Withings | [Link](https://www.home-assistant.io/integrations/withings/) | Integrate Withings Body Scale to Home Assistant |
| Wyoming Protocol | [Link](https://www.home-assistant.io/integrations/wyoming) | The Wyoming integration connects external voice services to Home Assistant |
| Zon | [Link](https://www.home-assistant.io/integrations/sun) | Check sun to automate things |
| Zonneplan | [Link](https://github.com/fsaris/home-assistant-zonneplan-one) | Our power, gas and water provider. The water flow sensor also drives the shower timer in `packages/1 - First Floor/Bathroom/Douche.yaml`, which blinks the bathroom lights every five minutes while the shower runs. |

## <a name="hacsintegrations">HACS Integrations</a>
| [Menu](#menu) |

| Integration | GitHub URL | Notes |
| ------------- | ------------- | ------------- |
| Advanced Camera Card | [Link](https://github.com/dermotduffy/advanced-camera-card) | For showing cameras in a single overview |
| Afvalinfo | [Link](https://github.com/heyajohnny/afvalinfo) | Garbage collection information for the Netherlands |
| Alarmo | [Link](https://github.com/nielsfaber/alarmo) | Create my own alarm system with all sensors used for other stuff |
| ApexCharts Card | [Link](https://github.com/RomRider/apexcharts-card) | Display ApexCharts in Home Assistant |
| Auto-Entities | [Link](https://github.com/thomasloven/lovelace-auto-entities) | Auto include entities |
| Bubble Card | [Link](https://github.com/Clooos/Bubble-Card) | Theme I currently use for my dashboards |
| Button Card | [Link](https://github.com/custom-cards/button-card) | Some buttons I need to use this card for |
| Card-mod | [Link](https://github.com/thomasloven/lovelace-card-mod) | To modify existing cards with thing normally won't be possible |
| Chihiros | [Link](https://github.com/TheMicDiet/chihiros-led-control) | Integration to integrate aquarium lights to HA |
| Cryptoinfo Advanced | [Link](https://github.com/TheHolyRoger/hass-cryptoinfo) | Fetches crypto prices; used by `packages/9 - Other/Crypto.yaml` |
| Custom Brand Icons | [Link](https://github.com/elax46/custom-brand-icons) | Prettier icons with brand icons |
| ENTSO-e | [Link](https://github.com/JaccoR/hass-entso-e) | Custom component for Home Assistant to fetch energy prices of all European countries from the ENTSO-e Transparency Platform |
| GOODWE Sems API | [Link](https://github.com/TimSoethout/goodwe-sems-home-assistant) | Integration for Home Assistant that retrieves PV data from GoodWe SEMS API. |
| HACS | [Link](https://github.com/hacs/integration) | Manage (Install, track, upgrade) and discover custom elements for Home Assistant directly from the UI. |
| Intex Spa | [Link](https://github.com/mathieu-mp/homeassistant-intex-spa) | This integration allows connection with the spas made to be used with the 'Intex Link - Spa Management' app |
| Kiosk Mode | [Link](https://github.com/NemesisRE/kiosk-mode) | Hides the header and/or sidebar drawer in Home Assistant lovelace dashboards. |
| KNMI | [Link](https://github.com/golles/ha-knmi) | KNMI custom component for Home Assistant. Weather data provided by KNMI |
| M365-Calender | [Link](https://github.com/RogerSelwyn/MS365-Calendar) | Microsoft 365 Calendar Integration for Home Assistant |
| M365-Mail | [Link](https://github.com/RogerSelwyn/MS365-Mail) | Microsoft 365 Mail Integration for Home Assistant |
| M365-Teams | [Link](https://github.com/RogerSelwyn/MS365-Teams) | Microsoft 365 Teams Integration for Home Assistant |
| M365-Todo | [Link](https://github.com/RogerSelwyn/MS365-ToDo) | Microsoft 365 To Do Integration for Home Assistant |
| Mini Media Player | [Link](https://github.com/kalkih/mini-media-player) | A minimalistic yet customizable media player card for Home Assistant Lovelace UI. |
| Mushroom | [Link](https://github.com/piitaya/lovelace-mushroom) | Mushroom is a collection of cards for Home Assistant Dashboard UI. |
| Neerslag App | [Link](https://github.com/aex351/home-assistant-neerslag-app) | Neerslag app for Home Assistant. All-in-one package (Sensors + Card). |
| Nest Protect | [Link](https://github.com/iMicknl/ha-nest-protect) | Custom component for Home Assistant to interact with Nest Protect devices via an undocumented and unofficial Nest API. |
| Parcel App | [Link](https://github.com/jmdevita/parcel-ha) | This is an integration for Home Assistant that allows you to track your parcels using the Parcel REST API. |
| Places | [Link](https://github.com/custom-components/places) | Component to integrate with OpenStreetMap Reverse Geocode and create a sensor with numerous address and place attributes from a device_tracker, person, or sensor |
| PowerCalc | [Link](https://github.com/bramstroker/homeassistant-powercalc) | PowerCalc is a versatile custom component for Home Assistant that estimates power consumption for devices like lights, fans, smart speakers, and more |
| Week Planner Card | [Link](https://github.com/FamousWolf/week-planner-card) | Custom Home Assistant card displaying a responsive overview of multiple days with events from one or multiple calendars |
| Zonneplan | [Link](https://github.com/fsaris/home-assistant-zonneplan-one) | Unofficial integration for Zonneplan. This integration uses the official Zonneplan API to pull the same data available in the Zonneplan app into your Home Assistant instance. |
