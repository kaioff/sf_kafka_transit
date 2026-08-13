"""
Pytest suite for the transit delay pipeline.

Covers the pieces that had real bugs or edge cases discovered during
development: parser handling of missing MonitoredCall, delay calculation,
alert threshold boundaries, and the AI explanation verification logic.

Run from the project root with: pytest evaluation/test_pipeline.py -v
"""
import sys
from pathlib import Path
from datetime import datetime, timezone

import pytest

# Make src/ importable when running pytest from evaluation/ or project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from models import VehicleEvent, OnwardCall
from parser import parse_vehicle_activity
from consumer import is_alertable, MIN_ALERT_DELAY_SECONDS, MAX_ALERT_DELAY_SECONDS
from explainer import _verify_no_unsupported_claims


# ---------- Fixtures ----------

def make_activity(
    has_monitored_call: bool = True,
    has_onward_calls: bool = True,
    aimed: str = "2026-08-09T16:00:00Z",
    expected: str | None = "2026-08-09T16:05:00Z",
) -> dict:
    """Build a minimal raw activity dict matching the real 511.org SIRI shape."""
    mvj = {
        "LineRef": "14",
        "PublishedLineName": "MISSION",
        "DirectionRef": "OB",
        "VehicleRef": "1234",
        "OriginName": "Origin St",
        "DestinationName": "Destination Ave",
    }
    if has_monitored_call:
        mvj["MonitoredCall"] = {
            "StopPointName": "Mission St & 5th St",
            "AimedArrivalTime": aimed,
            "ExpectedArrivalTime": expected,
        }
    if has_onward_calls:
        mvj["OnwardCalls"] = {
            "OnwardCall": [
                {
                    "StopPointRef": "1000",
                    "StopPointName": "Next Stop",
                    "AimedArrivalTime": "2026-08-09T16:06:00Z",
                    "ExpectedArrivalTime": "2026-08-09T16:08:00Z",
                }
            ]
        }
    return {"RecordedAtTime": "2026-08-09T16:00:00Z", "MonitoredVehicleJourney": mvj}


def make_alert(delay_minutes: float = 5.0, next_stop_minutes: float | None = None) -> dict:
    """Build a minimal alert dict matching build_alert()'s output shape."""
    return {
        "line_name": "MISSION",
        "vehicle_ref": "1234",
        "current_stop_name": "Mission St & 5th St",
        "delay_minutes": delay_minutes,
        "next_stop_name": "Next Stop" if next_stop_minutes is not None else None,
        "next_stop_minutes": next_stop_minutes,
    }


# ---------- Parser tests ----------

class TestParser:
    def test_missing_monitored_call_returns_none(self):
        """Vehicles not tracked to a specific stop should be skipped, not error."""
        activity = make_activity(has_monitored_call=False)
        result = parse_vehicle_activity(activity)
        assert result is None

    def test_valid_activity_parses_successfully(self):
        activity = make_activity()
        result = parse_vehicle_activity(activity)
        assert result is not None
        assert result.vehicle_ref == "1234"
        assert result.line_name == "MISSION"

    def test_missing_onward_calls_still_parses(self):
        """A vehicle with a MonitoredCall but no OnwardCalls should still parse fine."""
        activity = make_activity(has_onward_calls=False)
        result = parse_vehicle_activity(activity)
        assert result is not None
        assert result.onward_calls == []

    def test_null_expected_arrival_parses_as_none(self):
        activity = make_activity(expected=None)
        result = parse_vehicle_activity(activity)
        assert result is not None
        assert result.expected_arrival is None


# ---------- Delay calculation tests ----------

class TestDelayCalculation:
    def test_delay_seconds_computed_correctly(self):
        activity = make_activity(
            aimed="2026-08-09T16:00:00Z",
            expected="2026-08-09T16:05:00Z",
        )
        event = parse_vehicle_activity(activity)
        assert event.delay_seconds == 300  # 5 minutes

    def test_delay_seconds_none_when_expected_missing(self):
        activity = make_activity(expected=None)
        event = parse_vehicle_activity(activity)
        assert event.delay_seconds is None

    def test_delay_seconds_zero_when_on_time(self):
        activity = make_activity(
            aimed="2026-08-09T16:00:00Z",
            expected="2026-08-09T16:00:00Z",
        )
        event = parse_vehicle_activity(activity)
        assert event.delay_seconds == 0


# ---------- Alert threshold tests ----------

class TestAlertThreshold:
    def test_below_minimum_not_alertable(self):
        activity = make_activity(
            aimed="2026-08-09T16:00:00Z",
            expected="2026-08-09T16:00:30Z",  # 30s, well under MIN_ALERT_DELAY_SECONDS
        )
        event = parse_vehicle_activity(activity)
        assert not is_alertable(event)

    def test_none_delay_not_alertable(self):
        activity = make_activity(expected=None)
        event = parse_vehicle_activity(activity)
        assert not is_alertable(event)

    def test_delay_within_band_is_alertable(self):
        activity = make_activity(
            aimed="2026-08-09T16:00:00Z",
            expected="2026-08-09T16:10:00Z",  # 600s, within [300, 1800]
        )
        event = parse_vehicle_activity(activity)
        assert is_alertable(event)

    def test_delay_above_maximum_not_alertable(self):
        activity = make_activity(
            aimed="2026-08-09T16:00:00Z",
            expected="2026-08-09T17:30:00Z",  # 5400s, well over MAX_ALERT_DELAY_SECONDS
        )
        event = parse_vehicle_activity(activity)
        assert not is_alertable(event)

    def test_boundary_values_are_inclusive(self):
        """Both MIN and MAX thresholds should themselves count as alertable."""
        activity_min = make_activity(
            aimed="2026-08-09T16:00:00Z",
            expected=f"2026-08-09T16:{MIN_ALERT_DELAY_SECONDS // 60:02d}:00Z",
        )
        event_min = parse_vehicle_activity(activity_min)
        assert is_alertable(event_min)

        total_minutes, seconds = divmod(MAX_ALERT_DELAY_SECONDS, 60)
        hours, minutes = divmod(total_minutes, 60)
        expected_hour = 16 + hours

        activity_max = make_activity(
            aimed="2026-08-09T16:00:00Z",
            expected=f"2026-08-09T{expected_hour:02d}:{minutes:02d}:{seconds:02d}Z",
        )
        event_max = parse_vehicle_activity(activity_max)
        assert is_alertable(event_max)


# ---------- AI verification tests ----------

class TestAIVerification:
    def test_valid_explanation_with_recommendation_passes(self):
        alert = make_alert(delay_minutes=6.3, next_stop_minutes=2.1)
        explanation = (
            "MISSION is running 6.3 min late at Mission St & 5th St. "
            "If you're near Next Stop, expect this vehicle in about 2.1 min."
        )
        assert _verify_no_unsupported_claims(explanation, alert)

    def test_plain_status_without_recommendation_passes(self):
        alert = make_alert(delay_minutes=6.3, next_stop_minutes=None)
        explanation = "MISSION is running 6.3 min late at Mission St & 5th St."
        assert _verify_no_unsupported_claims(explanation, alert)

    def test_invented_number_fails_verification(self):
        """An explanation introducing a number not present in the alert should be rejected."""
        alert = make_alert(delay_minutes=6.3, next_stop_minutes=None)
        explanation = "MISSION is running 6.3 min late and has been delayed 3 times today."
        assert not _verify_no_unsupported_claims(explanation, alert)

    def test_wrong_route_name_fails_verification(self):
        """An explanation referencing a route/stop not in the alert should be rejected."""
        alert = make_alert(delay_minutes=6.3, next_stop_minutes=None)
        explanation = "The BAYSHORE route is running 6.3 min late somewhere."
        assert not _verify_no_unsupported_claims(explanation, alert)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))