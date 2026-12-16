# Panasonic Rice Cooker (KitchenPocket) for Home Assistant

Unofficial Home Assistant custom integration for Panasonic rice cookers that are
registered in the **KitchenPocket** app (CLUB Panasonic, Japan).

> **Disclaimer**: This is an unofficial, community-made integration. It is not
> affiliated with, endorsed by, or supported by Panasonic. It talks to the same
> cloud API as the official KitchenPocket app; Panasonic may change that API at
> any time, which can temporarily break this integration. Use at your own risk.

日本語の説明は下部にあります。中文说明见文末。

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
  immediately — use with care), `cancel_reservation`, `set_reservation_time`,
  `set_remaining_rice`, and more.
- The app version sent to the cloud follows the latest KitchenPocket release
  automatically (checked against the App Store at most once a day, with
  self-healing retry if the cloud rejects an outdated version).
- Configurable polling interval (60–3600 s, default 300 s), diagnostics export
  with credentials redacted.
- UI languages: English, 日本語， 简体中文.

## Tested hardware

| Model | Status |
|---|---|
| Panasonic SR-AX1 | ✅ Developed and tested on this model |
| Other KitchenPocket rice cookers | ❔ Untested — reports welcome |

## Requirements

- A CLUB Panasonic account with the rice cooker registered in the official
  KitchenPocket app.
- Home Assistant 2025.1 or newer.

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
- A few device-side property endpoints are unreliable on the SR-AX1 (the
  official cloud returns server errors for preset writing, reservation memory
  and My Style, and for the reheat / keep-warm-off commands). The corresponding
  services and buttons are kept for completeness but may fail; this is a
  Panasonic-side issue, not an integration bug.
- `cook_now` really starts cooking. Double-check your selections first.

## License

MIT

---

## 日本語

Panasonic の炊飯器（KitchenPocket アプリ対応機種）を Home Assistant から
操作するための、非公式カスタム統合です。パナソニック公式の製品では
ありません。

- CLUB Panasonic のメールアドレスとパスワードでログイン（トークンの
  手動取得は不要）。トークンは自動更新され、パスワードを変更した場合は
  再認証を求められます。
- アカウントに登録された炊飯器を自動検出。複数台にも対応。
- 運転状態・予約状態と完了時刻・残りごはん量・ファームウェア表示、
  メモリー（プリセット）／炊き分け／ごはん量の選択（炊き方ごとに選べる
  量を自動制限）、銀シャリの硬さ調整（水加減 −3〜+3）、予約の設定・変更・
  取消、残量設定、焦げ付き防止とプッシュ通知のスイッチに対応。
- 開発・実機検証は SR-AX1 で行っています。他機種は未検証です。
- 既知の制限：デバイス側プロパティ系の一部エンドポイントは SR-AX1 で
  公式クラウドがサーバーエラーを返すため、プリセット書き込み・予約
  メモリー・My Style・再加熱・保温オフが失敗する場合があります。

インストールは HACS のカスタムリポジトリに
`https://github.com/KAIUN47/panasonic-kitchen-pocket` を追加してください。

---

## 中文

把松下 KitchenPocket 电饭锅接入 Home Assistant 的非官方自定义集成，
与松下官方无关。

- 用 CLUB Panasonic 邮箱+密码直接登录（无需抓包抄 token），令牌自动
  续期，改密码后会提示重新登录。
- 自动发现账号下的电饭锅，支持多台；运行状态、预约与完成时刻、余米量、
  固件版本一应俱全。
- 选预设、选煮法、选米量（可选范围随煮法自动限制，和官方 App 一致），
  支持银舍利软硬度（水量 −3…+3）、预约的设置/改时/取消、余米量设定、
  防焦糊与推送开关。
- 开发与实测机型为 SR-AX1，其他型号未验证。
- 已知限制：SR-AX1 上设备侧属性通道有官方云端故障，预设写入、预约
  记忆、myStyle、再加热、关保温可能失败，非集成本身的问题。

通过 HACS 自定义仓库添加
`https://github.com/KAIUN47/panasonic-kitchen-pocket` 安装。
