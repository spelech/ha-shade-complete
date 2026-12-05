"""Automated scheduled opening and closing calculation engine."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from ..const import (
    CONF_AUTO_CLOSE_TIME,
    CONF_AUTO_OPEN_POSITION,
    CONF_AUTO_OPEN_TIME,
    CONF_ENABLE_AUTO_CLOSE,
    CONF_ENABLE_AUTO_OPEN,
    CONF_ENABLE_SUN_TRACKING,
    CONF_TRACKING_END_TIME,
    CONF_TRACKING_START_TIME,
    WEEKDAYS,
)


@dataclass(frozen=True)
class DaySchedule:
    """Resolved schedule settings for a specific day of the week."""

    day: str
    close_enabled: bool
    close_time: time
    open_enabled: bool
    open_time: time
    open_position: int
    tracking_enabled: bool
    tracking_start_time: time
    tracking_end_time: time


class ScheduleClosingEngine:
    """Evaluates scheduled and solar (sunrise/sunset) automation triggers for opening & closing."""

    def __init__(
        self,
        *,
        enabled: bool = False,
        close_enabled: bool | None = None,
        mode: str = "time",
        close_mode: str | None = None,
        target_time: time | str = "21:30:00",
        close_time: time | str | None = None,
        sunset_offset_minutes: int = 15,
        auto_close_days: Iterable[str] | None = None,
        open_enabled: bool = False,
        open_mode: str = "time",
        open_target_time: time | str = "07:30:00",
        open_time: time | str | None = None,
        sunrise_offset_minutes: int = 0,
        open_position: int = 100,
        auto_open_days: Iterable[str] | None = None,
        tracking_enabled: bool = True,
        tracking_days: Iterable[str] | None = None,
        tracking_start_time: time | str = "08:00:00",
        tracking_end_time: time | str = "21:00:00",
        weekly_schedule: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        """Initialize the scheduling engine."""
        self.enabled = enabled if close_enabled is None else close_enabled
        self.mode = mode if close_mode is None else close_mode
        c_time = target_time if close_time is None else close_time
        self.target_time = self._parse_time(c_time, time(21, 30, 0))
        self.sunset_offset_minutes = sunset_offset_minutes
        self.auto_close_days = self._normalize_days(auto_close_days)

        self.open_enabled = open_enabled
        self.open_mode = open_mode
        o_time = open_target_time if open_time is None else open_time
        self.open_target_time = self._parse_time(o_time, time(7, 30, 0))
        self.sunrise_offset_minutes = sunrise_offset_minutes
        self.open_position = max(0, min(100, int(open_position)))
        self.auto_open_days = self._normalize_days(auto_open_days)

        self.tracking_enabled = tracking_enabled
        self.tracking_days = self._normalize_days(tracking_days)
        self.tracking_start_time = self._parse_time(tracking_start_time, time(8, 0, 0))
        self.tracking_end_time = self._parse_time(tracking_end_time, time(21, 0, 0))

        self.weekly_schedule: dict[str, dict[str, Any]] = {}
        if isinstance(weekly_schedule, dict):
            for day_key, day_cfg in weekly_schedule.items():
                norm_day = str(day_key).strip().lower()
                if norm_day in WEEKDAYS and isinstance(day_cfg, dict):
                    self.weekly_schedule[norm_day] = dict(day_cfg)

        self.last_closed_date: date | None = None
        self.last_opened_date: date | None = None

    @staticmethod
    def _normalize_days(days: Iterable[str] | None) -> set[str]:
        """Normalize an iterable of weekday keys, defaulting to all 7 days when None."""
        if days is None:
            return set(WEEKDAYS)
        return {str(d).strip().lower() for d in days if str(d).strip().lower() in WEEKDAYS}

    @staticmethod
    def _parse_time(val: time | str, default: time) -> time:
        """Parse time object or string HH:MM:SS."""
        if isinstance(val, time):
            return val
        if isinstance(val, str):
            try:
                parts = [int(p) for p in val.strip().split(":")]
                if len(parts) == 2:
                    return time(parts[0], parts[1])
                if len(parts) >= 3:
                    return time(parts[0], parts[1], parts[2])
            except (ValueError, TypeError):
                return default
        return default

    def resolve_day_schedule(self, current_dt: datetime) -> DaySchedule:
        """Resolve effective open, close, and sun tracking settings for current_dt's weekday."""
        day = WEEKDAYS[current_dt.weekday()]
        close_enabled = bool(self.enabled) and (day in self.auto_close_days)
        close_time = self.target_time
        open_enabled = bool(self.open_enabled) and (day in self.auto_open_days)
        open_time = self.open_target_time
        open_position = self.open_position
        tracking_enabled = bool(self.tracking_enabled) and (day in self.tracking_days)
        tracking_start_time = self.tracking_start_time
        tracking_end_time = self.tracking_end_time

        override = self.weekly_schedule.get(day)
        if override:
            if CONF_ENABLE_AUTO_CLOSE in override:
                close_enabled = bool(override[CONF_ENABLE_AUTO_CLOSE])
            if CONF_AUTO_CLOSE_TIME in override:
                close_time = self._parse_time(override[CONF_AUTO_CLOSE_TIME], close_time)
            if CONF_ENABLE_AUTO_OPEN in override:
                open_enabled = bool(override[CONF_ENABLE_AUTO_OPEN])
            if CONF_AUTO_OPEN_TIME in override:
                open_time = self._parse_time(override[CONF_AUTO_OPEN_TIME], open_time)
            if CONF_AUTO_OPEN_POSITION in override:
                open_position = max(0, min(100, int(override[CONF_AUTO_OPEN_POSITION])))
            if CONF_ENABLE_SUN_TRACKING in override:
                tracking_enabled = bool(self.tracking_enabled) and bool(
                    override[CONF_ENABLE_SUN_TRACKING]
                )
            if CONF_TRACKING_START_TIME in override:
                tracking_start_time = self._parse_time(
                    override[CONF_TRACKING_START_TIME], tracking_start_time
                )
            if CONF_TRACKING_END_TIME in override:
                tracking_end_time = self._parse_time(
                    override[CONF_TRACKING_END_TIME], tracking_end_time
                )

        return DaySchedule(
            day=day,
            close_enabled=close_enabled,
            close_time=close_time,
            open_enabled=open_enabled,
            open_time=open_time,
            open_position=open_position,
            tracking_enabled=tracking_enabled,
            tracking_start_time=tracking_start_time,
            tracking_end_time=tracking_end_time,
        )

    def get_open_position(self, current_dt: datetime) -> int:
        """Return the resolved auto-open target position for current_dt's weekday."""
        return self.resolve_day_schedule(current_dt).open_position

    def get_tracking_schedule(self, current_dt: datetime) -> tuple[bool, time, time]:
        """Return (enabled, start_time, end_time) for sun tracking on current_dt's weekday."""
        day_sched = self.resolve_day_schedule(current_dt)
        return (
            day_sched.tracking_enabled,
            day_sched.tracking_start_time,
            day_sched.tracking_end_time,
        )

    def should_trigger_close(
        self,
        *,
        current_dt: datetime,
        is_closed: bool,
        sunset_dt: datetime | None = None,
    ) -> bool:
        """Evaluate if auto-close condition has met for the current day."""
        day_sched = self.resolve_day_schedule(current_dt)
        if not day_sched.close_enabled or is_closed:
            return False

        today = current_dt.date()
        if self.last_closed_date == today:
            return False

        if self.mode == "sunset" and sunset_dt is not None:
            trigger_dt = sunset_dt + timedelta(minutes=self.sunset_offset_minutes)
            if current_dt >= trigger_dt:
                self.last_closed_date = today
                return True
            return False

        # Time-based mode
        current_time = current_dt.time()
        if current_time >= day_sched.close_time:
            self.last_closed_date = today
            return True

        return False

    def should_trigger_open(
        self,
        *,
        current_dt: datetime,
        current_position: int | None,
        sunrise_dt: datetime | None = None,
    ) -> bool:
        """Evaluate if auto-open condition has met for the current day."""
        day_sched = self.resolve_day_schedule(current_dt)
        if not day_sched.open_enabled:
            return False

        # If shade is already at or above target open position, don't trigger
        if current_position is not None and current_position >= day_sched.open_position:
            return False

        today = current_dt.date()
        if self.last_opened_date == today:
            return False

        if self.open_mode == "sunrise" and sunrise_dt is not None:
            trigger_dt = sunrise_dt + timedelta(minutes=self.sunrise_offset_minutes)
            if current_dt >= trigger_dt:
                self.last_opened_date = today
                return True
            return False

        # Time-based mode
        current_time = current_dt.time()
        if current_time >= day_sched.open_time:
            self.last_opened_date = today
            return True

        return False

    def reset_daily_trigger(self) -> None:
        """Clear trigger locks for testing or manual override reset."""
        self.last_closed_date = None
        self.last_opened_date = None
