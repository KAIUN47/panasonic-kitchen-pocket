"""panasonic_rice_cooker api.py 单元测试。

重点是下单请求体组装（build_cooking_payload）：松下以后改接口时，
先跑这组测试就能定位是哪个字段坏了。全部离线，不碰真实云端。

运行：pip install aiohttp pytest && pytest tests/
"""
import asyncio
import base64
import json

import pytest

from panasonic_rice_cooker import api as api_mod
from panasonic_rice_cooker.api import (
    PanasonicApiError,
    PanasonicAuthError,
    RiceCookerApi,
    build_cooking_payload,
)


def run(coro):
    return asyncio.run(coro)


# ── build_cooking_payload ─────────────────────────────────────────────

def test_payload_reservation_full_11_fields():
    """预约 + 预设（早餐粥形状）：11 个字段齐全且值正确。"""
    body = build_cooking_payload(
        "APPLIANCE1", "SESSION1",
        rice_type_id=2, how_to_cook_id=24, volume=1.0,
        water_volume=-2, reservation_time="08:30",
        registration=True, favorite_no=3,
        rice_bowl={}, rice_brand_id=None,
    )
    assert body == {
        "applianceId": "APPLIANCE1",
        "sessionId": "SESSION1",
        "riceTypeId": 2,
        "howToCookId": 24,
        "volume": 1.0,
        "waterVolume": -2,
        "registration": True,
        "riceBowl": {},
        "favoriteNo": 3,
        "reservationTime": "08:30",
    }
    # riceBrandId=None 时省略，加上后正好是官方的 11 字段全集
    body2 = build_cooking_payload(
        "A", "S", rice_type_id=2, how_to_cook_id=24, volume=1.0,
        favorite_no=3, reservation_time="08:30", rice_brand_id=7,
    )
    assert set(body2) == {
        "applianceId", "sessionId", "riceTypeId", "riceBrandId",
        "howToCookId", "volume", "waterVolume", "favoriteNo",
        "riceBowl", "reservationTime", "registration",
    }


def test_payload_immediate_omits_optional_fields():
    """立即炊饭：reservationTime/favoriteNo/riceBrandId 缺省即省略。"""
    body = build_cooking_payload(
        "A", "S", rice_type_id=2, how_to_cook_id=1, volume=2.0,
    )
    assert "reservationTime" not in body
    assert "favoriteNo" not in body
    assert "riceBrandId" not in body
    assert body["riceBowl"] == {}
    assert body["waterVolume"] == 0
    assert body["registration"] is True


def test_payload_rice_bowl_drops_none():
    body = build_cooking_payload(
        "A", "S", rice_type_id=2, how_to_cook_id=1, volume=1.0,
        rice_bowl={"large": 2, "medium": None, "small": 1},
    )
    assert body["riceBowl"] == {"large": 2, "small": 1}


def test_payload_water_volume_none_passthrough():
    body = build_cooking_payload(
        "A", "S", rice_type_id=2, how_to_cook_id=1, volume=1.0,
        water_volume=None,
    )
    assert body["waterVolume"] is None


# ── 版本工具 ──────────────────────────────────────────────────────────

def test_version_tuple():
    assert api_mod._version_tuple("5.7.1") == (5, 7, 1)
    assert api_mod._version_tuple("5.10.0") > api_mod._version_tuple("5.9.9")
    assert api_mod._version_tuple("bad") == ()
    assert api_mod._version_tuple("") == ()


# ── 假会话 ────────────────────────────────────────────────────────────

class FakeResponse:
    def __init__(self, status=200, json_data=None, text=""):
        self.status = status
        self._json = json_data
        self._text = text if text else (json.dumps(json_data) if json_data is not None else "")
        self.headers = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def text(self):
        return self._text

    async def read(self):
        return self._text.encode()

    async def json(self, content_type=None):
        return self._json

    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError(f"HTTP {self.status}")


class FakeSession:
    """按队列回放响应的假 aiohttp 会话，并记录每次调用。"""

    def __init__(self, responses):
        self._queue = list(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        assert self._queue, "FakeSession 响应队列耗尽"
        return self._queue.pop(0)

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)


def make_api(responses):
    session = FakeSession(responses)
    api = RiceCookerApi(session, access_token="tok", refresh_token="rtok")
    api.retry_delay = 0
    return api, session


# ── fetch_latest_app_version ─────────────────────────────────────────

def test_fetch_latest_app_version_ok():
    session = FakeSession([FakeResponse(200, {"results": [{"version": "5.8.0"}]})])
    assert run(api_mod.fetch_latest_app_version(session)) == "5.8.0"


def test_fetch_latest_app_version_empty_and_error():
    s1 = FakeSession([FakeResponse(200, {"results": []})])
    assert run(api_mod.fetch_latest_app_version(s1)) is None
    s2 = FakeSession([FakeResponse(500, text="boom")])
    assert run(api_mod.fetch_latest_app_version(s2)) is None


# ── _request / cook ───────────────────────────────────────────────────

def test_cook_sends_payload_and_handles_204():
    api, session = make_api([FakeResponse(204)])
    result = run(api.cook(
        "APP1", rice_type_id=2, how_to_cook_id=24, volume=1.0,
        water_volume=-2, reservation_time="08:30", favorite_no=3,
        rice_bowl={"large": 1},
    ))
    assert result == {}
    method, url, kwargs = session.calls[0]
    assert method == "POST"
    assert url.endswith("rc/devices/actions/cooking")
    sent = json.loads(kwargs["data"])
    assert sent["favoriteNo"] == 3
    assert sent["reservationTime"] == "08:30"
    assert sent["riceBowl"] == {"large": 1}
    assert sent["sessionId"] == api._session_id
    assert kwargs["headers"]["Authorization"] == "Bearer tok"
    assert kwargs["headers"]["User-Agent"].startswith("KitchenPocketA/")


def test_request_retries_on_409():
    api, session = make_api([
        FakeResponse(409, text='{"code":"E302L002"}'),
        FakeResponse(200, {"ok": True}),
    ])
    assert run(api.operation_status("APP1")) == {"ok": True}
    assert len(session.calls) == 2


def test_request_auth_error():
    api, _ = make_api([FakeResponse(401, text="no")])
    with pytest.raises(PanasonicAuthError):
        run(api.operation_status("APP1"))


def test_request_api_error_no_retry_for_get():
    api, session = make_api([FakeResponse(500, text="server boom")])
    with pytest.raises(PanasonicApiError):
        run(api.get_registered_devices())
    assert len(session.calls) == 1


def test_request_version_rejected_triggers_upgrade(monkeypatch):
    """云端回 E400Z999（版本被拒）时：跟版成功 → 换新 UA 重发。"""
    async def fake_fetch(session, timeout=15):
        return "9.9.9"

    monkeypatch.setattr(api_mod, "fetch_latest_app_version", fake_fetch)
    api, session = make_api([
        FakeResponse(400, text='{"code":"E400Z999"}'),
        FakeResponse(200, {"ok": True}),
    ])
    assert run(api.operation_status("APP1")) == {"ok": True}
    assert api.app_version == "9.9.9"
    assert session.calls[1][2]["headers"]["User-Agent"] == "KitchenPocketA/9.9.9"


# ── token ─────────────────────────────────────────────────────────────

def _jwt(exp: int) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return f"aaa.{payload}.bbb"


def test_is_token_expiring():
    api, _ = make_api([])
    api.set_tokens(_jwt(9999999999), None)
    assert api.is_token_expiring() is False
    api.set_tokens(_jwt(1000000000), None)
    assert api.is_token_expiring() is True
    api.set_tokens("not-a-jwt", None)
    assert api.is_token_expiring() is True
