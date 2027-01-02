# 在 Home Assistant 中使用松下电饭锅（KitchenPocket）

[English](README.md) | [日本語](README.ja.md) | **简体中文**

把已注册到 **KitchenPocket** 应用（CLUB Panasonic，日本）的松下电饭锅接入
Home Assistant 的非官方自定义集成。

> **免责声明**：本集成由社区自发开发，与松下官方无关，未获得其认可或
> 支持。它调用的是官方 KitchenPocket 应用使用的同一套云端 API；松下
> 随时可能变更该 API，届时本集成可能暂时失效。使用风险自担。

## 功能

- 用 CLUB Panasonic 邮箱和密码直接登录，无需抓包、无需手动抄 token。
  令牌自动续期；修改密码后会提示重新登录（reauth），而不是静默失效。
- 自动发现账号下注册的电饭锅，支持多台（每台各建一个配置条目）。
- 实时状态：运行状态、预约状态与完成时刻、余米量、固件版本，以及
  缺米／缺水传感器。
- 和官方 App 一样的下单方式：选预设（メモリー）、选煮法、选米量，
  可选米量范围随煮法自动限制（例如五分粥只能选 0.25 合），与官方 App
  一致。支持银舍利软硬度（水量微调 −3…+3）。
- 预约（设置／修改时刻／取消）、余米量设定、防焦糊与推送通知开关。
- 供自动化调用的服务：`cook_reservation`、`cook_now`（立即开始炊饭，
  请谨慎使用）、`cancel_reservation`、`set_reservation_time`、
  `set_remaining_rice`。两个炊饭服务必须指定预设号（`favorite_no`），
  没填的内容取自该预设。
- 发给云端的 App 版本号自动跟随 KitchenPocket 最新版（每天最多向
  App Store 核对一次；若云端拒绝旧版本号，会自动跟版并重试，自愈）。
- 轮询间隔可配置（60–3600 秒，默认 300 秒）；诊断信息导出时凭据会
  自动脱敏。
- 界面语言：English、日本語、简体中文。

## 已验证机型

| 机型 | 状态 |
|---|---|
| Panasonic SR-AX1 | ✅ 在此机型上开发并实测 |
| 其他 KitchenPocket 电饭锅 | ❔ 未验证——欢迎反馈 |

## 要求

- 一个 CLUB Panasonic 账号，且电饭锅已在官方 KitchenPocket 应用中
  注册。
- Home Assistant 2025.8 或更新版本。

## 安装

### 通过 HACS（推荐）

1. 打开 HACS → Integrations → ⋮ → Custom repositories。
2. 添加 `https://github.com/KAIUN47/panasonic-kitchen-pocket`，
   类型选 *Integration*。
3. 安装 **Panasonic Rice Cooker (KitchenPocket)** 并重启 Home Assistant。

### 手动安装

把 `custom_components/panasonic_rice_cooker` 复制到 Home Assistant 的
`config/custom_components` 目录，然后重启。

## 配置

进入 **设置 → 设备与服务 → 添加集成 → Panasonic Rice Cooker
(KitchenPocket)**，输入 CLUB Panasonic 邮箱和密码；若发现多台电饭锅，
选择要添加的那台。你的凭据只保存在你自己 Home Assistant 实例的配置
条目中，仅用于登录松下官方认证服务。

## 已知限制

- 仅云端轮询——这类电饭锅没有本地 API，状态按轮询间隔更新。
- 暂不支持再加热、关闭保温、保养、预设写入、预约记忆和 My Style：这些功能
  还没有在真机上验证过，其中几项在 SR-AX1 上松下云端会返回服务器错误。
- `cook_now` 会真的开始煮饭，下单前请仔细确认所选内容。
- 炊饭和预约都要先从松下云端读到预设；读不到时 Home Assistant 会报错，
  不会向电饭锅发送任何内容。

## 许可证

MIT
