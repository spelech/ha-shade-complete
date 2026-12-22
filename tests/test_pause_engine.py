"""Pure-Python unit tests for PauseEngine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from custom_components.shade_complete.engine.pause_engine import PauseEngine


def test_initial_state() -> None:
    """Engine starts unpaused with no expiration."""
    engine = PauseEngine()
    now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
    assert engine.is_paused(now) is False
    assert engine.pause_until is None
    assert engine.remaining_seconds(now) is None


def test_indefinite_pause_and_resume() -> None:
    """Indefinite pause stays active until resume() is called."""
    engine = PauseEngine()
    t0 = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
    engine.pause(t0)

    assert engine.is_paused(t0) is True
    assert engine.pause_until is None
    assert engine.remaining_seconds(t0) is None
    assert engine.is_paused(t0 + timedelta(days=30)) is True

    engine.resume()
    assert engine.is_paused(t0 + timedelta(days=30)) is False
    assert engine.pause_until is None


def test_duration_pause_and_expiry() -> None:
    """Duration pause computes pause_until and auto-expires at boundary."""
    engine = PauseEngine()
    t0 = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
    engine.pause(t0, duration=timedelta(hours=2))

    assert engine.is_paused(t0) is True
    assert engine.pause_until == t0 + timedelta(hours=2)
    assert engine.remaining_seconds(t0 + timedelta(minutes=30)) == 5400

    # Exactly at pause_until -> expired
    assert engine.is_paused(t0 + timedelta(hours=2)) is False
    assert engine.paused is False
    assert engine.pause_until is None
    assert engine.remaining_seconds(t0 + timedelta(hours=2)) is None


def test_until_pause_with_timezone_normalization() -> None:
    """Pause until normalizes non-UTC datetimes to UTC."""
    engine = PauseEngine()
    tz_minus_6 = timezone(timedelta(hours=-6))
    t0 = datetime(2026, 12, 21, 8, 0, tzinfo=tz_minus_6)  # 14:00 UTC
    until = datetime(2026, 12, 21, 10, 30, tzinfo=tz_minus_6)  # 16:30 UTC

    engine.pause(t0, until=until)
    assert engine.pause_until == datetime(2026, 12, 21, 16, 30, tzinfo=UTC)
    assert engine.is_paused(datetime(2026, 12, 21, 16, 29, tzinfo=UTC)) is True
    assert engine.is_paused(datetime(2026, 12, 21, 16, 30, tzinfo=UTC)) is False


def test_invalid_pause_arguments() -> None:
    """Reject conflicting, zero/negative duration, or past until values."""
    engine = PauseEngine()
    t0 = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)

    with pytest.raises(ValueError, match="both"):
        engine.pause(t0, duration=timedelta(minutes=10), until=t0 + timedelta(minutes=10))

    with pytest.raises(ValueError, match="positive"):
        engine.pause(t0, duration=timedelta(0))

    with pytest.raises(ValueError, match="positive"):
        engine.pause(t0, duration=timedelta(minutes=-5))

    with pytest.raises(ValueError, match="future"):
        engine.pause(t0, until=t0)

    with pytest.raises(ValueError, match="future"):
        engine.pause(t0, until=t0 - timedelta(minutes=1))
