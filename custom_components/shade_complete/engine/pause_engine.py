"""Pure-Python automation pause engine for Shade Complete."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


def _ensure_utc(dt: datetime) -> datetime:
    """Return a timezone-aware UTC datetime."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@dataclass
class PauseEngine:
    """Manages indefinite and timed automation pause state."""

    paused: bool = False
    pause_until: datetime | None = None

    def pause(
        self,
        now: datetime,
        duration: timedelta | None = None,
        until: datetime | None = None,
    ) -> None:
        """Activate pause indefinitely, for a duration, or until a specific time."""
        if duration is not None and until is not None:
            raise ValueError("Cannot specify both duration and until")

        now_utc = _ensure_utc(now)

        if duration is not None:
            if duration <= timedelta(0):
                raise ValueError("Pause duration must be positive")
            self.pause_until = now_utc + duration
        elif until is not None:
            until_utc = _ensure_utc(until)
            if until_utc <= now_utc:
                raise ValueError("Pause until time must be in the future")
            self.pause_until = until_utc
        else:
            self.pause_until = None

        self.paused = True

    def resume(self) -> None:
        """Clear any active pause."""
        self.paused = False
        self.pause_until = None

    def is_paused(self, now: datetime) -> bool:
        """Return whether automation is currently paused, expiring if past pause_until."""
        if not self.paused:
            return False

        if self.pause_until is not None and _ensure_utc(now) >= self.pause_until:
            self.resume()
            return False

        return True

    def remaining_seconds(self, now: datetime) -> int | None:
        """Return remaining seconds for a timed pause, or None if not paused / indefinite."""
        if not self.is_paused(now) or self.pause_until is None:
            return None

        delta = self.pause_until - _ensure_utc(now)
        return max(0, int(delta.total_seconds()))
