[![Home Assistant Marketplace][marketplace_shield]][marketplace]
[![GitHub Latest Release][releases_shield]][latest_release]
[![Community Forum][community_forum_shield]][community_forum]

[marketplace_shield]: https://img.shields.io/static/v1.svg?label=Marketplace&message=Listed&style=popout&color=green&labelColor=41bdf5&logo=HomeAssistant&logoColor=white
[marketplace]: https://www.home-assistant.io/integrations/marketplace/

[latest_release]: https://github.com/kongo09/philips-airpurifier-coap/releases/latest
[releases_shield]: https://img.shields.io/github/release/kongo09/philips-airpurifier-coap.svg?style=popout

[community_forum_shield]: https://img.shields.io/static/v1.svg?label=%20&message=Forum&style=popout&color=41bdf5&logo=HomeAssistant&logoColor=white
[community_forum]: https://community.home-assistant.io/t/philips-air-purifier/53030

This is a `Local Push` integration for Philips airpurifiers and humidifiers.
Currently only encrypted-CoAP is implemented.


## Word of Caution

Due to a bug in the Philips devices, this integration is rather instable. It might or might not work. Even if it seems ok at first, it might stop working after a while. Sometimes, a power cycle of the Philips device helps. Sometimes, only a power cycle and a Home Assistant restart together help. It is frustrating. Do not report this as an issue here. Nobody can help right now. @mhetzi contributed timer code to attempt reconnects if the device is not responsive. Sometimes, that helps. But not always. You've been warned.

It all goes back to some reverse engineering by @rgerganov and you can read about it here: https://xakcop.com/post/ctrl-air-purifier/

Philips has recently introduced a proper API to remote control the devices. However, this only works with the Philips cloud and it is not public (yet?) but only integrates Google Home and Alexa. It used to integrate IFTTT as well, but that seems discontinued.


## Credits

 - Original reverse engineering done by @rgerganov at https://github.com/rgerganov/py-air-control
 - The base of the current integration has been done by @betaboon at https://github.com/betaboon/philips-airpurifier-coap but apparently this is not maintained anymore.
 - The rework has been done by @Denaun at https://github.com/Denaun/philips-airpurifier-coap
 - Obviously, many other people contributed, notably @mhetzi, @Kraineff and @shexbeer

## Coffee

<a href="https://www.buymeacoffee.com/kongo09" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me A Coffee" style="height: 60px !important;width: 217px !important;" ></a>

## Install

You find this integration in the Marketplace of Home Assistant. This button opens it there:

[![Open this integration in the Marketplace of your Home Assistant.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=kongo09&repository=philips-airpurifier-coap&category=integration)

* Or go to Settings > Marketplace and search for `Philips AirPurifier`
* Select `Install`
* Restart Home Assistant, if it asks you to

Before Home Assistant 2026.11, there is no Marketplace. There, you need [HACS](https://hacs.xyz), and the same button opens the integration in HACS.

### Install a beta version

* Open the integration in the Marketplace
* Select `Install another version` in the menu with the three dots
* Select the beta version and restart Home Assistant

In HACS, the menu entry is called `Redownload`.

## Configuration

* The integration attempts to autodiscover your purifiers. Autodiscovery is based on the MAC address and original hostname of the devices. Home Assistant will notify you, if that is successful.
* Alternatively, go to Configuration -> Devices & Services
* Click `Add Integration`
* Search for `Philips AirPurifier` and select it
* Enter the hostname / IP address of your device
* The model type is detected automatically. You get a warning in the log, if it is not supported.

Note: `configuration.yaml` is no longer supported and your configuration is not automatically migrated. You have to start fresh.

## Re-configuration

- Should your devices change their IP address on the network, they need to be re-configured
- If autodiscovery works for your device and network, Home Assistant will discover the device again (latest at the next restart) and identify that it knows it already. The IP address is then automatically adjusted and no user interaction is needed.
- If autodiscovery doesn't work for you, you can simply add the device again as described above, using its new IP address. Home Assistant will detect that it knows the device already and adjust the configuration.


## Supported models

Note: Some of these models seem to have a newer firmware that does not allow local connections anymore. If you buy the device with the intention to manage it via Home Assistant, make sure you can return it, if the integration doesn't work for you.

| Type | Philips series | Models |
|---|---|---|
| Air purifier | 800i Series | AC0850/11, /20, /31, /41, /70, /81, /85 |
| | PureProtect Mini 900 Series | AC0950, AC0951 |
| | 1000i Series | AC1214, AC1715 |
| | 2000i Series | AC2889, AC2936, AC2939, AC2958, AC2959 |
| | PureProtect Quiet 2200 Series | AC2210, AC2220, AC2221 |
| | 3000i Series | AC3021, AC3033, AC3036, AC3039, AC3055, AC3059, AC3259 |
| | PureProtect Pet 3000 Series | AC3360 |
| | PureProtect 3200 Series | AC3210, AC3220, AC3221 |
| | 4000i Series | AC3836, AC3854/25, /50, /51, AC3858/50, /51, /83, /86, AC4231, AC4236 |
| | PureProtect Pro 4200 Series | AC4220, AC4221 |
| | 4500i Series | AC4550, AC4558 |
| | 5000i Series | AC5659, AC5660 |
| Air purifier and humidifier | 2000i Series | AC2729 |
| | 3000 Series | AC3737 |
| | 3000i Series | AC3829 |
| | PureProtect Water 3400 Series | AC3420, AC3421 |
| Air purifier and fan | Air Performer 7000 Series | AMF765 |
| Air purifier, fan and heater | Air Performer 8000 Series | AMF870 |
| Air purifier, fan, heater and humidifier | Air Performer 9000 Series | AMF970 (tested with AMF970/10) |
| Humidifier | 1000 Series | HU1509, HU1510 |
| | 4000 Series | HU4209, HU4210 |
| | 5000 Series | HU5710 |
| Fan | 3000 Series | CX3550 |
| | 7000 Series | CX7550 |
| Heater | 3000 Series | CX3120 |
| | 5000 Series | CX5120 |

Philips may use a different series name in your country, so look for the model number. If a model is listed without a number after the slash, all its variants are accepted, for example AC3829/10 and AC3829/50. The AC0850/11 to AC0850/70 work with both kinds of WiFi firmware, `AWS_Philips_AIR` and `AWS_Philips_AIR_Combo`.

### Models that don't work

This integration needs a device that answers on the local network with encrypted CoAP. Owners have confirmed that these devices don't do that:

| Type | Philips series | Models | Why it doesn't work |
|---|---|---|---|
| Air purifier | 600 and 600i Series | AC0650, AC0651 | Only works through the Philips cloud ([#101](https://github.com/kongo09/philips-airpurifier-coap/issues/101), [#180](https://github.com/kongo09/philips-airpurifier-coap/issues/180)) |
| | 1000i Series | AC1214/10 (older devices) | Uses HTTP ([#86](https://github.com/kongo09/philips-airpurifier-coap/issues/86)) |
| | 2000i Series | AC2889/10 (older devices) | Uses HTTP ([#130](https://github.com/kongo09/philips-airpurifier-coap/issues/130)) |
| | 3000i Series | AC3259/10 (older devices) | Uses HTTP ([py-air-control #100](https://github.com/rgerganov/py-air-control/issues/100)) |
| | 4500i Series | AC4558/31 (older devices) | Uses CoAP without encryption ([py-air-control #50](https://github.com/rgerganov/py-air-control/issues/50)) |
| | 5000i Series | AC5659/10 (older devices) | Uses HTTP ([#90](https://github.com/kongo09/philips-airpurifier-coap/issues/90)) |
| Air purifier and humidifier | 2000i Series | AC2729/10 (older devices) | Uses HTTP ([py-air-control #43](https://github.com/rgerganov/py-air-control/issues/43)) |
| | 3000i Series | AC3829/10 (older devices) | Uses HTTP ([#86](https://github.com/kongo09/philips-airpurifier-coap/issues/86)) |

The older devices have the same model numbers as devices in the list of supported models, but they run different firmware. On the AC2889/10, you can see the difference in the Philips app: the WiFi firmware is `14` on the older devices and starts with `AWS_Philips_AIR` on the newer ones. Two owners of older devices reported that they didn't get an update.

These projects may help you instead:

- Devices that use HTTP: [Philips AirPurifier HTTP](https://github.com/GeorgeSG/philips_airpurifier_http) for Home Assistant
- Devices that use CoAP without encryption: [py-air-control](https://github.com/rgerganov/py-air-control) on the command line
- AC0650 and AC0651: [Philips HomeID](https://github.com/renaudallard/homeassistant_philips_homeid) for Home Assistant, which uses the cloud

## Is your model not supported yet?

You can help to get us there.

Please open an issue and provide the raw status-data for each combination of modes and speeds for your model.

To aquire those information please follow these steps:

### Prepare the environment

Create yourself a virtual environment

```sh
python -m venv env
source ./env/bin/activate
```

Install `aioairctrl` package inside the virtual environment

```sh
python -m pip install aioairctrl
```

### Aquire raw status-data

- Use the philips-app to activate a mode or speed
- run the following command to aquire the raw data (still in the virtual environment)

```sh
aioairctrl --host $DEVICE_IP status --json
```

to exit the virtual environment, simply type

```sh
deactivate
```

## Debugging

To aquire debug-logs, add the following to your `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.philips_airpurifier_coap: debug
    coap: debug
    aioairctrl: debug
```

logs should now be available in `home-assistant.log`


## Usage

### Entities

The integration provides `fan` entities for your devices which are [documented here](https://www.home-assistant.io/integrations/fan/). In addition, if your device is a humidifier or a 2-in-1 device, the integration will also provide a `humidifier` entity which is [documented here](https://www.home-assistant.io/integrations/humidifier/). The two entities work together, i.e. the `fan` controls power and settings for the fan operation while the `humidifier` adds extra capabilities.

It also provides a number of `sensor` entities for the air quality and other data measured by the device, as well as some diagnostic `sensor` entities with information about the filter or water fill level for humidifiers. The `Warning` sensor shows the latest warning of the device, for example that the pre-filter needs cleaning. If there are several, its attribute `warnings` lists all of them. Humidifiers have a separate `Humidifier warning` sensor for the water and the wick, which you can disable if you don't use this function. The simpler `Water tank` sensor is disabled by default for new devices. A `switch` entity allows you to control the child lock function, should your device have one, or a set of other capabilities depending on your model. Finally, there are some `light` entities to control the display backlight and the brightness of the air quality display and some `select` entities to set other functions like timers. Few devices also have `number` entities to set certain values. Some devices also have `button` entities to reset the filter counters after a filter change.

The goal is, to offer all existing functionality that is also available both, on the device itself but also in the official app.


### Services

Unlike the original `philips_airpurifier_coap` integration, this version does not provide any additional services anymore. Everything can be controlled through the entities provided.


### Attributes

The `fan` entity has some additional attributes not captured with sensors. Specifcs depend on the model. The following list gives an overview:

| attribute |content | example |
|---|---|---|
| name: | Name of the device | bedroom |
| type: | Configured model | AC2729 |
| model_id: | Philips model ID | AC2729/10 |
| product_id: | Philips product ID | 85bc26fae62611e8a1e3061302926720 |
| device_id: | Philips device ID | 3c84c6c8123311ebb1ae8e3584d00715 |
| software_version: | Installed software version on device | 0.2.1 |
| wifi_version: | Installed WIFI version on device | AWS_Philips_AIR\@62.1 |
| error_code: | Philips error code | 49408 |
| error: | Error in clear text | no water |
| preferred_index: | State of preferred air quality index | `PM2.5`, `IAI` |
| runtime: | Time the device is running in readable text | 9 days, 10:44:41 |


### Icons

The integration also provides the original Philips icons for your use in the frontend. The icons can be accessed with the prefix `pap:` and are listed in the icon picker, which also finds them by English and German search words. Credit for this part of the code goes to @thomasloven

| icon                                                                                           | name                    |
|------------------------------------------------------------------------------------------------|-------------------------|
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/power_button.svg)            | power_button            |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/child_lock_button.svg)       | child_lock_button       |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/child_lock_button_open.svg)  | child_lock_button_open  |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/auto_mode_button.svg)        | auto_mode_button        |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/fan_speed_button.svg)        | fan_speed_button        |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/humidity_button.svg)         | humidity_button         |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/light_dimming_button.svg)    | light_dimming_button    |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/light_function.svg)          | light_function          |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/ambient_light.svg)           | ambient_light           |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/two_in_one_mode_button.svg)  | two_in_one_mode_button  |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/timer_reset_button.svg)      | timer_reset_button      |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/sleep_mode.svg)              | sleep_mode              |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/auto_mode.svg)               | auto_mode               |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/speed_1.svg)                 | speed_1                 |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/speed_2.svg)                 | speed_2                 |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/speed_3.svg)                 | speed_3                 |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/allergen_mode.svg)           | allergen_mode           |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/purification_only_mode.svg)  | purification_only_mode  |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/two_in_one_mode.svg)         | two_in_one_mode         |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/bacteria_virus_mode.svg)     | bacteria_virus_mode     |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/pollution_mode.svg)          | pollution_mode          |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/nanoprotect_filter.svg)      | nanoprotect_filter      |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/filter_replacement.svg)      | filter_replacement      |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/water_refill.svg)            | water_refill            |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/prefilter_cleaning.svg)      | prefilter_clearning     |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/prefilter_wick_cleaning.svg) | prefilter_wick_cleaning |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/pm25.svg)                    | pm25                    |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/iai.svg)                     | iai                     |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/wifi.svg)                    | wifi                    |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/reset.svg)                   | reset                   |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/circulate.svg)               | circulate               |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/clean.svg)                   | clean                   |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/mode.svg)                    | mode                    |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/pm25b.svg)                   | pm25b                   |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/rotate.svg)                  | rotate                  |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/oscillate.svg)               | oscillate               |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/heating.svg)                 | heating                 |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/gas.svg)                     | gas                     |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/circle.svg)                  | circle                  |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/temp_high.svg)               | temp_high               |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/temp_medium.svg)             | temp_medium             |
| ![Preview](./custom_components/philips_airpurifier_coap/icons/pap/temp_low.svg)                | temp_low                |

Note: you might have to clear your browser cache after installation to see the icons.


### Dashboard card

The [Philips Air Purifier Card](https://github.com/kongo09/philips-airpurifier-card) shows a device of this integration on a dashboard the way its own display does: a ring in the colour of the air quality, the preferred index as a large number, the other readings below it, and an icon for each filter and for the water. It finds the device's sensors by itself and uses the icons above. You can [try it in your browser](https://kongo09.github.io/philips-airpurifier-card/).
