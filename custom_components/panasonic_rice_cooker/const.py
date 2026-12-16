"""Panasonic 电饭锅 (KitchenPocket) 集成常量。"""
from __future__ import annotations

DOMAIN = "panasonic_rice_cooker"

# ── KitchenPocket / KAPF 云端 API ────────────────────────────────────────────
KAPF_API_BASE_URL = "https://api.kitchen-appliances-pf.com/api/kapf/v1"
API_KEY = "x6pdB3r5z2eqDCgwf0gF1Ffre7Au7Km3YoFY0fDh"
# 服务器会校验 App 版本，过旧会被拒（E400Z999）。运行时会从 App Store
# 查询接口自动获取最新版（见 api.fetch_latest_app_version），这里只是
# 查询失败且无缓存时的保底值，不再需要手动跟版。
APP_VERSION_FALLBACK = "5.7.1"
USER_AGENT = f"KitchenPocketA/{APP_VERSION_FALLBACK}"
# KitchenPocket 的 App Store 查询（按 bundleId 查日本区，免密钥官方接口）
APP_STORE_LOOKUP_URL = (
    "https://itunes.apple.com/jp/lookup"
    "?bundleId=com.panasonic.jp.kitchenpocket"
)
APP_VERSION_CHECK_INTERVAL = 24 * 3600  # 秒：每 24 小时检查一次新版本
VERSION_REJECTED_CODE = "E400Z999"      # 云端“App 版本过旧”错误码

# ── Auth0 / CLUB Panasonic 登录 ──────────────────────────────────────────────
AUTH0_DOMAIN = "auth.digital.panasonic.com"
AUTH0_CLIENT_ID = "w7UI3iLByFFz3GOj6Ef6BCHfPczOcsy8"
AUTH0_CONNECTION = "CLUBPanasonic-Authentication"
AUTH0_TOKEN_URL = f"https://{AUTH0_DOMAIN}/oauth/token"
AUTH0_AUDIENCE = f"https://club.panasonic.jp/{AUTH0_CLIENT_ID}/api/v1/"
AUTH0_REDIRECT_URI = (
    "com.panasonic.jp.kitchenpocket.auth0://"
    "auth.digital.panasonic.com/android/com.panasonic.jp.kitchenpocket/callback"
)
# scope 必须包含 demand_response.service，否则电饭锅平台返回 403。
AUTH0_SCOPE = (
    "openid kitchenpocket.service smartrf_prd.control "
    "eatpick.service demand_response.service offline_access"
)

# ── 设备识别 ────────────────────────────────────────────────────────────────
RICE_COOKER_EOJ = "03FA"      # ECHONET-Lite 物件码（松下电饭锅）
RICE_COOKER_CATEGORY = "SR"   # categoryId = 炊飯器

# ── 配置项键名 ──────────────────────────────────────────────────────────────
CONF_APPLIANCE_ID = "appliance_id"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_PRODUCT_CODE = "product_code"
CONF_ACCESS_TOKEN = "access_token"
CONF_REFRESH_TOKEN = "refresh_token"

# ── 运行参数 ────────────────────────────────────────────────────────────────
DEFAULT_SCAN_INTERVAL = 300  # 秒（5 分钟）

# 运行状态 id（status.id）：1=待機中, 9=予約中（其余直接用接口返回的中/日文名）
RC_STATUS_STANDBY = 1
RC_STATUS_RESERVED = 9
