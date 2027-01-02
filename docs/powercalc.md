# Powercalc: geschat verbruik van lampen, speakers en stekkers

Powercalc schat het vermogen van apparaten zonder eigen meter, op basis van een
profiel per model en de stand van de lamp, speaker of stekker. De regels staan
niet in deze repo maar in HA (Instellingen > Apparaten en diensten > Powercalc).
Dit stuk legt vast hoe het hoort te staan. Stand: 2 januari 2027.

## De groepen

| Groep | Sensor | Inhoud |
| --- | --- | --- |
| Lampen buiten | `sensor.lampen_buiten_power` | achtertuin, carport, voortuin |
| Lampen binnen | `sensor.lampen_binnen_power` | alle lampen binnen, **zonder** de twee Hue Bars |
| Sonos zonder tv-kast | `sensor.sonos_zonder_tv_kast_power` | alle Sonos-speakers met profiel, **zonder** de Arc |
| Stopcontacten eigen verbruik | `sensor.stopcontacten_eigen_verbruik_power` | wat de slimme stekkers zélf gebruiken |
| Verlichting | `sensor.verlichting_power` | alle lampen, ook de Hue Bars (Energie-dashboard) |
| Sonos Boxen | `sensor.sonos_boxen_power` | alle Sonos, ook de Arc (Energie-dashboard) |
| `<Ruimte> Verlichting` | `sensor.<ruimte>_verlichting_power` | de lampen per ruimte |

Alleen de eerste vier staan in `sensor.veelgebruikers`
(`packages/9 - Other/Veelgebruikers.yaml`). De Hue Bars hangen achter de gemeten
tv-kaststekker: die springt ongeveer 15 W mee als de lampen schakelen (nagemeten
over vijf dagen). Van de Arc is dat aangenomen omdat hij bij de tv staat; hij
schakelde in die dagen niet, dus het is niet gemeten.

`sensor.<stekker>_device_power` is het eigen verbruik van de stekker (0,2 tot
0,5 W), niet van wat erop zit. Dat laatste is de gemeten `_vermogen` of `_power`.

De vier luchtkwaliteitsmeters (`sensor.<ruimte>_multisensor_power`) en de vier
Shelly Pro 4PM's hebben ook een schatting van hun eigen verbruik, maar zitten in
geen groep. De Shelly's staan op het profiel "WLAN + LAN, display 50 %": ze hangen
aan de kabel en hun display staat in rust op 30 %, en 50 is de dichtstbijzijnde
gemeten stand. De oude serverrackstekker is bij de ontdekking genegeerd, want de
groepmeter vervangt hem.

## Nieuw of vervangen apparaat

1. **Nieuw.** De automatische ontdekking staat sinds 2 januari 2027 aan (Global
   Configuration > Discovery options). Hij stond uit, waardoor 39 lampen en
   stekkers stil ontbraken. Bevestig het ontdekte apparaat en kies bij een lamp de
   groepen: Lampen binnen of buiten, Verlichting en de ruimte. Bij een stekker
   slaat Powercalc die vraag over: voeg hem daarna zelf toe via de groep
   "Stopcontacten eigen verbruik" > Opnieuw configureren.
2. **Vervangen door een ander model.** Kies in de reparatiemelding de nieuwe bron;
   de historie blijft. Zet daarna ook het profiel om (Configureren > Library
   options), want dat blijft anders van het oude model.
3. **Achter een gemeten stekker?** Dan niet in Lampen binnen/buiten of Sonos zonder
   tv-kast, anders telt hij dubbel in de veelgebruikers.

## Zonder schatting

- Geen profiel in de bibliotheek: badkamerspots (ROBB-dimmer), schoenenkast- en
  tv-kast-ledstrip (Aqara T1), Hue-tafellamp, plafondlamp schuur, Humble. De
  ledstrip in de tv-kast wordt wel gemeten door de tv-kaststekker.
- Bedledstrip (IKEA-driver 30 W): de ontdekking is in HA genegeerd.
- Hue Signe: `unavailable` zolang er een effect (zoals `candle`) aanstaat; het
  profiel kent geen effecten.
