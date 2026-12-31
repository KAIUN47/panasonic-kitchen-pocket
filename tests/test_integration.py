"""在真实的 Home Assistant 核心里跑集成：配置流程、会话隔离、实体/服务、重载时机。

云端全部用假数据，不联网。运行：
pip install pytest-homeassistant-custom-component && pytest tests/
"""
import base64
import json
import time

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.panasonic_rice_cooker import api as api_mod
from custom_components.panasonic_rice_cooker.api import PanasonicApiError, RiceCookerApi
from custom_components.panasonic_rice_cooker.const import DOMAIN

COURSES = {
    "riceTypes": [
        {
            "id": 2,
            "howToCooks": [
                {"id": 1, "name": "銀シャリ", "riceVolumeMin": 0.5, "riceVolumeMax": 2.0,
                 "waterVolumeMin": -3, "waterVolumeMax": 3},
                {"id": 24, "name": "5分がゆ", "riceVolumeMin": 0.25, "riceVolumeMax": 0.25},
            ],
        }
    ]
}
FAVORITES = {
    "currentFavoriteNo": 1,
    "favorites": [
        {"favoriteNo": 1, "riceTypeId": 2, "howToCookId": 1, "volume": 1.0, "waterVolume": 0},
        {"favoriteNo": 3, "riceTypeId": 2, "howToCookId": 24, "volume": 0.25},
    ],
}


def _jwt(expires_in: int) -> str:
    payload = json.dumps({"exp": int(time.time()) + expires_in}).encode()
    return f"h.{base64.urlsafe_b64encode(payload).decode().rstrip('=')}.s"


class FakeCloud:
    """替换 RiceCookerApi._request / login / refresh，并记录调用。"""

    def __init__(self) -> None:
        self.paths: list[str] = []
        self.login_sessions: list = []
        self.request_sessions: list = []
        self.courses_fail = False

    async def request(self, api, method, path, body=None):
        self.paths.append(path)
        self.request_sessions.append(api.session)
        if path == "device/registered":
            return {"products": [
                {"applianceId": "COOKER1", "productCode": "SR-AX1", "categoryId": "SR"}
            ]}
        if path == "rc/products/cooking-properties":
            if self.courses_fail:
                raise PanasonicApiError("502")
            return COURSES
        if path == "rc/products/favorite":
            return FAVORITES
        if path == "rc/devices/properties/operationStatus":
            return {"status": {"id": 1, "name": "待機中"}}
        return {}

    async def login(self, session, email, password):
        self.login_sessions.append(session)
        return {"access_token": _jwt(3600), "refresh_token": "r-login"}


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """允许 HA 加载 custom_components。"""


@pytest.fixture
def cloud(monkeypatch):
    fake = FakeCloud()

    async def refresh(api):
        api.set_tokens(_jwt(3600), "r-new")
        return True

    async def refresh_app_version(api, force=False):
        return False

    monkeypatch.setattr(RiceCookerApi, "_request", lambda api, *a, **kw: fake.request(api, *a, **kw))
    monkeypatch.setattr(RiceCookerApi, "refresh", refresh)
    monkeypatch.setattr(RiceCookerApi, "refresh_app_version", refresh_app_version)
    monkeypatch.setattr(api_mod, "login", fake.login)
    return fake


async def _setup(hass, appliance_id="COOKER1", before_setup=None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=appliance_id,
        data={
            "email": "user@example.com",
            "password": "pw",
            "appliance_id": appliance_id,
            "product_code": "SR-AX1",
            "access_token": _jwt(3600),
            "refresh_token": "r-old",
        },
    )
    entry.add_to_hass(hass)
    if before_setup:
        before_setup(entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _state(hass, platform, key, appliance_id="COOKER1"):
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{appliance_id}_{key}")
    return hass.states.get(entity_id) if entity_id else None


# ── 1. 密码框必须遮盖 ─────────────────────────────────────────────────

def _assert_password_masked(result):
    selector = result["data_schema"].schema["password"]
    assert isinstance(selector, TextSelector)
    assert selector.config["type"] == TextSelectorType.PASSWORD


async def test_password_masked_in_user_and_reauth_forms(hass, cloud):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    _assert_password_masked(result)

    entry = await _setup(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    _assert_password_masked(result)


# ── 2. 会话隔离 ───────────────────────────────────────────────────────

async def test_flow_uses_private_session_and_releases_it(hass, cloud):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "user@example.com", "password": "pw"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    flow_session = cloud.login_sessions[0]
    assert flow_session is not async_get_clientsession(hass)
    assert flow_session.closed  # detach 之后不再持有连接器


async def test_reauth_uses_private_session_and_updates_entry(hass, cloud):
    entry = await _setup(hass)
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "user@example.com", "password": "new-pw"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.data["password"] == "new-pw"
    assert entry.state is ConfigEntryState.LOADED
    assert cloud.login_sessions[0] is not async_get_clientsession(hass)


async def test_each_entry_has_its_own_session(hass, cloud):
    first = await _setup(hass, "COOKER1")
    second = await _setup(hass, "COOKER2")
    s1, s2 = first.runtime_data.api.session, second.runtime_data.api.session
    shared = async_get_clientsession(hass)
    assert len({id(s1), id(s2), id(shared)}) == 3
    assert len({id(s1.cookie_jar), id(s2.cookie_jar), id(shared.cookie_jar)}) == 3

    await hass.config_entries.async_unload(first.entry_id)
    assert s1.closed
    assert not s2.closed


# ── 3. 未经实机验证的功能不再提供 ─────────────────────────────────────

RETIRED = [
    ("button", "warm_keeping_off"),
    ("button", "reheating_on"),
    ("button", "maintenance"),
    ("sensor", "reservation_memory_1"),
    ("sensor", "reservation_memory_2"),
]


async def test_unverified_entities_and_services_are_gone(hass, cloud):
    registry = er.async_get(hass)

    def leftovers_from_old_version(entry):
        for platform, key in [*RETIRED, ("button", "refresh")]:
            registry.async_get_or_create(platform, DOMAIN, f"COOKER1_{key}", config_entry=entry)

    await _setup(hass, before_setup=leftovers_from_old_version)

    for platform, key in RETIRED:
        assert registry.async_get_entity_id(platform, DOMAIN, f"COOKER1_{key}") is None
    for key in ("refresh", "cancel_reservation", "cook_by_selection"):
        assert _state(hass, "button", key) is not None

    assert set(hass.services.async_services()[DOMAIN]) == {
        "cook_reservation", "cook_now", "cancel_reservation",
        "set_reservation_time", "set_remaining_rice",
    }


# ── 4. 刷新 token 不重载，选项变化才重载 ──────────────────────────────

async def test_token_refresh_keeps_pending_selection(hass, cloud):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    registry = er.async_get(hass)

    course = registry.async_get_entity_id("select", DOMAIN, "COOKER1_course_select")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": course, "option": "5分がゆ"}, blocking=True
    )
    switch = registry.async_get_entity_id("switch", DOMAIN, "COOKER1_immediate_cook")
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)

    coordinator.api.set_tokens(_jwt(10), None)  # 即将过期，下次轮询必须刷新
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert entry.data["refresh_token"] == "r-new"  # 新 token 已持久化
    assert entry.runtime_data is coordinator  # 没有重载
    assert hass.states.get(course).state == "5分がゆ"
    assert hass.states.get(switch).state == "on"
    selection = coordinator.active_selection()
    assert selection["how_to_cook_id"] == 24
    assert selection["volume"] == 0.25
    assert selection["immediate"] is True


async def test_changing_options_reloads_entry(hass, cloud):
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(result["flow_id"], {"scan_interval": 600})
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not coordinator
    assert entry.runtime_data.update_interval.total_seconds() == 600


async def test_courses_are_retried_after_a_failed_read(hass, cloud):
    """以前靠刷新 token 时的重载顺带恢复；现在不重载了，必须自己重试。"""
    cloud.courses_fail = True
    entry = await _setup(hass)
    assert entry.runtime_data.course_options() == []
    cloud.courses_fail = False
    await entry.runtime_data.async_refresh()
    assert [name for _, _, name in entry.runtime_data.course_options()] == ["銀シャリ", "5分がゆ"]
