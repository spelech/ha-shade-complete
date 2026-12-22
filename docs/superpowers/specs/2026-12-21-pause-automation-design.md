# Pause Automation Design Spec

**Date:** 2026-12-21
**Branch:** `feat/pause-automation`

## Overview

Add the ability to pause all automated Shade Complete behavior (sun tracking, scheduled auto-open, and scheduled auto-close) for an indefinite or bounded period of time, per smart shade or shade group. Manual cover commands continue to work normally while paused. When a pause expires or is manually turned off, the shade waits for the next periodic sun-tracking tick or scheduled open/close event rather than moving immediately.

## Architecture

### 1. Pure-Python `PauseEngine` (`custom_components/shade_complete/engine/pause_engine.py`)
- Pure-Python dataclass/class with no Home Assistant dependencies.
- State:
  - `paused: bool = False`
  - `pause_until: datetime | None = None` (UTC-aware)
- Methods:
  - `pause(now: datetime, duration: timedelta | None = None, until: datetime | None = None) -> None`:
    - Raises `ValueError` if both `duration` and `until` are provided.
    - Raises `ValueError` if `duration` is `<= timedelta(0)` or `until <= now`.
    - Sets `paused = True` and computes `pause_until` (or `None` for indefinite pause).
  - `resume() -> None`: Clears `paused = False` and `pause_until = None`.
  - `is_paused(now: datetime) -> bool`: Returns `True` if `paused` and (`pause_until is None` or `now < pause_until`). If `pause_until` has elapsed (`now >= pause_until`), clears `paused` and `pause_until` and returns `False`.
  - `remaining_seconds(now: datetime) -> int | None`: Returns remaining whole seconds (`>= 0`) for timed pauses, or `None` if not paused or indefinite.

### 2. Shared Entry Runtime & `PauseController` (`custom_components/shade_complete/pause.py`)
- `PauseController` wraps `PauseEngine` for a single `ConfigEntry`.
- Manages an `async_call_later` timer when `pause_until` is set, cancelling any previous timer on update/resume/unload.
- Maintains a set of listener callbacks so `ShadePauseSwitch` and `BaseShadeCover` update immediately when pause state changes.
- Stored in `hass.data[DOMAIN][entry.entry_id]` (alongside entry data / runtime references) and cleaned up on `async_unload_entry`.
- When the auto-resume timer fires, `PauseController` clears the pause and notifies listeners without triggering an immediate shade movement.

### 3. Switch Platform (`custom_components/shade_complete/switch.py`)
- Register `Platform.SWITCH` in `PLATFORMS` in `__init__.py`.
- Created for `MODE_SMART_SHADE` and `MODE_GROUP` entries only (skipped for `MODE_TILT_ONLY`, which has no automation).
- `ShadePauseSwitch(SwitchEntity, RestoreEntity)`:
  - Name: `f"{name} Automation Paused"`
  - Unique ID: `f"{entry.entry_id}_pause"`
  - Device Info: Co-located on the exact same device card as the cover (`async_get_device_info_for_target` for `MODE_SMART_SHADE`, or group `DeviceInfo` for `MODE_GROUP`).
  - `is_on`: `controller.is_paused`
  - `async_turn_on`: Calls `controller.async_pause()` (indefinite).
  - `async_turn_off`: Calls `controller.async_resume()`.
  - `extra_state_attributes`: `pause_until` (ISO-8601 string or `None`), `remaining_seconds` (int or `None`).
  - `async_added_to_hass`: Restores `STATE_ON` and `pause_until` from `async_get_last_state()`. If a restored `pause_until` is already in the past, resumes immediately without moving the shade; if in the future, schedules the remaining auto-resume timer.

### 4. Cover Integration (`custom_components/shade_complete/cover.py`)
- `BaseShadeCover` reads its entry's `PauseController` (and registers a listener to call `async_write_ha_state()` when pause state changes).
- **Automation suppression:**
  - In `_async_evaluate_sun_tracking()`: if paused, set `_tracking_active = False` and `_inactive_reason = "Automation paused"` (or `"Automation paused until <local HH:MM>"` when `pause_until` is set) and return without moving the shade.
  - In scheduled auto-open / auto-close evaluation: if paused, skip scheduled open/close execution.
- **Manual pass-through:** `async_open_cover`, `async_close_cover`, `async_set_cover_position`, `async_stop_cover`, and tilt commands continue to pass through to underlying covers normally. Explicit `trigger_auto_close` / `trigger_auto_open` service calls also remain available.
- **Cover attributes:** Expose `paused: bool` (`ATTR_PAUSED`) and `pause_until: str | None` (`ATTR_PAUSE_UNTIL`) in `extra_state_attributes`.

### 5. Services (`__init__.py`, `services.yaml`, `const.py`, `strings.json`, `translations/en.json`)
- `shade_complete.pause`:
  - `entity_id` (required, `cv.entity_ids`): Accepts `cover` or `switch` entity IDs belonging to `shade_complete`.
  - `duration` (optional, `cv.time_period`): Duration to pause.
  - `until` (optional, `cv.datetime`): Datetime to pause until.
  - Raises `ServiceValidationError` / `vol.Invalid` if both `duration` and `until` are provided, or if `duration <= 0` / `until <= now`.
- `shade_complete.resume`:
  - `entity_id` (required, `cv.entity_ids`): Accepts `cover` or `switch` entity IDs belonging to `shade_complete`.
  - Clears active pause and cancels any pending timer.

### 6. Testing
- `tests/test_pause_engine.py`: Pure-Python unit tests for `PauseEngine`.
- `tests/test_switch.py`: Switch setup (`smart_shade`, `group`, `tilt_only`), device cohabitation, `turn_on`/`turn_off`, `RestoreEntity` (indefinite, future `pause_until`, expired `pause_until`).
- `tests/test_cover.py` & `tests/test_init.py`: Automation suppression while paused, manual commands pass-through, no immediate movement on resume, `shade_complete.pause` and `shade_complete.resume` services.
