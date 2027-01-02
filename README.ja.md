# Panasonic 炊飯器（KitchenPocket）を Home Assistant で使う

[English](README.md) | **日本語** | [简体中文](README.zh-Hans.md)

**KitchenPocket** アプリ（CLUB Panasonic、日本）に登録された Panasonic の
炊飯器を操作するための、非公式の Home Assistant カスタム統合です。

> **免責事項**：本統合は有志による非公式のもので、パナソニックとは関係が
> なく、同社の承認やサポートを受けたものではありません。公式 KitchenPocket
> アプリと同じクラウド API を利用しています。パナソニックが API を変更した
> 場合、一時的に動作しなくなる可能性があります。利用は自己責任でお願い
> します。

## 機能

- CLUB Panasonic のメールアドレスとパスワードでログイン。トークンの手動
  取得やパケットキャプチャは不要です。トークンは自動更新され、パスワードを
  変更した場合は黙って死なずに再認証（reauth）を求めます。
- アカウントに登録された炊飯器を自動検出。複数台にも対応します（炊飯器
  ごとに設定エントリを追加）。
- 状態表示：運転状態、予約状態と完了時刻、残りごはん量、ファームウェア
  バージョン、ごはん切れ／水切れセンサー。
- アプリと同じ炊き方：メモリー（プリセット）、炊き分けコース、ごはん量を
  選択。選べる量の範囲はコースに応じて自動で制限されます（例：5分がゆは
  0.25 合のみ）。銀シャリの硬さ調整（水加減 −3〜+3）にも対応。
- 予約（設定・時刻変更・取消）、残りごはん量の設定、焦げ付き防止と
  プッシュ通知のスイッチ。
- オートメーション用サービス：`cook_reservation`、`cook_now`（即時炊飯を
  開始します。取り扱い注意）、`cancel_reservation`、
  `set_reservation_time`、`set_remaining_rice`。炊飯の 2 つのサービスには
  メモリー番号（`favorite_no`）が必要で、省略した項目はそのメモリーの内容を
  使います。
- クラウドへ送るアプリバージョンは、最新の KitchenPocket リリースに自動で
  追随します（App Store への確認は 1 日最大 1 回。古いバージョンがクラウドに
  拒否された場合は自動で取得し直してリトライ）。
- ポーリング間隔は設定可能（60〜3600 秒、デフォルト 300 秒）。診断情報の
  エクスポートでは認証情報が伏せ字になります。
- UI 言語：English、日本語、简体中文。

## 検証済み機種

| 機種 | 状態 |
|---|---|
| Panasonic SR-AX1 | ✅ 本機種で開発・実機検証済み |
| その他の KitchenPocket 対応炊飯器 | ❔ 未検証 — 動作報告歓迎 |

## 動作要件

- 公式 KitchenPocket アプリに炊飯器を登録済みの CLUB Panasonic アカウント。
- Home Assistant 2025.8 以降。

## インストール

### HACS 経由（推奨）

1. HACS → Integrations → ⋮ → Custom repositories を開く。
2. `https://github.com/KAIUN47/panasonic-kitchen-pocket` を *Integration*
   として追加。
3. **Panasonic Rice Cooker (KitchenPocket)** をインストールし、Home
   Assistant を再起動。

### 手動

`custom_components/panasonic_rice_cooker` を Home Assistant の
`config/custom_components` ディレクトリへコピーし、再起動してください。

## 設定

**設定 → デバイスとサービス → 統合を追加 → Panasonic Rice Cooker
(KitchenPocket)** を選び、CLUB Panasonic のメールアドレスとパスワードを
入力します。複数台見つかった場合は対象の炊飯器を選択してください。認証情報は
ご自身の Home Assistant インスタンスの設定エントリ内にのみ保存され、
パナソニック公式の認証サービスへのログインにだけ使われます。

## 既知の制限

- クラウドポーリングのみです。これらの炊飯器にはローカル API がないため、
  状態の更新はポーリング間隔ごとになります。
- 再加熱、保温オフ、お手入れ、プリセット書き込み、予約メモリー、My Style には
  対応していません。実機で検証できておらず、SR-AX1 ではその一部に対して
  パナソニックのクラウドがサーバーエラーを返すためです。
- `cook_now` は実際に炊飯を開始します。選択内容をよく確認してください。
- 炊飯と予約には、パナソニックのクラウドからメモリーを読み取る必要があります。
  読み取れない場合は Home Assistant がエラーを表示し、炊飯器には何も送信しません。

## ライセンス

MIT
