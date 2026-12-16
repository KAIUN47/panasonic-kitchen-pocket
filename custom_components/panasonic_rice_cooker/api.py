"""Panasonic 电饭锅 API 客户端（KitchenPocket / CLUB Panasonic）。

全异步实现（aiohttp，v3.5.0 起）：

  - 用邮箱+密码全自动登录（Auth0 cross-origin，无需浏览器/回调粘贴）
  - 设备发现、状态读取、取消/修改预约等电饭锅接口
  - 下单请求体组装抽为纯函数 build_cooking_payload()，可独立单元测试

会话由调用方注入（HA 内用 async_get_clientsession 的共享会话）。
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import secrets
import time
import uuid
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

import aiohttp

from .const import (
    API_KEY,
    APP_STORE_LOOKUP_URL,
    APP_VERSION_CHECK_INTERVAL,
    APP_VERSION_FALLBACK,
    AUTH0_AUDIENCE,
    AUTH0_CLIENT_ID,
    AUTH0_CONNECTION,
    AUTH0_DOMAIN,
    AUTH0_REDIRECT_URI,
    AUTH0_SCOPE,
    AUTH0_TOKEN_URL,
    KAPF_API_BASE_URL,
    RICE_COOKER_CATEGORY,
    RICE_COOKER_EOJ,
    VERSION_REJECTED_CODE,
)

_LOGGER = logging.getLogger(__name__)

_ANDROID_CLIENT_B64 = base64.b64encode(
    json.dumps(
        {"name": "Auth0.Android", "env": {"android": "31"}, "version": "2.5.0"},
        separators=(",", ":"),
    ).encode()
).decode()
_JS_CLIENT_B64 = base64.b64encode(
    json.dumps({"name": "auth0.js", "version": "9.19.0"}, separators=(",", ":")).encode()
).decode()

_UA_BROWSER = (
    "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/108.0.0.0 Mobile Safari/537.36"
)

_TIMEOUT = aiohttp.ClientTimeout(total=30)


class PanasonicAuthError(Exception):
    """登录/鉴权失败。"""


class PanasonicApiError(Exception):
    """接口调用失败。"""


def _pkce() -> tuple[str, str, str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).decode().rstrip("=")
    return verifier, challenge, secrets.token_urlsafe(16), secrets.token_urlsafe(16)


def _authorize_url(challenge: str, state: str, nonce: str, login_ticket: str | None = None) -> str:
    params = [
        f"scope={quote(AUTH0_SCOPE)}",
        f"audience={quote(AUTH0_AUDIENCE)}",
        "response_type=code",
        f"code_challenge={challenge}",
        "code_challenge_method=S256",
        f"auth0Client={quote(_ANDROID_CLIENT_B64)}",
        f"client_id={AUTH0_CLIENT_ID}",
        f"redirect_uri={quote(AUTH0_REDIRECT_URI)}",
        f"state={state}",
        f"nonce={nonce}",
    ]
    if login_ticket:
        params.append(f"realm={AUTH0_CONNECTION}")
        params.append(f"login_ticket={quote(login_ticket)}")
    return f"https://{AUTH0_DOMAIN}/authorize?" + "&".join(params)


def _version_tuple(version: str) -> tuple[int, ...]:
    """把 '5.7.1' 解析成可比较的元组；解析失败返回空元组。"""
    try:
        return tuple(int(x) for x in version.strip().split("."))
    except (ValueError, AttributeError):
        return ()


async def fetch_latest_app_version(
    session: aiohttp.ClientSession, timeout: int = 15
) -> str | None:
    """从 App Store 官方查询接口获取 KitchenPocket 最新版本号。

    成功返回如 '5.7.1' 的字符串；任何失败返回 None（调用方应保留现值）。
    """
    try:
        async with session.get(
            APP_STORE_LOOKUP_URL,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            resp.raise_for_status()
            payload = await resp.json(content_type=None)
        results = payload.get("results") or []
        if not results:
            return None
        version = str(results[0].get("version") or "").strip()
        return version if _version_tuple(version) else None
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("获取 App 最新版本失败: %s", err)
        return None


async def login(
    session: aiohttp.ClientSession, email: str, password: str
) -> dict[str, Any]:
    """用邮箱+密码登录，返回 token 字典（含 access_token / refresh_token）。"""
    headers = {"User-Agent": _UA_BROWSER, "Accept-Language": "ja-JP,ja;q=0.9,en;q=0.8"}
    verifier, challenge, state, nonce = _pkce()

    # 1) 预热，拿到 did/_csrf/auth0 等 cookie
    async with session.get(
        _authorize_url(challenge, state, nonce), headers=headers, timeout=_TIMEOUT
    ) as resp:
        await resp.read()

    # 2) cross-origin 校验账号密码 → login_ticket
    async with session.post(
        f"https://{AUTH0_DOMAIN}/co/authenticate",
        json={
            "client_id": AUTH0_CLIENT_ID,
            "username": email,
            "password": password,
            "realm": AUTH0_CONNECTION,
            "credential_type": "http://auth0.com/oauth/grant-type/password-realm",
        },
        headers={
            **headers,
            "Content-Type": "application/json",
            "Origin": f"https://{AUTH0_DOMAIN}",
            "Referer": f"https://{AUTH0_DOMAIN}/",
            "Auth0-Client": _JS_CLIENT_B64,
            "Accept": "application/json",
        },
        timeout=_TIMEOUT,
        allow_redirects=False,
    ) as resp:
        if resp.status != 200:
            raise PanasonicAuthError(f"账号或密码错误（/co/authenticate {resp.status}）")
        data = await resp.json(content_type=None)
    login_ticket = data.get("login_ticket")
    if not login_ticket:
        raise PanasonicAuthError("登录未返回 login_ticket")

    # 3) 带 login_ticket 走 /authorize → 自定义 scheme 回调里取 code
    code = None
    url = _authorize_url(challenge, state, nonce, login_ticket)
    for _ in range(10):
        async with session.get(
            url, headers=headers, timeout=_TIMEOUT, allow_redirects=False
        ) as r:
            loc = r.headers.get("Location", "")
            await r.read()
        if not loc:
            break
        if loc.startswith("com.panasonic.jp.kitchenpocket.auth0://"):
            code = parse_qs(urlparse(loc).query).get("code", [None])[0]
            break
        url = loc if loc.startswith("http") else f"https://{AUTH0_DOMAIN}{loc}"
    if not code:
        raise PanasonicAuthError("未能取得 authorization code")

    # 4) code → token
    async with session.post(
        AUTH0_TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "client_id": AUTH0_CLIENT_ID,
            "code": code,
            "redirect_uri": AUTH0_REDIRECT_URI,
            "code_verifier": verifier,
        },
        headers=headers,
        timeout=_TIMEOUT,
    ) as r:
        if r.status != 200:
            raise PanasonicAuthError(f"换取 token 失败（{r.status}）")
        return await r.json(content_type=None)


def build_cooking_payload(
    appliance_id: str,
    session_id: str,
    *,
    rice_type_id: int,
    how_to_cook_id: int,
    volume: float,
    water_volume: int | None = 0,
    reservation_time: str | None = None,
    registration: bool = True,
    favorite_no: int | None = None,
    rice_bowl: dict[str, Any] | None = None,
    rice_brand_id: int | None = None,
) -> dict[str, Any]:
    """组装炊饭/预约下单（POST rc/devices/actions/cooking）的请求体。纯函数。

    与官方 App 的 RCCookingRequestEntity 对齐（共 11 个字段）：
    applianceId / sessionId / riceTypeId / riceBrandId / howToCookId /
    volume / waterVolume / favoriteNo / riceBowl / reservationTime /
    registration。其中 favoriteNo、riceBrandId、reservationTime 在值为
    None 时按官方 Gson 序列化习惯省略不发；其余字段恒发。

    2026-12-13 实机教训：favoriteNo 缺失时服务器回 400 E302L016，
    用预设炊饭必须传；riceBowl 里 None 的碗型要剔除。
    """
    body: dict[str, Any] = {
        "applianceId": appliance_id,
        "sessionId": session_id,
        "riceTypeId": rice_type_id,
        "howToCookId": how_to_cook_id,
        "volume": volume,
        "waterVolume": water_volume,
        "registration": registration,
        "riceBowl": {k: v for k, v in (rice_bowl or {}).items() if v is not None},
    }
    if favorite_no is not None:
        body["favoriteNo"] = favorite_no
    if rice_brand_id is not None:
        body["riceBrandId"] = rice_brand_id
    if reservation_time:
        body["reservationTime"] = reservation_time
    return body

class RiceCookerApi:
    """电饭锅云端 API 客户端（全异步，会话由外部注入）。"""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        access_token: str | None = None,
        refresh_token: str | None = None,
    ) -> None:
        self._session = session
        self._access_token = access_token
        self._refresh_token = refresh_token
        self._app_version = APP_VERSION_FALLBACK
        self._app_version_checked_at = 0.0
        # 写操作 409 退避间隔（秒）；测试时可调小
        self.retry_delay = 30.0
        # 与官方 App 一致：整个进程共用一个持久 sessionId（App 是本地持久化 ID）
        self._session_id = str(uuid.uuid4())

    @property
    def session(self) -> aiohttp.ClientSession:
        return self._session

    # ── token ────────────────────────────────────────────────────────────
    @property
    def access_token(self) -> str | None:
        return self._access_token

    @property
    def refresh_token(self) -> str | None:
        return self._refresh_token

    def is_token_expiring(self, margin_seconds: int = 300) -> bool:
        if not self._access_token:
            return True
        try:
            payload_b64 = self._access_token.split(".")[1]
            payload_b64 += "=" * (-len(payload_b64) % 4)
            exp = json.loads(base64.urlsafe_b64decode(payload_b64)).get("exp", 0)
            return time.time() + margin_seconds >= exp
        except Exception:  # noqa: BLE001
            return True

    async def refresh(self) -> bool:
        """用 refresh_token 刷新 access_token，成功返回 True。"""
        if not self._refresh_token:
            return False
        try:
            async with self._session.post(
                AUTH0_TOKEN_URL,
                data={
                    "grant_type": "refresh_token",
                    "client_id": AUTH0_CLIENT_ID,
                    "refresh_token": self._refresh_token,
                },
                timeout=_TIMEOUT,
            ) as r:
                r.raise_for_status()
                data = await r.json(content_type=None)
            self._access_token = data.get("access_token", self._access_token)
            if data.get("refresh_token"):
                self._refresh_token = data["refresh_token"]
            return bool(self._access_token)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("刷新 token 失败: %s", err)
            return False

    def set_tokens(self, access_token: str, refresh_token: str | None) -> None:
        self._access_token = access_token
        if refresh_token:
            self._refresh_token = refresh_token

    # ── App 版本管理 ──────────────────────────────────────────────────────
    @property
    def app_version(self) -> str:
        return self._app_version

    async def refresh_app_version(self, force: bool = False) -> bool:
        """按节流间隔（或强制）从 App Store 同步最新 App 版本。

        仅当查到的版本不低于当前值时才采用。返回是否更新了版本。
        """
        now = time.monotonic()
        if not force and now - self._app_version_checked_at < APP_VERSION_CHECK_INTERVAL:
            return False
        self._app_version_checked_at = now
        latest = await fetch_latest_app_version(self._session)
        if latest is None:
            return False
        if _version_tuple(latest) >= _version_tuple(self._app_version) and latest != self._app_version:
            _LOGGER.info("App 版本跟随商店更新: %s -> %s", self._app_version, latest)
            self._app_version = latest
            return True
        return False

    # ── 通用请求 ──────────────────────────────────────────────────────────
    def _headers(self) -> dict[str, str]:
        h = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-API-Key": API_KEY,
            "User-Agent": f"KitchenPocketA/{self._app_version}",
        }
        if self._access_token:
            h["Authorization"] = f"Bearer {self._access_token}"
        return h

    async def _request(self, method: str, path: str, body: dict | None = None) -> Any:
        url = f"{KAPF_API_BASE_URL}/{path}"
        data = json.dumps(body, separators=(",", ":")) if body is not None else None
        # 写操作后设备有一段“同步忙”窗口，后续写操作会回 409
        # E302L002 / E302L017（他の登録ユーザーが操作中）。实测等待数十秒至
        # 数分钟后即可成功，故对写操作做 30 秒间隔、最多 8 次的退避重试。
        attempts = 8 if method in ("POST", "PUT") else 1
        version_retried = False
        for attempt in range(attempts):
            async with self._session.request(
                method, url, headers=self._headers(), data=data, timeout=_TIMEOUT
            ) as resp:
                text = await resp.text()
                status = resp.status
            if (
                status >= 400
                and not version_retried
                and VERSION_REJECTED_CODE in (text or "")
            ):
                # App 版本被云端拒绝：现抓最新版、换 UA 后重发这一次请求
                version_retried = True
                _LOGGER.warning("云端拒绝当前 App 版本（%s），尝试跟版后重试", VERSION_REJECTED_CODE)
                if await self.refresh_app_version(force=True):
                    continue
            if status in (401, 403):
                raise PanasonicAuthError(f"鉴权失败（{status}）")
            if status == 409 and attempt < attempts - 1:
                _LOGGER.info("设备忙（409），%s 秒后重试 %s %s（第 %d 次）", self.retry_delay, method, path, attempt + 2)
                await asyncio.sleep(self.retry_delay)
                continue
            if status >= 400:
                raise PanasonicApiError(f"{method} {path} -> {status} {text[:200]}")
            if status == 204 or not text:
                return {}
            return json.loads(text)
        return {}

    # ── 设备发现 ──────────────────────────────────────────────────────────
    async def get_registered_devices(self) -> list[dict[str, Any]]:
        data = await self._request("GET", "device/registered")
        return data.get("products", []) if isinstance(data, dict) else []

    async def find_rice_cookers(self) -> list[dict[str, Any]]:
        """返回账号下全部电饭锅（多设备支持）。"""
        return [
            d
            for d in await self.get_registered_devices()
            if d.get("eoj") == RICE_COOKER_EOJ or d.get("categoryId") == RICE_COOKER_CATEGORY
        ]

    async def find_rice_cooker(self) -> dict[str, Any] | None:
        cookers = await self.find_rice_cookers()
        return cookers[0] if cookers else None

    # ── 读取 ──────────────────────────────────────────────────────────────
    async def operation_status(self, appliance_id: str) -> dict[str, Any]:
        return await self._request("POST", "rc/devices/properties/operationStatus", {"applianceId": appliance_id})

    async def remaining_rice(self, appliance_id: str) -> dict[str, Any]:
        return await self._request("POST", "rc/products/remaining-amounts/rice", {"applianceId": appliance_id})

    async def firmware(self, appliance_id: str) -> dict[str, Any]:
        return await self._request("POST", "rc/devices/properties/firmwareVersion", {"applianceId": appliance_id})

    async def cooking_properties(self, appliance_id: str) -> dict[str, Any]:
        return await self._request("POST", "rc/products/cooking-properties", {"applianceId": appliance_id})

    # ── 读取（扩展） ──────────────────────────────────────────────────────
    async def favorites(self, appliance_id: str) -> dict[str, Any]:
        """云端预设列表（rc/products/favorite，含 currentFavoriteNo）。"""
        return await self._request("POST", "rc/products/favorite", {"applianceId": appliance_id})

    async def device_favorite(self, appliance_id: str) -> dict[str, Any]:
        """设备侧预设。注意：实测该接口持续返回 502 E302L003，调用方需容错。"""
        return await self._request("POST", "rc/devices/properties/favorite", {"applianceId": appliance_id, "sessionId": self._session_id})

    async def reservation_memory(self, appliance_id: str) -> dict[str, Any]:
        """预约记忆时刻 1/2。实测持续 502 E302L009，调用方需容错。"""
        return await self._request("POST", "rc/devices/properties/reservationMemory", {"applianceId": appliance_id, "sessionId": self._session_id})

    async def my_style(self, appliance_id: str) -> dict[str, Any]:
        """我的口感（硬度/粘度）。实测持续 502 E302L005，调用方需容错。"""
        return await self._request("POST", "rc/devices/properties/myStyle", {"applianceId": appliance_id, "sessionId": self._session_id})

    async def burn_suppression(self, appliance_id: str) -> dict[str, Any]:
        return await self._request("POST", "rc/devices/properties/burnSuppression", {"applianceId": appliance_id})

    async def sequence_tuneup(self, appliance_id: str) -> dict[str, Any]:
        return await self._request("POST", "rc/devices/properties/sequenceTuneup", {"applianceId": appliance_id})

    async def push_settings(self, appliance_id: str) -> dict[str, Any]:
        return await self._request("POST", "rc/settings/push", {"applianceId": appliance_id})

    async def rice_brand_history(self, appliance_id: str) -> dict[str, Any]:
        return await self._request("POST", "rc/histories/rice-brand-complete", {"applianceId": appliance_id})

    async def rice_brands(self, appliance_id: str) -> dict[str, Any]:
        return await self._request("POST", "rc/products/rice-brand", {"applianceId": appliance_id})

    async def ec_site_links(self, appliance_id: str) -> dict[str, Any]:
        return await self._request("POST", "rc/products/ec-site-links", {"applianceId": appliance_id})

    # ── 控制 ──────────────────────────────────────────────────────────────
    async def cancel_reservation(self, appliance_id: str) -> dict[str, Any]:
        """取消预约（实测返回 204）。"""
        return await self._request(
            "POST",
            "rc/devices/actions/reservationCancel",
            {"applianceId": appliance_id, "sessionId": self._session_id},
        )

    async def set_reservation_finish(self, appliance_id: str, finish_time: str) -> dict[str, Any]:
        """修改【已存在】预约的完成时刻，finish_time 形如 "08:30"（JST，10 分步进）。"""
        return await self._request(
            "PUT",
            "rc/devices/properties/operationStatus/reservationTime",
            {"applianceId": appliance_id, "cookingFinish": finish_time, "sessionId": self._session_id},
        )

    async def set_favorite(self, appliance_id: str, favorite_no: int, how_to_cook_id: int, rice_type_id: int, rice_volume: float, water_volume: int = 0, rice_brand_id: int | None = None) -> dict[str, Any]:
        """注册/覆盖一个预设（PUT rc/devices/properties/favorite）。"""
        body: dict[str, Any] = {
            "applianceId": appliance_id,
            "sessionId": self._session_id,
            "favoriteNo": favorite_no,
            "howToCookId": how_to_cook_id,
            "riceTypeId": rice_type_id,
            "riceVolume": rice_volume,
            "waterVolume": water_volume,
        }
        if rice_brand_id is not None:
            body["riceBrandId"] = rice_brand_id
        return await self._request("PUT", "rc/devices/properties/favorite", body)

    async def set_reservation_memory(self, appliance_id: str, time1: str, time2: str) -> dict[str, Any]:
        """设置预约记忆时刻 1/2（形如 "08:30"）。"""
        return await self._request("PUT", "rc/devices/properties/reservationMemory", {
            "applianceId": appliance_id, "sessionId": self._session_id,
            "reservationMemoryTime1": time1, "reservationMemoryTime2": time2,
        })

    async def set_my_style(self, appliance_id: str, rice_type_id: int, hardness: int, tenacity: int) -> dict[str, Any]:
        return await self._request("PUT", "rc/devices/properties/myStyle", {
            "applianceId": appliance_id, "sessionId": self._session_id,
            "riceTypeId": rice_type_id, "hardness": hardness, "tenacity": tenacity,
        })

    async def set_burn_suppression(self, appliance_id: str, value: int) -> dict[str, Any]:
        return await self._request("PUT", "rc/devices/properties/burnSuppression", {
            "applianceId": appliance_id, "sessionId": self._session_id, "burnSuppressionValue": value,
        })

    async def set_sequence_tuneup(self, appliance_id: str, version: int) -> dict[str, Any]:
        return await self._request("PUT", "rc/devices/properties/sequenceTuneup", {
            "applianceId": appliance_id, "sessionId": self._session_id, "version": version,
        })

    async def set_push(self, appliance_id: str, enable: bool) -> dict[str, Any]:
        return await self._request("PUT", "rc/settings/push", {
            "applianceId": appliance_id, "enablePush": enable,
        })

    async def set_remaining_rice(self, appliance_id: str, remaining_amount: int) -> dict[str, Any]:
        """手动校准余米量（该接口无 sessionId 字段）。"""
        return await self._request("PUT", "rc/products/remaining-amounts/rice", {
            "applianceId": appliance_id, "remainingAmount": remaining_amount,
        })

    async def reheating_on(self, appliance_id: str) -> dict[str, Any]:
        """开始再加热（物理动作，未做实机测试）。"""
        return await self._request("POST", "rc/devices/actions/reheatingOn", {"applianceId": appliance_id, "sessionId": self._session_id})

    async def warm_keeping_off(self, appliance_id: str) -> dict[str, Any]:
        """关闭保温（SR-AX1 本无保温功能，未做实机测试）。"""
        return await self._request("POST", "rc/devices/actions/warmKeepingOff", {"applianceId": appliance_id, "sessionId": self._session_id})

    async def maintenance(self, appliance_id: str) -> dict[str, Any]:
        """保养动作（物理动作，未做实机测试）。"""
        return await self._request("POST", "rc/devices/actions/maintenance", {"applianceId": appliance_id, "sessionId": self._session_id})

    async def cook(
        self,
        appliance_id: str,
        rice_type_id: int,
        how_to_cook_id: int,
        volume: float,
        water_volume: int | None = 0,
        reservation_time: str | None = None,
        registration: bool = True,
        favorite_no: int | None = None,
        rice_bowl: dict[str, Any] | None = None,
        rice_brand_id: int | None = None,
    ) -> dict[str, Any]:
        """下达炊饭/创建预约（2026-12-13 实机验证通过，返回 204）。

        请求体组装见 build_cooking_payload()：favoriteNo 必传（预设炊饭）、
        riceBowl 剔除 None 项，缺字段会回 400 E302L016。
        reservation_time 为 None 表示立即炊饭；传 "HH:MM" 表示预约。
        """
        body = build_cooking_payload(
            appliance_id,
            self._session_id,
            rice_type_id=rice_type_id,
            how_to_cook_id=how_to_cook_id,
            volume=volume,
            water_volume=water_volume,
            reservation_time=reservation_time,
            registration=registration,
            favorite_no=favorite_no,
            rice_bowl=rice_bowl,
            rice_brand_id=rice_brand_id,
        )
        return await self._request("POST", "rc/devices/actions/cooking", body)
