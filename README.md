# Panasonic Rice Cooker (KitchenPocket) for Home Assistant

**English** | [日本語](README.ja.md) | [简体中文](README.zh-Hans.md)

Unofficial Home Assistant custom integration for Panasonic rice cookers that are
registered in the **KitchenPocket** app (CLUB Panasonic, Japan).

> **Disclaimer**: This is an unofficial, community-made integration. It is not
> affiliated with, endorsed by, or supported by Panasonic. It talks to the same
> cloud API as the official KitchenPocket app; Panasonic may change that API at
> any time, which can temporarily break this integration. Use at your own risk.

## Features

- Sign in with your CLUB Panasonic email and password — no token grabbing, no
  packet capture. Tokens refresh automatically, and if the password is changed
  the integration asks you to sign in again (reauth) instead of dying silently.
- Automatic discovery of the rice cookers on your account; multiple cookers are
  supported (add one config entry per cooker).
- Live status: cooking state, reservation state and finish time, remaining rice
  amount, firmware version, out-of-rice / out-of-water sensors.
- Cook the way the app does: pick a preset (メモリー), a cooking course and the
  rice amount — the amount range follows the selected course (e.g. 5分がゆ only
  allows 0.25 合), just like the official app. 銀シャリ firmness (water volume
  −3…+3) is supported.
- Reservation (set / change time / cancel), remaining-rice level setting,
  anti-scorch and push-notification switches.
- Services for automations: `cook_reservation`, `cook_now` (starts cooking
  immediately — use with care), `cancel_reservation`, `set_reservation_time`
  and `set_remaining_rice`. The two cooking services need a preset number
  (`favorite_no`) and take anything you leave out from that preset.
- The app version sent to the cloud follows the latest KitchenPocket release
  automatically (checked against the App Store at most once a day, with
  self-healing retry if the cloud rejects an outdated version).
- Configurable polling interval (60–3600 s, default 300 s), diagnostics export
  with credentials redacted.
- UI languages: English, 日本語, 简体中文.

## Tested hardware

| Model | Status |
|---|---|
| Panasonic SR-AX1 | ✅ Developed and tested on this model |
| Other KitchenPocket rice cookers | ❔ Untested — reports welcome |

## Requirements

- A CLUB Panasonic account with the rice cooker registered in the official
  KitchenPocket app.
- Home Assistant 2025.8 or newer.

## Installation

### Via HACS (recommended)

1. Open HACS → Integrations → ⋮ → Custom repositories.
2. Add `https://github.com/KAIUN47/panasonic-kitchen-pocket` as an
   *Integration*.
3. Install **Panasonic Rice Cooker (KitchenPocket)** and restart Home Assistant.

### Manual

Copy `custom_components/panasonic_rice_cooker` into your Home Assistant
`config/custom_components` directory and restart.

## Configuration

Go to **Settings → Devices & services → Add integration → Panasonic Rice
Cooker (KitchenPocket)**, enter your CLUB Panasonic email and password, and
pick your cooker if several are found. Your credentials are stored only in the
config entry on your own Home Assistant instance and are used solely to sign in
to Panasonic's official auth service.

## Known limitations

- Cloud polling only — there is no local API on these cookers, so state updates
  arrive at the polling interval.
- Reheat, keep-warm off, maintenance, preset writing, reservation memory and
  My Style are not supported: they have not been verified on a real cooker, and
  Panasonic's cloud returns server errors for several of them on the SR-AX1.
- `cook_now` really starts cooking. Double-check your selections first.
- Cooking and reserving need the preset from Panasonic's cloud. If it cannot be
  read, Home Assistant shows an error and nothing is sent to the cooker.

## License

MIT
