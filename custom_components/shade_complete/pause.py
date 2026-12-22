"""Home Assistant runtime controller for Shade Complete automation pause."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .engine.pause_engine import PauseEngine

_LOGGER = logging.getLogger(__name__)

_PAUSE_CONTROLLERS_KEY = "pause_controllers"
_ENTITY_ENTRY_MAP_KEY = "entity_entry_map"


class PauseController:
    """Coordinates PauseEngine state, auto-resume timer, and entity listeners."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Initialize the pause controller for a config entry."""
        self.hass = hass
        self.entry_id = entry_id
        self._engine = PauseEngine()
        self._timer_unsub: CALLBACK_TYPE | None = None
        self._listeners: set[Callable[[], None]] = set()
        self._restored: bool = False

    @property
    def is_paused(self) -> bool:
        """Return True if automation is currently paused."""
        return self._engine.is_paused(dt_util.utcnow())

    @property
    def pause_until(self) -> datetime | None:
        """Return the UTC datetime when pause expires, or None."""
        if not self.is_paused:
            return None
        return self._engine.pause_until

    @property
    def remaining_seconds(self) -> int | None:
        """Return remaining seconds for a timed pause, or None."""
        return self._engine.remaining_seconds(dt_util.utcnow())

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Register a callback invoked when pause state changes."""
        self._listeners.add(listener)

        def _unsub() -> None:
            self._listeners.discard(listener)

        return _unsub

    @callback
    def _notify_listeners(self) -> None:
        """Notify all registered listeners of a state change."""
        for listener in list(self._listeners):
            listener()

    def _cancel_timer(self) -> None:
        """Cancel any pending auto-resume timer."""
        if self._timer_unsub is not None:
            self._timer_unsub()
            self._timer_unsub = None

    @callback
    def _on_timer_expired(self, _now: datetime) -> None:
        """Handle auto-resume timer expiration without moving the shade immediately."""
        self._timer_unsub = None
        self._engine.resume()
        _LOGGER.info("Automation pause expired for entry %s", self.entry_id)
        self._notify_listeners()

    async def async_pause(
        self,
        duration: timedelta | None = None,
        until: datetime | None = None,
    ) -> None:
        """Pause automation indefinitely, for a duration, or until a datetime."""
        self._cancel_timer()
        now = dt_util.utcnow()
        self._engine.pause(now, duration=duration, until=until)

        if self._engine.pause_until is not None:
            delay = max(0.0, (self._engine.pause_until - now).total_seconds())
            self._timer_unsub = async_call_later(self.hass, delay, self._on_timer_expired)

        self._restored = True
        self._notify_listeners()

    async def async_resume(self) -> None:
        """Resume automation immediately (waits for next tracking/schedule event)."""
        self._cancel_timer()
        self._engine.resume()
        self._restored = True
        self._notify_listeners()

    async def async_restore(self, paused: bool, pause_until_iso: str | None) -> None:
        """Restore pause state from RestoreEntity on startup."""
        if self._restored:
            return
        self._restored = True

        if not paused:
            return

        if pause_until_iso:
            parsed = dt_util.parse_datetime(pause_until_iso)
            if parsed is None:
                _LOGGER.warning(
                    "Invalid restored pause_until '%s' for entry %s; leaving unpaused",
                    pause_until_iso,
                    self.entry_id,
                )
                return
            now = dt_util.utcnow()
            parsed_utc = dt_util.as_utc(parsed)
            if parsed_utc <= now:
                _LOGGER.debug(
                    "Restored pause_until %s already expired for entry %s",
                    pause_until_iso,
                    self.entry_id,
                )
                return
            await self.async_pause(until=parsed_utc)
            return

        await self.async_pause()

    def unload(self) -> None:
        """Clean up timer and listeners on entry unload."""
        self._cancel_timer()
        self._listeners.clear()


def get_or_create_pause_controller(hass: HomeAssistant, entry_id: str) -> PauseController:
    """Return the PauseController for a config entry, creating it if needed."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    controllers: dict[str, PauseController] = domain_data.setdefault(_PAUSE_CONTROLLERS_KEY, {})
    if entry_id not in controllers:
        controllers[entry_id] = PauseController(hass, entry_id)
    return controllers[entry_id]


def get_pause_controller(hass: HomeAssistant, entry_id: str) -> PauseController | None:
    """Return the PauseController for a config entry if registered."""
    controllers: dict[str, PauseController] | None = hass.data.get(DOMAIN, {}).get(
        _PAUSE_CONTROLLERS_KEY
    )
    if not controllers:
        return None
    return controllers.get(entry_id)


def remove_pause_controller(hass: HomeAssistant, entry_id: str) -> None:
    """Unload and remove the PauseController and entity mappings for an entry."""
    domain_data = hass.data.get(DOMAIN, {})
    controllers: dict[str, PauseController] | None = domain_data.get(_PAUSE_CONTROLLERS_KEY)
    if controllers and entry_id in controllers:
        controllers.pop(entry_id).unload()

    entity_map: dict[str, str] | None = domain_data.get(_ENTITY_ENTRY_MAP_KEY)
    if entity_map:
        for ent_id in [k for k, v in entity_map.items() if v == entry_id]:
            entity_map.pop(ent_id, None)


def register_entity_entry(hass: HomeAssistant, entity_id: str | None, entry_id: str) -> None:
    """Record entity_id -> config_entry_id mapping for service resolution."""
    if not entity_id:
        return
    domain_data = hass.data.setdefault(DOMAIN, {})
    entity_map: dict[str, str] = domain_data.setdefault(_ENTITY_ENTRY_MAP_KEY, {})
    entity_map[entity_id] = entry_id


def resolve_pause_controller_for_entity(
    hass: HomeAssistant, entity_id: str
) -> PauseController | None:
    """Resolve the PauseController for a Shade Complete cover or switch entity_id."""
    domain_data = hass.data.get(DOMAIN, {})
    entity_map: dict[str, str] = domain_data.get(_ENTITY_ENTRY_MAP_KEY, {})
    entry_id = entity_map.get(entity_id)

    if entry_id is None:
        ent_reg = er.async_get(hass)
        if ent_reg is not None:
            reg_entry = ent_reg.async_get(entity_id)
            if reg_entry is not None:
                entry_id = reg_entry.config_entry_id

    if entry_id is None:
        return None
    return get_pause_controller(hass, entry_id)
