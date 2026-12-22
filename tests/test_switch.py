"""Tests for the Shade Complete automation pause switch platform."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME, STATE_OFF, STATE_ON
from homeassistant.helpers.device_registry import DeviceInfo

from custom_components.shade_complete.const import (
    ATTR_PAUSE_UNTIL,
    ATTR_REMAINING_SECONDS,
    CONF_MODE,
    CONF_TARGET_COVER,
    DOMAIN,
    MODE_GROUP,
    MODE_SMART_SHADE,
    MODE_TILT_ONLY,
)
from custom_components.shade_complete.pause import get_or_create_pause_controller
from custom_components.shade_complete.switch import ShadePauseSwitch, async_setup_entry


def _make_entry(entry_id: str, mode: str, name: str = "Living Room") -> ConfigEntry:
    entry = MagicMock(spec=ConfigEntry)
    entry.entry_id = entry_id
    entry.title = name
    entry.data = {
        CONF_MODE: mode,
        CONF_NAME: name,
        CONF_TARGET_COVER: "cover.living_room_motor",
    }
    entry.options = {}
    return entry


async def test_switch_setup_modes(mock_hass) -> None:
    """Switch is created for smart_shade and group, skipped for tilt_only."""
    add_entities = MagicMock()
    await async_setup_entry(mock_hass, _make_entry("e1", MODE_SMART_SHADE), add_entities)
    assert add_entities.call_count == 1
    assert isinstance(add_entities.call_args[0][0][0], ShadePauseSwitch)

    add_entities_group = MagicMock()
    await async_setup_entry(
        mock_hass, _make_entry("e2", MODE_GROUP, "Upstairs"), add_entities_group
    )
    assert add_entities_group.call_count == 1
    assert isinstance(add_entities_group.call_args[0][0][0], ShadePauseSwitch)

    add_entities_tilt = MagicMock()
    await async_setup_entry(mock_hass, _make_entry("e3", MODE_TILT_ONLY), add_entities_tilt)
    assert add_entities_tilt.call_count == 0


async def test_switch_device_info_cohabitation(mock_hass) -> None:
    """Switch co-locates on physical device for smart_shade and group card for group."""
    ctrl_smart = get_or_create_pause_controller(mock_hass, "e_smart")
    sw_smart = ShadePauseSwitch(
        mock_hass,
        _make_entry("e_smart", MODE_SMART_SHADE, "Office"),
        ctrl_smart,
        "Office",
        MODE_SMART_SHADE,
        "cover.office_motor",
    )
    with patch(
        "custom_components.shade_complete.switch.async_get_device_info_for_target",
        return_value=DeviceInfo(identifiers={("zwave", "node_1")}),
    ) as mock_dev:
        info = sw_smart.device_info
        assert info["identifiers"] == {("zwave", "node_1")}
        mock_dev.assert_called_once_with(mock_hass, "cover.office_motor", "Office", "e_smart")

    ctrl_group = get_or_create_pause_controller(mock_hass, "e_group")
    sw_group = ShadePauseSwitch(
        mock_hass,
        _make_entry("e_group", MODE_GROUP, "All Shades"),
        ctrl_group,
        "All Shades",
        MODE_GROUP,
    )
    group_info = sw_group.device_info
    assert group_info["identifiers"] == {(DOMAIN, "e_group_group")}


async def test_switch_turn_on_off_and_timed_attributes(mock_hass) -> None:
    """Turning switch on/off updates PauseController and exposes timed attributes."""
    ctrl = get_or_create_pause_controller(mock_hass, "e_ctrl")
    sw = ShadePauseSwitch(
        mock_hass,
        _make_entry("e_ctrl", MODE_SMART_SHADE, "Office"),
        ctrl,
        "Office",
        MODE_SMART_SHADE,
        "cover.office_motor",
    )
    sw.entity_id = "switch.office_automation_paused"
    sw.async_write_ha_state = MagicMock()
    sw.async_get_last_state = AsyncMock(return_value=None)

    await sw.async_added_to_hass()
    assert sw.is_on is False
    assert sw.icon == "mdi:play-circle-outline"

    await sw.async_turn_on()
    assert sw.is_on is True
    assert sw.icon == "mdi:pause-circle-outline"
    assert sw.extra_state_attributes == {
        ATTR_PAUSE_UNTIL: None,
        ATTR_REMAINING_SECONDS: None,
    }

    now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
    with (
        patch("custom_components.shade_complete.pause.dt_util.utcnow", return_value=now),
        patch("custom_components.shade_complete.pause.async_call_later") as mock_timer,
    ):
        await ctrl.async_pause(duration=timedelta(minutes=30))
        mock_timer.assert_called_once()
        attrs = sw.extra_state_attributes
        assert attrs[ATTR_PAUSE_UNTIL] == (now + timedelta(minutes=30)).isoformat()
        assert attrs[ATTR_REMAINING_SECONDS] == 1800

    await sw.async_turn_off()
    assert sw.is_on is False

    await sw.async_will_remove_from_hass()


async def test_switch_restore_indefinite_future_and_expired(mock_hass) -> None:
    """RestoreEntity restores indefinite and future pauses, and skips expired ones."""
    now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)

    # 1. Indefinite pause restored
    ctrl1 = get_or_create_pause_controller(mock_hass, "e_r1")
    sw1 = ShadePauseSwitch(
        mock_hass, _make_entry("e_r1", MODE_SMART_SHADE), ctrl1, "S1", MODE_SMART_SHADE
    )
    sw1.async_write_ha_state = MagicMock()
    sw1.async_get_last_state = AsyncMock(
        return_value=MagicMock(state=STATE_ON, attributes={ATTR_PAUSE_UNTIL: None})
    )
    await sw1.async_added_to_hass()
    assert sw1.is_on is True

    # 2. Future pause_until restored with remaining timer
    ctrl2 = get_or_create_pause_controller(mock_hass, "e_r2")
    sw2 = ShadePauseSwitch(
        mock_hass, _make_entry("e_r2", MODE_SMART_SHADE), ctrl2, "S2", MODE_SMART_SHADE
    )
    sw2.async_write_ha_state = MagicMock()
    future_iso = (now + timedelta(hours=1)).isoformat()
    sw2.async_get_last_state = AsyncMock(
        return_value=MagicMock(state=STATE_ON, attributes={ATTR_PAUSE_UNTIL: future_iso})
    )
    with (
        patch("custom_components.shade_complete.pause.dt_util.utcnow", return_value=now),
        patch("custom_components.shade_complete.pause.async_call_later") as mock_timer,
    ):
        await sw2.async_added_to_hass()
        assert sw2.is_on is True
        mock_timer.assert_called_once()

    # 3. Expired pause_until does not re-pause
    ctrl3 = get_or_create_pause_controller(mock_hass, "e_r3")
    sw3 = ShadePauseSwitch(
        mock_hass, _make_entry("e_r3", MODE_SMART_SHADE), ctrl3, "S3", MODE_SMART_SHADE
    )
    sw3.async_write_ha_state = MagicMock()
    past_iso = (now - timedelta(minutes=10)).isoformat()
    sw3.async_get_last_state = AsyncMock(
        return_value=MagicMock(state=STATE_ON, attributes={ATTR_PAUSE_UNTIL: past_iso})
    )
    with patch("custom_components.shade_complete.pause.dt_util.utcnow", return_value=now):
        await sw3.async_added_to_hass()
        assert sw3.is_on is False

    # 4. Off state stays off
    ctrl4 = get_or_create_pause_controller(mock_hass, "e_r4")
    sw4 = ShadePauseSwitch(
        mock_hass, _make_entry("e_r4", MODE_SMART_SHADE), ctrl4, "S4", MODE_SMART_SHADE
    )
    sw4.async_write_ha_state = MagicMock()
    sw4.async_get_last_state = AsyncMock(return_value=MagicMock(state=STATE_OFF, attributes={}))
    await sw4.async_added_to_hass()
    assert sw4.is_on is False
