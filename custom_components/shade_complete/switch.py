"""Switch platform for Shade Complete automation pause control."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME, STATE_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    ATTR_PAUSE_UNTIL,
    ATTR_REMAINING_SECONDS,
    CONF_MODE,
    CONF_TARGET_COVER,
    DOMAIN,
    MODE_GROUP,
    MODE_SMART_SHADE,
    MODE_TILT_ONLY,
)
from .device import async_get_device_info_for_target
from .pause import PauseController, get_or_create_pause_controller, register_entity_entry

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Shade Complete pause switch entity from a config entry."""
    data = {**config_entry.data, **config_entry.options}
    mode = data.get(CONF_MODE, MODE_SMART_SHADE)

    if mode == MODE_TILT_ONLY:
        return

    name = data.get(CONF_NAME, config_entry.title)
    target_cover = data.get(CONF_TARGET_COVER) if mode == MODE_SMART_SHADE else None
    controller = get_or_create_pause_controller(hass, config_entry.entry_id)

    async_add_entities(
        [
            ShadePauseSwitch(
                hass=hass,
                config_entry=config_entry,
                controller=controller,
                name=name,
                mode=mode,
                target_cover=target_cover,
            )
        ]
    )


class ShadePauseSwitch(SwitchEntity, RestoreEntity):
    """Switch to pause all Shade Complete automation for a shade or group."""

    _attr_has_entity_name = False

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        controller: PauseController,
        name: str,
        mode: str,
        target_cover: str | None = None,
    ) -> None:
        """Initialize the automation pause switch."""
        self.hass = hass
        self._config_entry = config_entry
        self._controller = controller
        self._base_name = name
        self._mode = mode
        self._target_cover = target_cover
        self._attr_name = f"{name} Automation Paused"
        self._attr_unique_id = f"{config_entry.entry_id}_pause"
        self._unsub_listener: Any = None

    @property
    def icon(self) -> str:
        """Return an icon reflecting current pause state."""
        return "mdi:pause-circle-outline" if self.is_on else "mdi:play-circle-outline"

    @property
    def is_on(self) -> bool:
        """Return True if automation is currently paused."""
        return self._controller.is_paused

    @property
    def device_info(self) -> DeviceInfo:
        """Co-locate on the physical device card or group device card."""
        if self._mode == MODE_GROUP:
            return DeviceInfo(
                identifiers={(DOMAIN, f"{self._config_entry.entry_id}_group")},
                name=self._base_name,
                manufacturer="Shade Complete",
                model="Smart Shade Group",
            )
        return async_get_device_info_for_target(
            self.hass,
            self._target_cover or "",
            self._base_name,
            self._config_entry.entry_id,
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return timed pause metadata."""
        until = self._controller.pause_until
        return {
            ATTR_PAUSE_UNTIL: until.isoformat() if until is not None else None,
            ATTR_REMAINING_SECONDS: self._controller.remaining_seconds,
        }

    async def async_added_to_hass(self) -> None:
        """Restore previous pause state and subscribe to controller updates."""
        await super().async_added_to_hass()
        register_entity_entry(self.hass, self.entity_id, self._config_entry.entry_id)

        last_state = await self.async_get_last_state()
        if last_state is not None:
            was_paused = last_state.state == STATE_ON
            pause_until_iso = last_state.attributes.get(ATTR_PAUSE_UNTIL)
            await self._controller.async_restore(was_paused, pause_until_iso)

        self._unsub_listener = self._controller.add_listener(self._handle_controller_update)

    async def async_will_remove_from_hass(self) -> None:
        """Unsubscribe from controller updates on removal."""
        if self._unsub_listener is not None:
            self._unsub_listener()
            self._unsub_listener = None
        await super().async_will_remove_from_hass()

    @callback
    def _handle_controller_update(self) -> None:
        """Push updated pause state to Home Assistant."""
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Pause automation indefinitely."""
        await self._controller.async_pause()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Resume automation."""
        await self._controller.async_resume()
