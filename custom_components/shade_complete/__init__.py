"""The Shade Complete integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import (
    CONF_MODE,
    DOMAIN,
    MODE_SMART_SHADE,
    MODE_TILT_ONLY,
    SERVICE_CALIBRATE_BATTERY,
    SERVICE_PAUSE,
    SERVICE_RESET_OVERRIDE,
    SERVICE_RESUME,
    SERVICE_TRIGGER_AUTO_CLOSE,
    SERVICE_TRIGGER_AUTO_OPEN,
)
from .pause import (
    get_or_create_pause_controller,
    remove_pause_controller,
    resolve_pause_controller_for_entity,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.COVER, Platform.SENSOR, Platform.SWITCH]

CALIBRATE_BATTERY_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_id,
        vol.Optional("min_val"): vol.Coerce(float),
        vol.Optional("max_val"): vol.Coerce(float),
    }
)

RESET_OVERRIDE_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_ids,
    }
)

TRIGGER_AUTO_CLOSE_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_ids,
    }
)

TRIGGER_AUTO_OPEN_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_ids,
    }
)

PAUSE_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_ids,
        vol.Optional("duration"): cv.time_period,
        vol.Optional("until"): cv.datetime,
    }
)

RESUME_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_ids,
    }
)


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Set up the Shade Complete integration and register domain services."""
    hass.data.setdefault(DOMAIN, {})

    async def handle_calibrate_battery(call: ServiceCall) -> None:
        """Handle calibrate_battery service call."""
        entity_id = call.data["entity_id"]
        min_val = call.data.get("min_val")
        max_val = call.data.get("max_val")
        _LOGGER.info(
            "Service calibrate_battery called for %s (min: %s, max: %s)",
            entity_id,
            min_val,
            max_val,
        )
        # Dispatch event for entity to consume
        hass.bus.async_fire(
            f"{DOMAIN}_service_calibrate_battery",
            {"entity_id": entity_id, "min_val": min_val, "max_val": max_val},
        )

    async def handle_reset_override(call: ServiceCall) -> None:
        """Handle reset_manual_override service call."""
        raw_ids = call.data["entity_id"]
        entity_ids = [raw_ids] if isinstance(raw_ids, str) else list(raw_ids)
        for ent_id in entity_ids:
            _LOGGER.info("Service reset_manual_override called for %s", ent_id)
            hass.bus.async_fire(
                f"{DOMAIN}_service_reset_override",
                {"entity_id": ent_id},
            )

    async def handle_trigger_auto_close(call: ServiceCall) -> None:
        """Handle trigger_auto_close service call."""
        raw_ids = call.data["entity_id"]
        entity_ids = [raw_ids] if isinstance(raw_ids, str) else list(raw_ids)
        for ent_id in entity_ids:
            _LOGGER.info("Service trigger_auto_close called for %s", ent_id)
            hass.bus.async_fire(
                f"{DOMAIN}_service_trigger_auto_close",
                {"entity_id": ent_id},
            )

    async def handle_trigger_auto_open(call: ServiceCall) -> None:
        """Handle trigger_auto_open service call."""
        raw_ids = call.data["entity_id"]
        entity_ids = [raw_ids] if isinstance(raw_ids, str) else list(raw_ids)
        for ent_id in entity_ids:
            _LOGGER.info("Service trigger_auto_open called for %s", ent_id)
            hass.bus.async_fire(
                f"{DOMAIN}_service_trigger_auto_open",
                {"entity_id": ent_id},
            )

    async def handle_pause(call: ServiceCall) -> None:
        """Handle pause service call."""
        raw_ids = call.data["entity_id"]
        entity_ids = [raw_ids] if isinstance(raw_ids, str) else list(raw_ids)
        duration = call.data.get("duration")
        until = call.data.get("until")

        if duration is not None and until is not None:
            raise ServiceValidationError("Specify either duration or until, not both")

        if until is not None:
            if until.tzinfo is None:
                until = until.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
            until = dt_util.as_utc(until)

        seen_entries: set[str] = set()
        for ent_id in entity_ids:
            controller = resolve_pause_controller_for_entity(hass, ent_id)
            if controller is None:
                _LOGGER.warning("No Shade Complete pause controller found for %s", ent_id)
                continue
            if controller.entry_id in seen_entries:
                continue
            seen_entries.add(controller.entry_id)
            try:
                await controller.async_pause(duration=duration, until=until)
            except ValueError as err:
                raise ServiceValidationError(str(err)) from err

    async def handle_resume(call: ServiceCall) -> None:
        """Handle resume service call."""
        raw_ids = call.data["entity_id"]
        entity_ids = [raw_ids] if isinstance(raw_ids, str) else list(raw_ids)
        seen_entries: set[str] = set()
        for ent_id in entity_ids:
            controller = resolve_pause_controller_for_entity(hass, ent_id)
            if controller is None:
                _LOGGER.warning("No Shade Complete pause controller found for %s", ent_id)
                continue
            if controller.entry_id in seen_entries:
                continue
            seen_entries.add(controller.entry_id)
            await controller.async_resume()

    hass.services.async_register(
        DOMAIN,
        SERVICE_CALIBRATE_BATTERY,
        handle_calibrate_battery,
        schema=CALIBRATE_BATTERY_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESET_OVERRIDE,
        handle_reset_override,
        schema=RESET_OVERRIDE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_TRIGGER_AUTO_CLOSE,
        handle_trigger_auto_close,
        schema=TRIGGER_AUTO_CLOSE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_TRIGGER_AUTO_OPEN,
        handle_trigger_auto_open,
        schema=TRIGGER_AUTO_OPEN_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_PAUSE,
        handle_pause,
        schema=PAUSE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESUME,
        handle_resume,
        schema=RESUME_SCHEMA,
    )

    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Shade Complete from a config entry."""
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = entry.data
    merged = {**entry.data, **entry.options}
    if merged.get(CONF_MODE, MODE_SMART_SHADE) != MODE_TILT_ONLY:
        get_or_create_pause_controller(hass, entry.entry_id)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Shade Complete config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        remove_pause_controller(hass, entry.entry_id)
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry upon options update."""
    await hass.config_entries.async_reload(entry.entry_id)
