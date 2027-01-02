"""在真实的 Home Assistant 核心里跑集成：配置流程、会话隔离、实体/服务、重载时机、下单保护。

云端全部用假数据，不联网。运行：
pip install pytest-homeassistant-custom-component && pytest tests/
"""
import base64
import copy
import json
import string
import time
from pathlib import Path

import aiohttp
import pytest
import voluptuous as vol
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.panasonic_rice_cooker import api as api_mod
from custom_components.panasonic_rice_cooker.api import (
    PanasonicApiError,
    PanasonicAuthError,
    RiceCookerApi,
)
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
        {"favoriteNo": 1, "riceTypeId": 2, "howToCookId": 1, "volume": 1.0, "waterVolume": 3,
         "reservationTime": "12:00", "riceBowl": {"large": 1, "medium": None, "small": 2},
         "riceBrandId": 7},
        {"favoriteNo": 3, "riceTypeId": 2, "howToCookId": 24, "volume": 0.25, "waterVolume": 0,
         "reservationTime": "08:30", "riceBowl": {"large": None, "medium": 1, "small": None},
         "riceBrandId": None},
    ],
}
COURSES_PATH = "rc/products/cooking-properties"
FAVORITES_PATH = "rc/products/favorite"
COOK_PATH = "rc/devices/actions/cooking"


def _jwt(expires_in: int) -> str:
    payload = json.dumps({"exp": int(time.time()) + expires_in}).encode()
    return f"h.{base64.urlsafe_b64encode(payload).decode().rstrip('=')}.s"


class FakeCloud:
    """替换 RiceCookerApi._request / login / refresh，并记录调用。"""

    def __init__(self) -> None:
        self.paths: list[str] = []
        self.login_sessions: list = []
        self.request_sessions: list = []
        self.cooked: list[dict] = []  # 发给电饭锅的炊饭/预约指令
        self.errors: dict[str, Exception] = {}  # 路径 -> 读取时抛出的错误
        self.favorites = copy.deepcopy(FAVORITES)

    async def request(self, api, method, path, body=None):
        self.paths.append(path)
        self.request_sessions.append(api.session)
        if path in self.errors:
            raise self.errors[path]
        if path == COOK_PATH:
            self.cooked.append({k: v for k, v in body.items() if k != "sessionId"})
        if path == "device/registered":
            return {"products": [
                {"applianceId": "COOKER1", "productCode": "SR-AX1", "categoryId": "SR"}
            ]}
        if path == COURSES_PATH:
            return COURSES
        if path == FAVORITES_PATH:
            return copy.deepcopy(self.favorites)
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


async def _call(hass, platform, key, service, **data):
    """操作本集成的一个实体（等同于在界面上点）。"""
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"COOKER1_{key}")
    await hass.services.async_call(
        platform, service, {"entity_id": entity_id, **data}, blocking=True
    )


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
    cloud.errors[COURSES_PATH] = PanasonicApiError("502")
    entry = await _setup(hass)
    assert entry.runtime_data.course_options() == []
    cloud.errors.clear()
    await entry.runtime_data.async_refresh()
    assert [name for _, _, name in entry.runtime_data.course_options()] == ["銀シャリ", "5分がゆ"]


# ── 5. 读不到预设就什么都不发，也不拿固定值顶替 ───────────────────────

READ_ERRORS = [
    PanasonicApiError("502"),
    PanasonicAuthError("401"),
    aiohttp.ClientConnectionError("offline"),
    TimeoutError(),
    ValueError("not json"),
]


@pytest.mark.parametrize("error", READ_ERRORS, ids=lambda e: type(e).__name__)
@pytest.mark.parametrize("readable_at_last_poll", [True, False])
async def test_start_button_sends_nothing_when_presets_unreadable(
    hass, cloud, error, readable_at_last_poll
):
    if not readable_at_last_poll:
        cloud.errors[FAVORITES_PATH] = error
    await _setup(hass)
    cloud.errors[FAVORITES_PATH] = error
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, "button", "cook_by_selection", "press")
    assert "nothing was sent" in str(err.value)
    assert cloud.cooked == []


async def test_start_button_refuses_until_the_selection_is_known(hass, cloud):
    """界面还显示未知时，即使这一刻云端又读得到了，也不能替用户下单。"""
    cloud.errors[FAVORITES_PATH] = PanasonicApiError("502")
    entry = await _setup(hass)
    cloud.errors.clear()
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, "button", "cook_by_selection", "press")
    assert "nothing was sent" in str(err.value)
    assert cloud.cooked == []
    await entry.runtime_data.async_refresh()
    await _call(hass, "button", "cook_by_selection", "press")
    assert cloud.cooked == [{**PRESET_1, "reservationTime": "12:00"}]


@pytest.mark.parametrize("error", READ_ERRORS, ids=lambda e: type(e).__name__)
@pytest.mark.parametrize(
    ("action", "data"), [("cook_now", {}), ("cook_reservation", {"reservation_time": "08:30"})]
)
async def test_cook_actions_send_nothing_when_preset_unreadable(hass, cloud, action, data, error):
    await _setup(hass)
    cloud.errors[FAVORITES_PATH] = error
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(DOMAIN, action, {"favorite_no": 3, **data}, blocking=True)
    assert "nothing was sent" in str(err.value)
    assert cloud.cooked == []


@pytest.mark.parametrize("favorites", [
    {},  # 云端回了空内容
    {"currentFavoriteNo": 1, "favorites": None},
    {"currentFavoriteNo": 1, "favorites": [{"favoriteNo": 1}]},  # 有预设但内容不全
])
async def test_nothing_is_sent_when_preset_is_missing_or_incomplete(hass, cloud, favorites):
    cloud.favorites = favorites
    await _setup(hass)
    with pytest.raises(HomeAssistantError):
        await _call(hass, "button", "cook_by_selection", "press")
    for favorite_no in (0, 1, 9):
        with pytest.raises(HomeAssistantError):
            await hass.services.async_call(
                DOMAIN, "cook_now", {"favorite_no": favorite_no}, blocking=True
            )
    assert cloud.cooked == []


async def test_selected_preset_is_never_replaced_by_another(hass, cloud):
    """选了预设 3，之后它从列表里消失：不能拿当前预设（1）顶替。"""
    entry = await _setup(hass)
    await _call(hass, "select", "favorite_select", "select_option", option="预设3")
    del cloud.favorites["favorites"][1]
    await entry.runtime_data.async_refresh()
    assert entry.runtime_data.active_selection()["favorite_no"] == 3
    with pytest.raises(HomeAssistantError):
        await _call(hass, "button", "cook_by_selection", "press")
    assert cloud.cooked == []


async def test_cook_actions_need_a_preset(hass, cloud):
    await _setup(hass)
    for action, data in [("cook_now", {}), ("cook_reservation", {"reservation_time": "08:30"})]:
        with pytest.raises(vol.Invalid):
            await hass.services.async_call(DOMAIN, action, data, blocking=True)
    assert cloud.cooked == []


async def test_selection_is_unknown_when_presets_unreadable(hass, cloud):
    """界面也不能显示编出来的选择；这时选预设会被拒绝，不留下张冠李戴的内容。"""
    cloud.errors[FAVORITES_PATH] = PanasonicApiError("502")
    entry = await _setup(hass)
    for platform, key in [
        ("select", "favorite_select"), ("select", "course_select"), ("number", "volume_select"),
        ("number", "hardness_select"), ("time", "reservation_time_set"),
    ]:
        assert _state(hass, platform, key).state == "unknown", key
    with pytest.raises(HomeAssistantError):
        await _call(hass, "select", "favorite_select", "select_option", option="预设3")
    assert entry.runtime_data.pending == {}


# ── 6. 下达的就是界面上显示的，没动过的内容原样保留 ───────────────────

PRESET_1 = {
    "applianceId": "COOKER1", "favoriteNo": 1, "riceTypeId": 2, "howToCookId": 1, "volume": 1.0,
    "waterVolume": 3, "riceBowl": {"large": 1, "small": 2}, "riceBrandId": 7, "registration": True,
}
PRESET_3 = {
    "applianceId": "COOKER1", "favoriteNo": 3, "riceTypeId": 2, "howToCookId": 24, "volume": 0.25,
    "waterVolume": 0, "riceBowl": {"medium": 1}, "registration": True,
}


async def test_start_button_sends_what_is_shown(hass, cloud):
    await _setup(hass)
    assert _state(hass, "time", "reservation_time_set").state == "12:00:00"  # 预设 1 自己的时刻
    await _call(hass, "button", "cook_by_selection", "press")
    assert cloud.cooked == [{**PRESET_1, "reservationTime": "12:00"}]

    await _call(hass, "number", "volume_select", "set_value", value=1.5)
    await _call(hass, "switch", "immediate_cook", "turn_on")
    await _call(hass, "button", "cook_by_selection", "press")
    assert cloud.cooked[1] == {**PRESET_1, "volume": 1.5}


async def test_start_button_keeps_bowls_and_brand_edited_in_the_app(hass, cloud):
    """碗型和米品牌在 HA 里看不到，必须用预设此刻的内容，不能用上次轮询的旧值。"""
    await _setup(hass)
    cloud.favorites["favorites"][0].update(riceBowl={"medium": 4}, riceBrandId=9)
    await _call(hass, "button", "cook_by_selection", "press")
    assert cloud.cooked[0]["riceBowl"] == {"medium": 4}
    assert cloud.cooked[0]["riceBrandId"] == 9


async def test_cook_actions_fill_gaps_from_the_preset(hass, cloud):
    await _setup(hass)

    async def cook(action, **data):
        await hass.services.async_call(DOMAIN, action, data, blocking=True)
        return cloud.cooked.pop()

    assert await cook(
        "cook_reservation", favorite_no=3, reservation_time="08:30", registration=False
    ) == {**PRESET_3, "reservationTime": "08:30", "registration": False}
    assert await cook("cook_now", favorite_no=1) == PRESET_1
    assert await cook("cook_now", favorite_no=1, volume=0.5) == {**PRESET_1, "volume": 0.5}
    # 换煮法：软硬度是原煮法的设定，不跟过去
    assert await cook("cook_now", favorite_no=1, how_to_cook_id=24, volume=0.25) == {
        **PRESET_1, "howToCookId": 24, "volume": 0.25, "waterVolume": 0,
    }


@pytest.mark.parametrize("data", [
    {"favorite_no": 1, "how_to_cook_id": 24},  # 预设的 1 合超出五分粥的范围
    {"favorite_no": 3, "volume": 1.0},
    {"favorite_no": 3, "water_volume": 1},  # 五分粥不支持软硬度
    {"favorite_no": 1, "water_volume": 4},
])
async def test_cook_actions_refuse_combinations_the_course_does_not_allow(hass, cloud, data):
    await _setup(hass)
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(DOMAIN, "cook_now", data, blocking=True)
    assert "nothing was sent" in str(err.value)
    assert cloud.cooked == []


async def test_unreadable_course_list_does_not_change_the_preset(hass, cloud):
    """煮法列表读不到时不知道可选范围：原样沿用预设，不改成 0 或夹到默认范围。"""
    cloud.errors[COURSES_PATH] = PanasonicApiError("502")
    cloud.favorites["favorites"][0]["volume"] = 3.0
    await _setup(hass)
    await _call(hass, "button", "cook_by_selection", "press")
    assert cloud.cooked == [{**PRESET_1, "volume": 3.0, "reservationTime": "12:00"}]


# ── 7. 预约缺了时刻，不能变成立即开煮 ─────────────────────────────────

@pytest.mark.parametrize("value", ["", "unknown", "25:00", 750])
async def test_cook_reservation_needs_a_valid_time(hass, cloud, value):
    await _setup(hass)
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "cook_reservation", {"favorite_no": 3, "reservation_time": value}, blocking=True
        )
    assert cloud.cooked == []


async def test_cook_reservation_accepts_times_with_seconds(hass, cloud):
    """时间实体的状态是 HH:MM:SS，模板里常直接拿来用；发给云端的必须是 HH:MM。"""
    await _setup(hass)
    await hass.services.async_call(
        DOMAIN, "cook_reservation", {"favorite_no": 3, "reservation_time": "08:30:00"}, blocking=True
    )
    assert cloud.cooked == [{**PRESET_3, "reservationTime": "08:30"}]


@pytest.mark.parametrize("stored", [None, ""])
async def test_start_button_needs_a_time_unless_immediate(hass, cloud, stored):
    cloud.favorites["favorites"][0]["reservationTime"] = stored
    await _setup(hass)
    assert _state(hass, "time", "reservation_time_set").state == "unknown"
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, "button", "cook_by_selection", "press")
    assert "nothing was sent" in str(err.value)
    assert cloud.cooked == []
    await _call(hass, "switch", "immediate_cook", "turn_on")
    await _call(hass, "button", "cook_by_selection", "press")
    assert cloud.cooked.pop() == PRESET_1  # 用户明确选了“立即炊饭”
    await _call(hass, "switch", "immediate_cook", "turn_off")
    await _call(hass, "time", "reservation_time_set", "set_value", time="07:10:00")
    await _call(hass, "button", "cook_by_selection", "press")
    assert cloud.cooked == [{**PRESET_1, "reservationTime": "07:10"}]


# ── 8. 报错文字 ───────────────────────────────────────────────────────

def test_error_messages_are_translated():
    """三种语言的报错条目和占位符必须与 strings.json 一致。"""
    root = Path(__file__).parent.parent / "custom_components" / DOMAIN

    def messages(name):
        data = json.loads((root / name).read_text(encoding="utf-8"))["exceptions"]
        return {
            key: {field for _, field, _, _ in string.Formatter().parse(item["message"]) if field}
            for key, item in data.items()
        }

    expected = messages("strings.json")
    for language in ("en", "ja", "zh-Hans"):
        assert messages(f"translations/{language}.json") == expected
